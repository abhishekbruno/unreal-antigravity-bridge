"""Read-only Epic S-expression Blueprint Graph DSL tokenizer and AST parser."""

from __future__ import annotations

from typing import Any


def tokenize_dsl(dsl_text: str, strict: bool = False) -> list[str]:
    """Tokenize Epic Graph DSL comments outside strings, preserving escape semantics."""
    tokens: list[str] = []
    i = 0
    while i < len(dsl_text):
        ch = dsl_text[i]
        if ch.isspace():
            i += 1
        elif ch == ";":
            end = dsl_text.find("\n", i)
            i = len(dsl_text) if end < 0 else end
        elif ch in "()":
            tokens.append(ch)
            i += 1
        elif ch == '"':
            start = i
            i += 1
            while i < len(dsl_text) and dsl_text[i] != '"':
                i += 2 if dsl_text[i] == "\\" else 1
            if i >= len(dsl_text):
                if strict:
                    raise ValueError("Unterminated DSL string")
            else:
                i += 1
            tokens.append(dsl_text[start:i])
        else:
            start = i
            while i < len(dsl_text) and not dsl_text[i].isspace() and dsl_text[i] not in "();":
                i += 1
            tokens.append(dsl_text[start:i])
    return tokens


def parse_sexpr(tokens: list[str], strict: bool = False) -> list[Any]:
    """Convert a token stream into nested Python lists."""
    stack: list[list[Any]] = [[]]
    for token in tokens:
        if token == "(":
            new_list: list[Any] = []
            stack[-1].append(new_list)
            stack.append(new_list)
        elif token == ")":
            if len(stack) > 1:
                stack.pop()
            elif strict:
                raise ValueError("Unexpected closing parenthesis")
        else:
            val: Any = token
            if token.startswith('"') and token.endswith('"'):
                val = token[1:-1].replace('\\"', '"').replace("\\\\", "\\")
            elif token.lower() == "true":
                val = True
            elif token.lower() == "false":
                val = False
            else:
                try:
                    val = float(token) if "." in token else int(token)
                except ValueError:
                    val = token
            stack[-1].append(val)

    if strict and len(stack) != 1:
        raise ValueError("Unclosed parenthesis")
    return stack[0]


class BlueprintAST:
    """Structured Blueprint AST metrics and extracted graph summary."""

    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []
        self.functions: list[dict[str, Any]] = []
        self.all_calls: list[str] = []
        self.variables_read: set[str] = set()
        self.variables_written: set[str] = set()
        self.branch_count: int = 0
        self.total_nodes: int = 0
        self.unsupported: list[str] = []

    @property
    def cyclomatic_complexity(self) -> int:
        """Return cyclomatic complexity (1 + branch_count)."""
        return 1 + self.branch_count

    def to_dict(self) -> dict[str, Any]:
        """Serialize AST metrics, events, functions, and unsupported constructs."""
        return {
            "metrics": {
                "total_nodes": self.total_nodes,
                "event_count": len(self.events),
                "function_count": len(self.functions),
                "call_count": len(self.all_calls),
                "unique_calls": sorted(set(self.all_calls)),
                "variables_read": sorted(self.variables_read),
                "variables_written": sorted(self.variables_written),
                "branch_count": self.branch_count,
                "cyclomatic_complexity": self.cyclomatic_complexity,
            },
            "events": self.events,
            "functions": self.functions,
            "unsupported_constructs": self.unsupported,
        }


class BlueprintParser:
    """Recursive-descent S-expression AST builder for Epic Blueprint Graph DSL."""

    def parse(self, dsl_text: str) -> BlueprintAST:
        """Parse *dsl_text* into a :class:`BlueprintAST`."""
        ast = BlueprintAST()
        if not dsl_text or not dsl_text.strip():
            return ast

        trees = parse_sexpr(tokenize_dsl(dsl_text))
        for form in trees:
            if not isinstance(form, list) or not form:
                continue
            head = form[0]
            if head == "event":
                ast.events.append(self._parse_event(form, ast))
            elif head == "fn":
                ast.functions.append(self._parse_function(form, ast))
            else:
                self._traverse_statement(form, ast)
        return ast

    def _parse_event(self, form: list[Any], ast: BlueprintAST) -> dict[str, Any]:
        ast.total_nodes += 1
        name = str(form[1]) if len(form) > 1 else "UnnamedEvent"
        params: list[str] = []
        body_start = 2
        if len(form) > 2 and isinstance(form[2], list):
            params = [str(p) for p in form[2]]
            body_start = 3

        calls: list[str] = []
        reads: set[str] = set()
        writes: set[str] = set()
        for stmt in form[body_start:]:
            self._traverse_statement(stmt, ast, calls, reads, writes)

        return {
            "name": name,
            "parameters": params,
            "calls": calls,
            "variables_read": sorted(reads),
            "variables_written": sorted(writes),
            "statement_count": len(form[body_start:]),
        }

    def _parse_function(self, form: list[Any], ast: BlueprintAST) -> dict[str, Any]:
        ast.total_nodes += 1
        name = str(form[1]) if len(form) > 1 else "UnnamedFunction"
        params: list[str] = []
        body_start = 2
        if len(form) > 2 and isinstance(form[2], list):
            params = [str(p) for p in form[2]]
            body_start = 3

        calls: list[str] = []
        reads: set[str] = set()
        writes: set[str] = set()
        returns: list[Any] = []
        for stmt in form[body_start:]:
            if isinstance(stmt, list) and stmt and stmt[0] == "return":
                returns.append(stmt[1:] if len(stmt) > 1 else None)
            self._traverse_statement(stmt, ast, calls, reads, writes)

        return {
            "name": name,
            "parameters": params,
            "returns": returns,
            "calls": calls,
            "variables_read": sorted(reads),
            "variables_written": sorted(writes),
            "statement_count": len(form[body_start:]),
        }

    def _traverse_statement(
        self,
        stmt: Any,
        ast: BlueprintAST,
        calls: list[str] | None = None,
        reads: set[str] | None = None,
        writes: set[str] | None = None,
    ) -> None:
        if not isinstance(stmt, list) or not stmt:
            if isinstance(stmt, str) and not stmt.startswith(":"):
                if reads is not None:
                    reads.add(stmt)
                ast.variables_read.add(stmt)
            return

        ast.total_nodes += 1
        head = stmt[0]

        if head == "bind":
            if len(stmt) > 1:
                target = stmt[1]
                targets = (
                    [str(t) for t in target]
                    if isinstance(target, list)
                    else ([target] if isinstance(target, str) else [])
                )
                for var_name in targets:
                    if writes is not None:
                        writes.add(var_name)
                    ast.variables_written.add(var_name)
            for sub in stmt[2:]:
                self._traverse_statement(sub, ast, calls, reads, writes)
        elif head in ("if", "elif", "for", "while", "switch"):
            ast.branch_count += 1
            for sub in stmt[1:]:
                self._traverse_statement(sub, ast, calls, reads, writes)
        elif head in ("else", "return"):
            for sub in stmt[1:]:
                self._traverse_statement(sub, ast, calls, reads, writes)
        elif isinstance(head, str) and "|" in head:
            if calls is not None:
                calls.append(head)
            ast.all_calls.append(head)
            if head.startswith("Variables|") and "|Get" in head:
                var_name = head.split("|Get")[-1]
                if reads is not None:
                    reads.add(var_name)
                ast.variables_read.add(var_name)
            elif head.startswith("Variables|") and "|Set" in head:
                var_name = head.split("|Set")[-1]
                if writes is not None:
                    writes.add(var_name)
                ast.variables_written.add(var_name)
            for arg in stmt[1:]:
                self._traverse_statement(arg, ast, calls, reads, writes)
        else:
            for sub in stmt[1:]:
                self._traverse_statement(sub, ast, calls, reads, writes)


def summarize_dsl(dsl_text: str, max_calls: int = 10) -> dict[str, Any]:
    """Parse *dsl_text* and return dictionary summary including human-readable summary string."""
    del max_calls
    ast = BlueprintParser().parse(dsl_text)
    res = ast.to_dict()
    res["summary"] = (
        f"Graph containing {len(ast.events)} events, {len(ast.functions)} functions, "
        f"{len(ast.all_calls)} calls (Cyclomatic Complexity: {ast.cyclomatic_complexity})"
    )
    return res


def format_ast_markdown(ast_dict: dict[str, Any], title: str = "Blueprint Logic Summary") -> str:
    """Format an AST summary dictionary into concise Markdown."""
    lines = [f"### {title}"]
    metrics = ast_dict.get("metrics", {})
    lines.append(
        f"- **Complexity:** Complexity Score: {metrics.get('cyclomatic_complexity', 1)} | "
        f"Nodes: {metrics.get('total_nodes', 0)} | Branches: {metrics.get('branch_count', 0)}"
    )

    events = ast_dict.get("events", [])
    if events:
        lines.append("- **Events Handled:**")
        for ev in events:
            params = f"({', '.join(ev.get('parameters', []))})" if ev.get("parameters") else "()"
            calls = ", ".join(c.split("|")[-1] for c in ev.get("calls", [])[:4])
            lines.append(f"  - `{ev.get('name')}{params}`: calls [{calls}]")

    funcs = ast_dict.get("functions", [])
    if funcs:
        lines.append("- **Functions Defined:**")
        for fn in funcs:
            params = f"({', '.join(fn.get('parameters', []))})" if fn.get("parameters") else "()"
            calls = ", ".join(c.split("|")[-1] for c in fn.get("calls", [])[:4])
            lines.append(f"  - `{fn.get('name')}{params}`: calls [{calls}]")

    reads = metrics.get("variables_read", [])
    writes = metrics.get("variables_written", [])
    if reads or writes:
        lines.append(
            f"- **State Usage:** Reads: `[{', '.join(reads[:6])}]` | Writes: `[{', '.join(writes[:6])}]`"
        )

    return "\n".join(lines)
