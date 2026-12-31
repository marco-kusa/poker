import random
import time

from poker.cli import ui as cli_ui
from poker.core.engine import InvalidActionError, Player, Table
from poker.core.seats import (
    Action,
    BOLD,
    FormatCards,
    PLAYERS,
    PrintPotsDebug,
    PrintRecentHistory,
    RED,
    RESET,
)


def _prompt_bet_size(player_name, min_add, max_add):
    while True:
        try:
            raw = input(
                f"{player_name}, enter bet size {min_add}-{max_add}\n  > "
            ).strip()
            betsize = int(raw)
            if betsize < min_add or betsize > max_add:
                raise ValueError
            return betsize
        except ValueError:
            print(
                f"Invalid integer. The number must be in the range of {min_add}-{max_add}."
            )


def _make_cli_listener(table):
    def on_event(event):
        hand = table.current_hand
        etype = event["type"]

        if etype == "TURN_STARTED" and hand is not None:
            active_player = hand.current_actor
            cli_ui.render_table(hand, event["street"], active_player=active_player)
            if active_player is not None and not active_player.is_bot:
                cli_ui.render_turn_prompt(hand, active_player, event["prev_highest"])

        elif etype == "HAND_ENDED" and hand is not None:
            entries = hand.showdown_entries if event["reason"] == "showdown" else []
            cli_ui.render_showdown(hand, entries)

        elif etype == "SESSION_UPDATED":
            cli_ui.render_session(event["session_results"])

    return on_event


def run_cli(debug=False, show_cards=False, clear_screen=True, dealer_idx=0):
    seats = [Player(*args, **kwargs) for args, kwargs in PLAYERS()]
    table = Table(
        seats=seats,
        dealer_idx=dealer_idx,
        debug=debug,
        show_cards=show_cards,
        clear_screen=clear_screen,
    )
    table.event_bus.subscribe(_make_cli_listener(table))

    while table.status != "session_over":
        try:
            table.start_next_hand()
            hand = table.current_hand

            while hand is not None and hand.phase == "WAITING_FOR_ACTION":
                actor = hand.current_actor
                ctx = hand.get_turn_context()

                if actor.is_bot:
                    action, amount = actor.agent.decide(hand, actor, ctx["options"])
                    if hasattr(actor.agent, "think_time"):
                        wait_s = actor.agent.think_time(
                            hand, actor, ctx["options"], action, amount
                        )
                    else:
                        delay = getattr(actor.agent, "delay", None)
                        wait_s = random.uniform(*delay) if delay else 0.0
                    if wait_s > 0:
                        time.sleep(wait_s)
                    table.submit_action(actor.name, action, amount=amount)
                else:
                    action = Action(ctx["options"])
                    amount = None
                    if action == "Bet":
                        amount = _prompt_bet_size(
                            actor.name, ctx["min_bet"], ctx["max_bet_add"]
                        )
                    elif action == "Raise":
                        amount = _prompt_bet_size(
                            actor.name, ctx["min_raise_add"], ctx["max_bet_add"]
                        )
                    try:
                        table.submit_action(actor.name, action, amount=amount)
                    except InvalidActionError as exc:
                        print(f"  {RED}{exc}{RESET}")

        except Exception:
            hand = table.current_hand
            if hand is not None:
                print(
                    f"\n{RED}{BOLD}=== CRASH STATE (Hand {hand.id}, street={hand.street}) ==={RESET}"
                )
                print(f"  Board: {FormatCards(hand.comcards)}")
                PrintRecentHistory(hand.history, limit=20)
                PrintPotsDebug(hand)
            raise

        if table.status == "session_over":
            if table.session_over_reason == "busted":
                print("\nYou busted out! Session over.")
            elif table.session_over_reason == "won_table":
                print("\nYou won the table! Session over.")
            break

        choice = input("\nPress Enter for next hand (or 'q' to quit): ").strip().lower()
        if choice == "q":
            break
