"""Human-operated Windows plan, dirty-level, bootstrap, and startup-map review windows.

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


def _run_confirmation_dialog(
    *,
    title: str,
    geometry: str,
    minsize: tuple[int, int],
    prompt_prefix: str,
    body: str,
    checkbox_text: str,
    buttons: tuple[tuple[str, str], ...],
    cancel_label: str,
    cancel_value: str,
    timeout_ms: int,
) -> str:
    """Render a blocking fail-closed desktop review window on Windows and return chosen action."""
    if sys.platform != "win32":
        return cancel_value
    _enable_dpi_awareness()
    import tkinter as tk
    from tkinter import scrolledtext, ttk

    decision = cancel_value
    remaining_sec = max(1, timeout_ms // 1000)
    root = tk.Tk()
    root.title(title)
    root.geometry(geometry)
    root.minsize(*minsize)
    _bring_to_front(root)

    status_var = tk.StringVar(value=f"{prompt_prefix} Auto-cancels in {remaining_sec}s.")
    ttk.Label(root, textvariable=status_var, padding=12).pack(anchor="w")

    text = scrolledtext.ScrolledText(root, wrap="word", font=("Consolas", 10))
    text.insert("1.0", body)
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
        status_var.set(f"{prompt_prefix} Auto-cancels in {remaining_sec}s.")
        root.after(1000, tick)

    def cancel() -> None:
        root.destroy()

    def choose(value: str) -> None:
        nonlocal decision
        if confirmed.get():
            decision = value
            root.destroy()

    action_buttons: list[Any] = []
    for label, value in buttons:
        action_buttons.append(
            ttk.Button(
                footer,
                text=label,
                command=lambda val=value: choose(val),
                state="disabled",
            )
        )

    def toggle() -> None:
        state = "normal" if confirmed.get() else "disabled"
        for btn in action_buttons:
            btn.configure(state=state)

    ttk.Checkbutton(footer, text=checkbox_text, variable=confirmed, command=toggle).pack(
        anchor="w", pady=(0, 12)
    )
    cancel_button = ttk.Button(footer, text=cancel_label, command=cancel)
    for btn in reversed(action_buttons):
        btn.pack(side="right", padx=(12, 0))
    cancel_button.pack(side="right")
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


def review_plan(preview: str, *, timeout_ms: int = 120_000) -> bool:
    """Return true only after a deliberate local approval; close/timeout deny."""
    decision = _run_confirmation_dialog(
        title="Unreal Bridge — Review exact scene changes",
        geometry="960x760",
        minsize=(720, 520),
        prompt_prefix="Review every operation before approving.",
        body=preview,
        checkbox_text="I reviewed the exact project, level, save count, operations and assertions above.",
        buttons=(("Approve exact plan", "approve"),),
        cancel_label="Reject",
        cancel_value="reject",
        timeout_ms=timeout_ms,
    )
    return decision == "approve"


def review_dirty_level(details: dict[str, Any], *, timeout_ms: int = 120_000) -> str:
    """Prompt the local Windows operator to Save, Discard, or Cancel dirty level changes."""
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
    return _run_confirmation_dialog(
        title="Unreal Bridge — Resolve Unsaved Level Changes",
        geometry="820x520",
        minsize=(640, 420),
        prompt_prefix="Unsaved changes detected. Choose explicitly below.",
        body=summary,
        checkbox_text="I explicitly authorize saving OR discarding the unsaved level changes listed above.",
        buttons=(("Discard Changes & Reload", "discard"), ("Save Level to Disk", "save")),
        cancel_label="Cancel (Leave Unsaved)",
        cancel_value="cancel",
        timeout_ms=timeout_ms,
    )


def review_bootstrap_level(details: dict[str, Any], *, timeout_ms: int = 120_000) -> bool:
    """Prompt the local Windows operator to authorize creating and saving a fresh Basic level."""
    summary = (
        "INITIALIZE & SAVE NEW NON-WORLD-PARTITION LEVEL\n\n"
        f"Project:         {details.get('project', '')}\n"
        f"Current Level:   {details.get('current_level', '')}\n"
        f"Target Level:    {details.get('level_path', '')}\n"
        f"Target Disk:     {details.get('umap_path', '')}\n"
        f"Template Source: {details.get('template', '')}\n"
        f"Set Startup Map: {details.get('set_startup_map', True)}\n\n"
        "Approved steps that will execute cleanly:\n"
        "  1. Create parent /Game folder if absent\n"
        "  2. Duplicate non-World-Partition Basic template to Target Level\n"
        "  3. Save Target Level package explicitly to disk\n"
        "  4. Load Target Level as active persistent world\n"
        "  5. Configure editorStartupMap & gameDefaultMap (if true) + save Project Maps config\n"
        "  6. Verify clean single-package world state\n"
    )
    decision = _run_confirmation_dialog(
        title="Unreal Bridge — Approve Initial Level Bootstrap",
        geometry="840x560",
        minsize=(640, 440),
        prompt_prefix="Review initial level creation and explicit initial save before approving.",
        body=summary,
        checkbox_text="I approve creating, saving, and loading this new level in the selected project.",
        buttons=(("Approve Bootstrap & Save", "approve"),),
        cancel_label="Reject",
        cancel_value="reject",
        timeout_ms=timeout_ms,
    )
    return decision == "approve"


def review_startup_map(details: dict[str, Any], *, timeout_ms: int = 120_000) -> bool:
    """Prompt the local Windows operator to approve configuring project startup maps."""
    summary = (
        "CONFIGURE PROJECT STARTUP MAP\n\n"
        f"Project:          {details.get('project', '')}\n"
        f"Level Path:       {details.get('level_path', '')}\n"
        "Updates:          Config/DefaultEngine.ini ([/Script/EngineSettings.GameMapsSettings])\n"
        "Properties Set:   editorStartupMap & gameDefaultMap\n"
    )
    decision = _run_confirmation_dialog(
        title="Unreal Bridge — Approve Startup Map Configuration",
        geometry="760x420",
        minsize=(600, 360),
        prompt_prefix="Review startup map configuration change before approving.",
        body=summary,
        checkbox_text="I approve setting this level as EditorStartupMap and GameDefaultMap.",
        buttons=(("Approve Startup Map", "approve"),),
        cancel_label="Reject",
        cancel_value="reject",
        timeout_ms=timeout_ms,
    )
    return decision == "approve"
