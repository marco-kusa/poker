"""
Texas Hold'em entry point and public API facade.

Core engine classes live in `modules/engine.py`, domain events in `modules/events.py`,
the non-blocking asyncio web controller in `modules/async_controller.py`, and the
interactive CLI driver in `modules/cli_driver.py`.
"""

from modules.async_controller import AsyncTableController
from modules.cli_driver import run_cli
from modules.engine import (
    Hand,
    InvalidActionError,
    MapStreet,
    PickRandomCards,
    Player,
    Pot,
    StakesDict,
    Table,
)
from modules.events import EventBus, make_event

__all__ = [
    "AsyncTableController",
    "EventBus",
    "Hand",
    "InvalidActionError",
    "MapStreet",
    "PickRandomCards",
    "Player",
    "Pot",
    "StakesDict",
    "Table",
    "make_event",
    "run_cli",
]


if __name__ == "__main__":
    run_cli(debug=False, show_cards=False, clear_screen=True, dealer_idx=0)
