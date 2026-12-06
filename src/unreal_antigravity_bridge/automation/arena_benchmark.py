"""Fixed local gameplay acceptance fixture; no external assets or inference APIs.

The graph is an operator-authored benchmark, not an unrestricted graph input.
Native node identities and pins were discovered on UE 5.8.4 before authoring.
State: 0 playing, 1 won, 2 lost. RestartRequested supports deterministic local
acceptance testing; normal human input uses the R key on the player controller.
"""

from __future__ import annotations

from typing import Any

REQUIRED_CHECKS = (
    "startup",
    "player_movement",
    "damage",
    "loss",
    "restart_after_loss",
    "three_objectives",
    "win",
    "restart_after_win",
    "ui_visible",
    "clean_shutdown",
)

VARIABLES = {
    "Health": ("float", 100.0),
    "Score": ("int", 0),
    "State": ("int", 0),
    "Collected1": ("bool", False),
    "Collected2": ("bool", False),
    "Collected3": ("bool", False),
    "RestartRequested": ("bool", False),
}

BEACONS = ((5200, -250), (5600, 300), (5900, -300))


def acceptance_passed(checks: dict[str, Any]) -> bool:
    """Never promote logs, transport success, or truthy strings into acceptance."""
    return all(checks.get(key) is True for key in REQUIRED_CHECKS)


def _reset() -> str:
    return """
  (Variables|Default|SetHealth 100.0)
  (Variables|Default|SetScore 0)
  (Variables|Default|SetState 0)
  (Variables|Default|SetCollected1 false)
  (Variables|Default|SetCollected2 false)
  (Variables|Default|SetCollected3 false)
  (Variables|Default|SetRestartRequested false)
  (Transformation|SetActorLocation :self (Game|GetPlayerPawn :PlayerIndex 0)
    :NewLocation "5000, 0, 150")
  (Development|PrintString :InString "UAB_ARENA_RESET" :bPrintToScreen false)
"""


def _near(x: int, y: int, radius: int) -> str:
    return (
        f"(and (and (> (.x pos) {x - radius}.0) (< (.x pos) {x + radius}.0)) "
        f"(and (and (> (.y pos) {y - radius}.0) (< (.y pos) {y + radius}.0)) "
        "(and (> (.z pos) 20.0) (< (.z pos) 300.0))))"
    )


def game_graph() -> str:
    """Generate the fixed arena graph with real damage/objective/restart state."""
    objectives = []
    for index, (x, y) in enumerate(BEACONS, 1):
        objectives.append(f"""
    (if (and (not (Variables|Default|GetCollected{index})) {_near(x, y, 120)})
      (Variables|Default|SetCollected{index} true)
      (Variables|Default|SetScore (+ (Variables|Default|GetScore) 1))
      (Development|PrintString :InString "UAB_BEACON_{index}" :bPrintToScreen false))
""")
    return f"""(event EventBeginPlay ()
{_reset()})
(event EventTick (DeltaSeconds)
  (bind player (Game|GetPlayerPawn :PlayerIndex 0))
  (bind controller (Game|GetPlayerController :PlayerIndex 0))
  (if (or (Variables|Default|GetRestartRequested)
          (Game|Player|IsInputKeyDown :self controller :Key "R"))
{_reset()})
  (bind pos (Transformation|GetActorLocation :self player))
  (if (== (Variables|Default|GetState) 0)
    (if {_near(5500, 0, 130)}
      (Variables|Default|SetHealth (- (Variables|Default|GetHealth) (* DeltaSeconds 35.0)))))
  (if (and (== (Variables|Default|GetState) 0) (<= (Variables|Default|GetHealth) 0.0))
    (Variables|Default|SetHealth 0.0)
    (Variables|Default|SetState 2)
    (Development|PrintString :InString "UAB_ARENA_LOSS" :bPrintToScreen false))
  (if (== (Variables|Default|GetState) 0)
{"".join(objectives)}
    (if (and (== (Variables|Default|GetScore) 3) {_near(6100, 0, 140)})
      (Variables|Default|SetState 1)
      (Development|PrintString :InString "UAB_ARENA_WIN" :bPrintToScreen false)))
  (Development|PrintString :InString "BRIDGE ARENA | WASD + mouse | Q/E vertical | R restart"
    :Duration 0.1 :Key "UAB_INSTRUCTIONS" :bPrintToLog false)
  (Development|PrintString :InString "Activate all three beacons, then reach EXIT. Avoid the central hazard."
    :Duration 0.1 :Key "UAB_OBJECTIVE" :bPrintToLog false)
  (Development|PrintString :InString (Utilities|String|Append :A "HEALTH: "
    :B (Utilities|String|ToString(Float) :InDouble (Variables|Default|GetHealth)))
    :Duration 0.1 :Key "UAB_HEALTH" :bPrintToLog false)
  (Development|PrintString :InString (Utilities|String|Append :A "BEACONS (of 3): "
    :B (Utilities|String|ToString(Integer) :InInt (Variables|Default|GetScore)))
    :Duration 0.1 :Key "UAB_SCORE" :bPrintToLog false)
  (if (== (Variables|Default|GetState) 0)
    (Development|PrintString :InString "PLAYING" :Duration 0.1 :Key "UAB_STATUS" :bPrintToLog false)
    (else
      (if (== (Variables|Default|GetState) 1)
        (Development|PrintString :InString "YOU WIN! Press R to restart." :Duration 0.1 :Key "UAB_STATUS" :bPrintToLog false)
        (else
          (Development|PrintString :InString "YOU LOST. Press R to restart." :Duration 0.1 :Key "UAB_STATUS" :bPrintToLog false)))))
)
"""
