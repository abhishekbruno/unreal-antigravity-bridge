"""Human-operated Windows plan and dirty-level review windows.

No remote approval endpoint is exposed. Reject, window close, Escape, UI errors,
and timeouts fail closed without modifying Unreal state.
"""

from __future__ import annotations

import sys
from contextlib import suppress
from typing import Any


def _enable_dpi_awareness() -> None:
    if sys.platform != "win32":
        return
    with suppress(Exception):
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)


def _bring_to_front(root: Any) -> None:
    with suppress(Exception):
        root.deiconify()
        root.lift()
        root.attributes("-topmost", True)
        root.focus_force()


def review_plan(preview: str, *, timeout_ms: int = 120_000) -> bool:
    """Return true only after a deliberate local approval; close/timeout deny."""
    if sys.platform != "win32":
        return False
    _enable_dpi_awareness()
    import tkinter as tk
    from tkinter import scrolledtext, ttk

    approved = False
    remaining_sec = max(1, timeout_ms // 1000)
    root = tk.Tk()
    root.title("Unreal Bridge — Review exact scene changes")
    root.geometry("960x760")
    root.minsize(720, 520)
    _bring_to_front(root)

    status_var = tk.StringVar(
        value=f"Review every operation before approving. Auto-rejects in {remaining_sec}s."
    )
    ttk.Label(root, textvariable=status_var, padding=12).pack(anchor="w")

    text = scrolledtext.ScrolledText(root, wrap="word", font=("Consolas", 10))
    text.insert("1.0", preview)
    text.configure(state="disabled")
    text.pack(fill="both", expand=True, padx=12)

    reviewed = tk.BooleanVar(value=False)
    footer = ttk.Frame(root, padding=12)
    footer.pack(fill="x")

    def tick() -> None:
        nonlocal remaining_sec
        remaining_sec -= 1
        if remaining_sec <= 0:
            reject()
            return
        status_var.set(f"Review every operation before approving. Auto-rejects in {remaining_sec}s.")
        root.after(1000, tick)

    def reject() -> None:
        root.destroy()

    def approve() -> None:
        nonlocal approved
        if reviewed.get():
            approved = True
            root.destroy()

    button = ttk.Button(footer, text="Approve exact plan", command=approve, state="disabled")
    ttk.Checkbutton(
        footer,
        text="I reviewed the exact project, level, save count, operations and assertions above.",
        variable=reviewed,
        command=lambda: button.configure(state="normal" if reviewed.get() else "disabled"),
    ).pack(anchor="w", pady=(0, 12))
    button.pack(side="right")
    reject_button = ttk.Button(footer, text="Reject", command=reject)
    reject_button.pack(side="right", padx=12)
    reject_button.focus_set()
    root.protocol("WM_DELETE_WINDOW", reject)
    root.bind("<Escape>", lambda event: reject())
    root.after(timeout_ms, reject)
    root.after(1000, tick)
    try:
        root.mainloop()
    finally:
        with suppress(tk.TclError):
            root.destroy()
    return approved


def review_dirty_level(details: dict[str, Any], *, timeout_ms: int = 120_000) -> str:
    """Prompt the local Windows operator to Save, Discard, or Cancel dirty level changes."""
    if sys.platform != "win32":
        return "cancel"
    _enable_dpi_awareness()
    import tkinter as tk
    from tkinter import scrolledtext, ttk

    decision = "cancel"
    remaining_sec = max(1, timeout_ms // 1000)
    root = tk.Tk()
    root.title("Unreal Bridge — Resolve Unsaved Level Changes")
    root.geometry("820x520")
    root.minsize(640, 420)
    _bring_to_front(root)

    status_var = tk.StringVar(
        value=f"Unsaved changes detected. Choose explicitly below. Auto-cancels in {remaining_sec}s."
    )
    ttk.Label(root, textvariable=status_var, padding=12).pack(anchor="w")

    dirty_packages = details.get("dirty_packages") or []
    summary = (
        "UNSAVED LEVEL CHANGES REQUIRE EXPLICIT OPERATOR ACTION\n\n"
        f"Project:        {details.get('project', '')}\n"
        f"Active Level:   {details.get('level', '')}\n"
        f"is_dirty():     {details.get('is_dirty')}\n"
        f"Dirty Packages: {', '.join(dirty_packages) if dirty_packages else '(level dirty)'}\n\n"
        "Snapshots require a clean saved level so failure recovery stays exact.\n"
        "This bridge NEVER saves or discards unsaved editor work automatically.\n\n"
        "- Save Level to Disk: persists current unsaved edits in the active level.\n"
        "- Discard Changes & Reload: discards unsaved edits and reloads from disk.\n"
        "- Cancel (Leave Unsaved): makes zero changes; new mutations stay blocked.\n"
    )
    text = scrolledtext.ScrolledText(root, wrap="word", font=("Consolas", 10), height=14)
    text.insert("1.0", summary)
    text.configure(state="disabled")
    text.pack(fill="both", expand=True, padx=12)

    confirmed = tk.BooleanVar(value=False)
    footer = ttk.Frame(root, padding=12)
    footer.pack(fill="x")

    def tick() -> None:
        nonlocal remaining_sec
        remaining_sec -= 1
        if remaining_sec <= 0:
            cancel()
            return
        status_var.set(
            f"Unsaved changes detected. Choose explicitly below. Auto-cancels in {remaining_sec}s."
        )
        root.after(1000, tick)

    def cancel() -> None:
        root.destroy()

    def choose(value: str) -> None:
        nonlocal decision
        if confirmed.get() and value in {"save", "discard"}:
            decision = value
            root.destroy()

    save_button = ttk.Button(
        footer,
        text="Save Level to Disk",
        command=lambda: choose("save"),
        state="disabled",
    )
    discard_button = ttk.Button(
        footer,
        text="Discard Changes & Reload",
        command=lambda: choose("discard"),
        state="disabled",
    )

    def toggle() -> None:
        state = "normal" if confirmed.get() else "disabled"
        save_button.configure(state=state)
        discard_button.configure(state=state)

    ttk.Checkbutton(
        footer,
        text="I explicitly authorize saving OR discarding the unsaved level changes listed above.",
        variable=confirmed,
        command=toggle,
    ).pack(anchor="w", pady=(0, 12))

    cancel_button = ttk.Button(footer, text="Cancel (Leave Unsaved)", command=cancel)
    save_button.pack(side="right")
    discard_button.pack(side="right", padx=(0, 12))
    cancel_button.pack(side="right", padx=(0, 12))
    cancel_button.focus_set()

    root.protocol("WM_DELETE_WINDOW", cancel)
    root.bind("<Escape>", lambda event: cancel())
    root.after(timeout_ms, cancel)
    root.after(1000, tick)
    try:
        root.mainloop()
    finally:
        with suppress(tk.TclError):
            root.destroy()
    return decision
