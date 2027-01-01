"""
Deterministic scripted simulation scenarios for testing table animations.
Uses ephemeral fake players and never touches real user or bot bankrolls.
"""

from typing import Dict, List, Optional, Tuple


class ScriptedSimBot:
    """Bot that executes a deterministic scenario script with steady pacing."""

    def __init__(self, script_fn, delay: Tuple[float, float] = (0.75, 0.85)):
        self._script_fn = script_fn
        self.delay = delay
        self.use_gpu = False

    def think_time(self, hand, player, options, action, amount) -> float:
        return self.delay[0]

    def decide(self, hand, player, options: List[str]) -> Tuple[str, Optional[int]]:
        action, amount = self._script_fn(hand, player, options)
        if action in options:
            return action, amount
        # Map Call -> AllIn when stacks are equal or player is covered
        if action == "Call" and "AllIn" in options:
            return "AllIn", None
        if action == "AllIn" and "Call" in options:
            return "Call", None
        if "Check" in options:
            return "Check", None
        return "Fold", None


def _preflop_allin_one_caller(hand, player, options: List[str]) -> Tuple[str, Optional[int]]:
    """
    6-Max Preflop All-In with 1 Caller:
    - First non-blind actor (UTG) shoves All-In.
    - Second non-blind actor (HJ) calls All-In.
    - All remaining players fold.
    """
    non_post_actions = [
        row
        for row in getattr(hand, "history", [])
        if isinstance(row, list)
        and len(row) >= 3
        and row[0] not in ("Hand Id:", "New Street:")
        and row[2] != "Post"
    ]
    idx = len(non_post_actions)
    if idx == 0:
        return "AllIn", None
    if idx == 1:
        return ("Call", None) if "Call" in options else ("AllIn", None)
    return "Fold", None


SIMULATION_SCENARIOS: Dict[str, dict] = {
    "preflop_allin_6max": {
        "id": "preflop_allin_6max",
        "name": "Sim: Preflop All-In (6-Max)",
        "description": "6-Max fake players: UTG shoves All-In preflop, 1 caller calls All-In, 4 players fold, then paced Flop/Turn/River runout & showdown.",
        "max_seats": 6,
        "small_blind": 10,
        "starting_stack": 2000,
        "player_names": ["Sim 1", "Sim 2", "Sim 3", "Sim 4", "Sim 5", "Sim 6"],
        "script_fn": _preflop_allin_one_caller,
        "action_delay": (0.75, 0.85),
    },
}


def list_simulation_scenarios() -> List[dict]:
    return [
        {
            "id": s["id"],
            "name": s["name"],
            "description": s["description"],
            "max_seats": s["max_seats"],
        }
        for s in SIMULATION_SCENARIOS.values()
    ]
