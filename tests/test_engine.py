import asyncio
import io
import json
import unittest
from unittest.mock import patch

from poker import (
    AsyncTableController,
    EventBus,
    Hand,
    InvalidActionError,
    Player,
    Table,
)
from poker.core.bot import PokerBot
from poker.cli.driver import run_cli
from poker.core.utils import ValueContainer


def make_players(count=4, stack=1000, bots=False, delay=None):
    players = []
    for i in range(count):
        agent = PokerBot(style="BALANCED", simulations=20, delay=delay) if bots else None
        players.append(
            Player(f"Player{i}", ValueContainer(stack), agent=agent, is_bot=bots)
        )
    return players


class TestEngineStateMachine(unittest.TestCase):
    def test_fold_out_preflop_and_events(self):
        players = make_players(count=3, stack=1000)
        total_chips = sum(p.stack.value for p in players)
        bus = EventBus()
        seen = []
        bus.subscribe(seen.append)

        hand = Hand(players=players, dealer_idx=0, persist=False, event_bus=bus)
        start_events = hand.start()
        self.assertEqual(hand.phase, "WAITING_FOR_ACTION")
        self.assertEqual(start_events[0]["type"], "HAND_STARTED")
        self.assertEqual(start_events[1]["type"], "BLINDS_POSTED")
        self.assertEqual(start_events[-1]["type"], "TURN_STARTED")

        # First two players fold -> big blind wins uncontested
        p1 = hand.current_actor.name
        hand.apply_action(p1, "Fold")
        p2 = hand.current_actor.name
        end_events = hand.apply_action(p2, "Fold")

        self.assertEqual(hand.phase, "HAND_OVER")
        self.assertTrue(hand.over)
        self.assertTrue(hand.complete)
        self.assertEqual(end_events[-1]["type"], "HAND_ENDED")
        self.assertEqual(end_events[-1]["reason"], "fold_out")
        self.assertEqual(sum(p.stack.value for p in players), total_chips)
        self.assertEqual(seen[-1]["type"], "HAND_ENDED")

    def test_full_check_down_to_showdown(self):
        players = make_players(count=3, stack=1000)
        total_chips = sum(p.stack.value for p in players)

        hand = Hand(players=players, dealer_idx=0, persist=False)
        hand.start()

        all_events = []
        while hand.phase == "WAITING_FOR_ACTION":
            ctx = hand.get_turn_context()
            action = "Check" if "Check" in ctx["options"] else "Call"
            all_events.extend(hand.apply_action(ctx["player"], action))

        self.assertEqual(hand.phase, "HAND_OVER")
        self.assertFalse(hand.over)
        self.assertEqual(len(hand.comcards), 5)
        event_types = [e["type"] for e in all_events]
        self.assertEqual(event_types.count("STREET_DEALT"), 3)  # Flop, Turn, River
        self.assertIn("SHOWDOWN", event_types)
        self.assertEqual(event_types[-1], "HAND_ENDED")
        self.assertEqual(sum(p.stack.value for p in players), total_chips)

    def test_all_in_side_pots_and_chip_conservation(self):
        p0 = Player("Short", ValueContainer(100), debug_cards=["A♠", "A♥"])
        p1 = Player("Mid", ValueContainer(300), debug_cards=["K♠", "K♥"])
        p2 = Player("Deep", ValueContainer(600), debug_cards=["Q♠", "Q♥"])
        players = [p0, p1, p2]
        total_chips = sum(p.stack.value for p in players)

        hand = Hand(players=players, dealer_idx=0, debug=True, persist=False)
        hand.start()

        while hand.phase == "WAITING_FOR_ACTION":
            ctx = hand.get_turn_context()
            action = "AllIn" if "AllIn" in ctx["options"] else "Call"
            hand.apply_action(ctx["player"], action)

        self.assertEqual(hand.phase, "HAND_OVER")
        self.assertEqual(len(hand.comcards), 5)
        self.assertEqual(sum(p.stack.value for p in players), total_chips)

    def test_heads_up_game(self):
        players = make_players(count=2, stack=500)
        total_chips = sum(p.stack.value for p in players)

        hand = Hand(players=players, dealer_idx=0, persist=False)
        hand.start()

        while hand.phase == "WAITING_FOR_ACTION":
            ctx = hand.get_turn_context()
            action = "Check" if "Check" in ctx["options"] else "Call"
            hand.apply_action(ctx["player"], action)

        self.assertEqual(hand.phase, "HAND_OVER")
        self.assertEqual(sum(p.stack.value for p in players), total_chips)

    def test_concurrent_independent_hands_no_global_state(self):
        h1_players = make_players(count=3, stack=1000)
        h2_players = make_players(count=3, stack=2000)
        h1 = Hand(players=h1_players, dealer_idx=0, persist=False)
        h2 = Hand(players=h2_players, dealer_idx=1, persist=False)

        h1.start()
        h2.start()

        # Interleave actions across both hands
        while h1.phase == "WAITING_FOR_ACTION" or h2.phase == "WAITING_FOR_ACTION":
            if h1.phase == "WAITING_FOR_ACTION":
                ctx1 = h1.get_turn_context()
                h1.apply_action(
                    ctx1["player"], "Check" if "Check" in ctx1["options"] else "Call"
                )
            if h2.phase == "WAITING_FOR_ACTION":
                ctx2 = h2.get_turn_context()
                h2.apply_action(ctx2["player"], "Fold")

        self.assertEqual(sum(p.stack.value for p in h1_players), 3000)
        self.assertEqual(sum(p.stack.value for p in h2_players), 6000)
        self.assertFalse(h1.over)
        self.assertTrue(h2.over)

    def test_validation_errors(self):
        players = make_players(count=3, stack=1000)
        hand = Hand(players=players, dealer_idx=0, persist=False)
        hand.start()

        ctx = hand.get_turn_context()
        wrong_player = next(p.name for p in players if p.name != ctx["player"])

        with self.assertRaises(InvalidActionError):
            hand.apply_action(wrong_player, "Fold")

        with self.assertRaises(InvalidActionError):
            hand.apply_action(ctx["player"], "Check")  # Facing BB, cannot check

        with self.assertRaises(InvalidActionError):
            hand.apply_action(ctx["player"], "Raise", amount=True)  # bool rejected

        with self.assertRaises(InvalidActionError):
            hand.apply_action(ctx["player"], "Raise", amount=1)  # below min raise

        with self.assertRaises(InvalidActionError):
            hand.apply_action(ctx["player"], "Raise", amount=999999)  # above stack

    def test_json_serialization_and_fog_of_war(self):
        players = make_players(count=3, stack=1000)
        hand = Hand(players=players, dealer_idx=0, persist=False)
        hand.start()

        # Viewer sees only their own hole cards
        viewer_state = hand.to_dict(viewer="Player0")
        json.dumps(viewer_state)  # Must be strictly JSON-serializable
        for p in viewer_state["players"]:
            if p["name"] == "Player0":
                self.assertEqual(len(p["cards"]), 2)
                self.assertIsNotNone(p["hand_name"])
            else:
                self.assertIsNone(p["cards"])
                self.assertIsNone(p["hand_name"])

        # Spectator sees nobody's hole cards
        spectator_state = hand.to_dict(viewer=None)
        for p in spectator_state["players"]:
            self.assertIsNone(p["cards"])

        # Run to showdown -> non-folded cards revealed
        while hand.phase == "WAITING_FOR_ACTION":
            ctx = hand.get_turn_context()
            action = "Check" if "Check" in ctx["options"] else "Call"
            hand.apply_action(ctx["player"], action)

        showdown_state = hand.to_dict(viewer=None)
        json.dumps(showdown_state)
        for p in showdown_state["players"]:
            if not p["folded"]:
                self.assertEqual(len(p["cards"]), 2)


class TestTableAndAsyncController(unittest.TestCase):
    def test_table_multi_hand_session(self):
        seats = make_players(count=3, stack=1000, bots=False)
        # Mark seats 1 and 2 as bots so Player0 is tracked in session_results
        seats[1].is_bot = True
        seats[2].is_bot = True

        table = Table(seats=seats, dealer_idx=0, persist=False)
        for _ in range(3):
            table.start_next_hand()
            while table.current_hand.phase == "WAITING_FOR_ACTION":
                ctx = table.current_hand.get_turn_context()
                action = "Check" if "Check" in ctx["options"] else "Call"
                table.submit_action(ctx["player"], action)

        self.assertEqual(table.hand_number, 3)
        self.assertEqual(len(table.session_results), 3)
        state = table.get_state(viewer="Player0")
        json.dumps(state)

    def test_async_controller_non_blocking_bots(self):
        async def run():
            seats = make_players(count=4, stack=1000, bots=True, delay=(0.01, 0.02))
            table = Table(seats=seats, dealer_idx=0, persist=False)
            controller = AsyncTableController(table)

            async_events = []

            async def async_listener(evt):
                async_events.append(evt)

            controller.subscribe(async_listener)

            # Verify another coroutine keeps ticking while bots are playing
            ticks = 0

            async def ticker():
                nonlocal ticks
                while table.current_hand is None or table.current_hand.phase != "HAND_OVER":
                    ticks += 1
                    await asyncio.sleep(0.005)

            await controller.start_next_hand()
            await asyncio.gather(controller.wait_for_bots(), ticker())
            await controller.close()

            self.assertEqual(table.current_hand.phase, "HAND_OVER")
            self.assertGreater(ticks, 1)
            event_types = [e["type"] for e in async_events]
            self.assertIn("HAND_STARTED", event_types)
            self.assertIn("PLAYER_ACTED", event_types)
            self.assertIn("HAND_ENDED", event_types)
            self.assertIn("SESSION_UPDATED", event_types)
            self.assertEqual(sum(p.stack.value for p in seats), 4000)

        asyncio.run(run())

    def test_async_controller_human_turn_timeout_auto_acts(self):
        async def run():
            seats = [
                Player("Human", ValueContainer(1000), is_bot=False),
                Player(
                    "Bot1",
                    ValueContainer(1000),
                    agent=PokerBot(style="NIT", simulations=10, delay=None),
                    is_bot=True,
                ),
                Player(
                    "Bot2",
                    ValueContainer(1000),
                    agent=PokerBot(style="NIT", simulations=10, delay=None),
                    is_bot=True,
                ),
            ]
            # With 3 players and dealer_idx=0, Human is Dealer/UTG (first to act preflop)
            table = Table(seats=seats, dealer_idx=0, persist=False)
            controller = AsyncTableController(table, turn_timeout=0.05)

            await controller.start_next_hand()
            state = controller.get_state(viewer="Human")
            self.assertEqual(state["hand"]["turn"]["player"], "Human")
            self.assertIsNotNone(state["turn_timer"])
            self.assertEqual(state["turn_timer"]["player"], "Human")
            self.assertEqual(state["turn_timer"]["duration"], 0.05)
            self.assertGreater(state["turn_timer"]["remaining"], 0.0)

            # Wait past timeout so Human is auto-folded/checked and bots finish the hand
            await asyncio.sleep(0.12)
            await controller.wait_for_bots()
            await controller.close()

            self.assertEqual(table.current_hand.phase, "HAND_OVER")
            self.assertIsNone(controller.get_state(viewer="Human")["turn_timer"])

        asyncio.run(run())

    def test_cli_driver_smoke(self):
        # Play 1 hand in CLI where human folds and quits
        with patch(
            "poker.cli.driver.PLAYERS",
            return_value=[
                (["Player0", ValueContainer(1000)], {}),
                (
                    ["Player1", ValueContainer(1000)],
                    {"agent": PokerBot(style="NIT", simulations=10, delay=None)},
                ),
                (
                    ["Player2", ValueContainer(1000)],
                    {"agent": PokerBot(style="NIT", simulations=10, delay=None)},
                ),
            ],
        ), patch("builtins.input", side_effect=["1", "q"]), patch(
            "sys.stdout", new_callable=io.StringIO
        ) as fake_out:
            run_cli(debug=False, show_cards=False, clear_screen=False, dealer_idx=0)
            output = fake_out.getvalue()
            self.assertIn("Player0 (YOU)", output)
            self.assertIn("Payouts", output)

    def test_multi_hand_bot_stress_chip_conservation(self):
        seats = make_players(count=6, stack=1000, bots=True, delay=None)
        initial_total = sum(p.stack.value for p in seats)
        table = Table(seats=seats, dealer_idx=0, persist=False)

        for _ in range(15):
            if table.status == "session_over":
                break
            table.start_next_hand()
            hand = table.current_hand
            while hand.phase == "WAITING_FOR_ACTION":
                actor = hand.current_actor
                ctx = hand.get_turn_context()
                action, amount = actor.agent.decide(hand, actor, ctx["options"])
                table.submit_action(actor.name, action, amount=amount)
            self.assertEqual(sum(p.stack.value for p in table.seats), initial_total)


if __name__ == "__main__":
    unittest.main(verbosity=2)
