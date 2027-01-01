import unittest

from poker.core.bot import PokerBot
from poker.core.cards import Card
from poker.core.engine import Hand, Player
from poker.core.strategy import (
    OpponentStatsTracker,
    analyze_board_and_hand,
    canonical_hand,
    preflop_percentile,
    preflop_tier,
    range_monte_carlo_equity,
)
from poker.core.utils import ValueContainer


def _c(code: str) -> Card:
    suit_map = {"s": "♠", "h": "♥", "d": "♦", "c": "♣"}
    return Card(code[0], suit_map[code[1].lower()])


class TestStrategyAndStrongBots(unittest.TestCase):
    def test_preflop_tiers_and_percentiles(self):
        aa = [_c("As"), _c("Ah")]
        aks = [_c("As"), _c("Ks")]
        a5s = [_c("As"), _c("5s")]
        trash = [_c("7s"), _c("2d")]

        self.assertEqual(canonical_hand(aa), "AA")
        self.assertEqual(canonical_hand(aks), "AKs")
        self.assertEqual(canonical_hand(trash), "72o")

        self.assertEqual(preflop_tier(aa), 1)
        self.assertEqual(preflop_tier(aks), 1)
        self.assertEqual(preflop_tier(a5s), 3)
        self.assertEqual(preflop_tier(trash), 7)

        self.assertGreater(preflop_percentile(aa), preflop_percentile(aks))
        self.assertGreater(preflop_percentile(aks), preflop_percentile(a5s))
        self.assertGreater(preflop_percentile(a5s), preflop_percentile(trash))

    def test_board_texture_draws_and_blockers(self):
        # Nut flush draw + OESD (combo draw) on wet flop
        hole = [_c("Ah"), _c("Jh")]
        board = [_c("Th"), _c("9h"), _c("2c")]
        info = analyze_board_and_hand(hole, board)
        self.assertTrue(info["has_flush_draw"])
        self.assertTrue(info["has_nut_flush_draw"])
        self.assertTrue(info["has_strong_draw"])
        self.assertTrue(info["is_wet"])

        # Dry flop with top pair good kicker
        hole2 = [_c("As"), _c("Kd")]
        board2 = [_c("Kh"), _c("7c"), _c("2s")]
        info2 = analyze_board_and_hand(hole2, board2)
        self.assertTrue(info2["is_dry"])
        self.assertEqual(info2["made_category"], "top_pair_good")

        # River nut-flush blocker on a 3-heart board
        hole3 = [_c("Ah"), _c("4c")]
        board3 = [_c("Kh"), _c("9h"), _c("6h"), _c("2d"), _c("3s")]
        info3 = analyze_board_and_hand(hole3, board3)
        self.assertTrue(info3["flush_possible"])
        self.assertTrue(info3["has_flush_blocker"])

    def test_range_weighted_equity_reflects_opponent_tightness(self):
        hole = [_c("As"), _c("Qd")]
        board = [_c("Qc"), _c("8s"), _c("3d")]
        eq_vs_wide = range_monte_carlo_equity(hole, board, [0.20], simulations=160)
        eq_vs_tight = range_monte_carlo_equity(hole, board, [0.85], simulations=160)
        # Top pair top kicker has higher equity vs a wide range than vs a 3-bet/4-bet range
        self.assertGreater(eq_vs_wide, 0.70)
        self.assertGreater(eq_vs_wide, eq_vs_tight)

    def test_opponent_stats_tracker(self):
        tracker = OpponentStatsTracker()
        for i in range(10):
            hid = f"h{i}"
            tracker.on_hand_started(hid, ["Alice", "Bob"])
            # Alice always raises preflop; Bob always calls preflop and folds postflop
            tracker.on_player_acted(hid, "PreFlop", "Alice", "Raise", faced_bet=True)
            tracker.on_player_acted(hid, "PreFlop", "Bob", "Call", faced_bet=True)
            tracker.on_player_acted(hid, "Flop", "Alice", "Bet", faced_bet=False)
            tracker.on_player_acted(hid, "Flop", "Bob", "Fold", faced_bet=True)

        alice = tracker.get_player_stats("Alice")
        bob = tracker.get_player_stats("Bob")
        self.assertAlmostEqual(alice.vpip, 1.0)
        self.assertAlmostEqual(alice.pfr, 1.0)
        self.assertAlmostEqual(bob.vpip, 1.0)
        self.assertAlmostEqual(bob.pfr, 0.0)
        self.assertAlmostEqual(bob.fold_to_bet, 1.0)

    def test_bot_preflop_discipline_utg(self):
        bot = PokerBot(style="GTO_PRO", simulations=60, delay=None)
        players = [
            Player(f"P{i}", ValueContainer(2000), agent=bot, is_bot=True)
            for i in range(6)
        ]
        hand = Hand(players, dealer_idx=0, small_blind=10, clear_screen=False)
        hand.start()

        actor = hand.current_actor
        options = hand.to_dict()["turn"]["options"]

        # Trash hand UTG should fold
        actor.cards = [_c("7s"), _c("2d")]
        action, _ = bot.decide(hand, actor, options)
        self.assertEqual(action, "Fold")

        # Pocket Aces UTG should raise
        actor.cards = [_c("As"), _c("Ah")]
        action, amt = bot.decide(hand, actor, options)
        self.assertEqual(action, "Raise")
        self.assertIsNotNone(amt)
        self.assertGreaterEqual(amt, 40)

    def test_gto_preflop_charts_position_and_scenarios(self):
        from poker.core.preflop_gto import gto_preflop_probs

        # UTG should fold K7o while BTN opens K8o+; AA always raises
        self.assertEqual(gto_preflop_probs("K7o", "UTG", "rfi")[0], 0.0)
        self.assertGreater(gto_preflop_probs("K8o", "Dealer", "rfi")[0], 0.5)
        self.assertEqual(gto_preflop_probs("AA", "UTG", "rfi")[0], 1.0)
        self.assertGreater(gto_preflop_probs("AA", "CutOff", "vs_rfi", opener_pos="UTG")[0], 0.9)
        self.assertEqual(gto_preflop_probs("72o", "Big Blind", "vs_rfi", opener_pos="UTG")[2], 1.0)
        # BB defends wide vs BTN open (e.g., 97s should not fold)
        r3b, rcall, rfold = gto_preflop_probs("97s", "Big Blind", "vs_rfi", opener_pos="Dealer")
        self.assertGreater(r3b + rcall, 0.8)
        self.assertLess(rfold, 0.2)

    def test_bayesian_range_and_fast_phevaluator_equity(self):
        from poker.core.bot import _extract_action_log
        from poker.core.ranges import fast_range_equity, format_solver_range, infer_player_range

        # Verify _extract_action_log reads real Hand.history entries (excluding blind posts)
        p1 = Player("Negreanu", ValueContainer(2000), is_bot=True)
        p2 = Player("Ivey", ValueContainer(2000), is_bot=True)
        p3 = Player("Jungleman", ValueContainer(2000), is_bot=True)
        live_hand = Hand([p1, p2, p3], dealer_idx=0, small_blind=10, clear_screen=False)
        live_hand.start()
        actor_name = live_hand.current_actor.name
        live_hand.apply_action(actor_name, "Raise", amount=60)
        extracted = _extract_action_log(live_hand)
        self.assertEqual(len(extracted), 1)
        self.assertEqual(extracted[0]["player"], actor_name)
        self.assertEqual(extracted[0]["action"], "Raise")
        self.assertEqual(extracted[0]["street"], "PreFlop")

        log = [
            {"street": "PreFlop", "player": "Villain", "position": "UTG", "action": "Raise"},
            {"street": "PreFlop", "player": "Hero", "position": "Dealer", "action": "Call"},
        ]
        v_range = infer_player_range("Villain", "UTG", log)
        r_str = format_solver_range(v_range)
        self.assertIn("AA", v_range)
        self.assertNotIn("72o", v_range)
        self.assertIn("AA", r_str)

        # AA vs UTG opening range on dry 8-5-2 rainbow should be strong favorite
        eq = fast_range_equity(
            [_c("As"), _c("Ah")],
            [_c("8c"), _c("5d"), _c("2h")],
            [v_range],
            iterations=400,
        )
        self.assertGreater(eq, 0.72)

    def test_rust_dcfr_postflop_solver_bridge_and_bot(self):
        from poker.core.solver_bridge import get_postflop_solver

        solver = get_postflop_solver()
        if not solver.is_available():
            self.skipTest("Rust poker-solver binary not built")

        self.assertTrue(solver.ping())
        # River spot: KsJs has nut straight on Td9d6h Qc 7s facing a 120 bet -> must never fold
        actions = solver.solve(
            street="River",
            flop="Td9d6h",
            turn="Qc",
            river="7s",
            oop_range="66+,A8s+,AJo+,K9s+,KQo,QTs+,JTs",
            ip_range="QQ-22,AQs-A2s,ATo+,K5s+,KJo+,Q8s+,J8s+,T7s+",
            starting_pot=200,
            effective_stack=900,
            hero_is_ip=True,
            hero_hand="KsJs",
            facing_bet=120,
            checked_to=False,
            max_iterations=120,
        )
        self.assertIsNotNone(actions)
        fold_prob = next((a["prob"] for a in actions if a["action"] == "Fold"), 0.0)
        raise_or_jam = sum(
            a["prob"] for a in actions if a["action"] in ("Raise", "AllIn")
        )
        self.assertLess(fold_prob, 0.01)
        self.assertGreater(raise_or_jam, 0.75)

        # End-to-end PokerBot with use_solver=True on a heads-up River spot
        bot = PokerBot(style="GTO_PRO", delay=None, use_solver=True)
        p1 = Player("OOP", ValueContainer(1800), agent=bot, is_bot=True)
        p2 = Player("IP", ValueContainer(1800), agent=bot, is_bot=True)
        hand = Hand([p1, p2], dealer_idx=1, small_blind=10, clear_screen=False)
        hand.start()
        hand.street = 5
        hand.comcards = [_c("Td"), _c("9d"), _c("6h"), _c("Qc"), _c("7s")]
        p1.curbet = 0
        p2.curbet = 0
        p2.cards = [_c("Ks"), _c("Js")]
        hand.pots[0].players_stakes[p1] = ValueContainer(100)
        hand.pots[0].players_stakes[p2] = ValueContainer(100)
        action, amt = bot.decide(hand, p2, ["Check", "Bet", "AllIn"])
        self.assertIn(action, ("Bet", "AllIn"))

    def test_gpu_engine_evaluator_multiway_and_flop_dcfr(self):
        from poker.core.gpu_engine import (
            ASCII_TO_INT,
            GPU_STATS,
            eval_7cards_gpu,
            get_gpu_device,
            gpu_flop_dcfr_decide,
            gpu_multiway_ev_decide,
            is_gpu_available,
        )
        from poker.core.preflop_gto import parse_range_spec

        if not is_gpu_available():
            self.skipTest("CUDA GPU not available")

        import torch
        from phevaluator import evaluate_cards

        # 1. Verify exact 7-card GPU evaluator ordering against phevaluator across 500 random matchups
        dev = get_gpu_device()
        deck = list(ASCII_TO_INT.keys())
        import random

        rng = random.Random(42)
        hands_a, hands_b = [], []
        for _ in range(250):
            sample = rng.sample(deck, 9)
            board = sample[:5]
            hands_a.append(sample[5:7] + board)
            hands_b.append(sample[7:9] + board)

        t_a = torch.tensor([[ASCII_TO_INT[c] for c in h] for h in hands_a], dtype=torch.int32, device=dev)
        t_b = torch.tensor([[ASCII_TO_INT[c] for c in h] for h in hands_b], dtype=torch.int32, device=dev)
        scores_a = eval_7cards_gpu(t_a).cpu().tolist()
        scores_b = eval_7cards_gpu(t_b).cpu().tolist()

        for ha, hb, sa, sb in zip(hands_a, hands_b, scores_a, scores_b):
            pa = evaluate_cards(*ha)
            pb = evaluate_cards(*hb)
            # phevaluator: lower is stronger; eval_7cards_gpu: higher is stronger
            expected = 1 if pa < pb else (-1 if pa > pb else 0)
            actual = 1 if sa > sb else (-1 if sa < sb else 0)
            self.assertEqual(actual, expected, f"Mismatch on {ha} vs {hb}")

        # 2. GPU-batched multiway EV search (3 opponents on Flop with top set -> must bet/raise, never fold)
        opp_r = parse_range_spec("66+,A9s+,KTs+,QTs+,JTs,ATo+,KQo")
        act, amt = gpu_multiway_ev_decide(
            hero_cards=[_c("As"), _c("Ad")],
            board_cards=[_c("Ah"), _c("7c"), _c("2d")],
            opp_ranges=[opp_r, opp_r, opp_r],
            options=["Fold", "Call", "Raise", "AllIn"],
            to_call=40,
            pot=160,
            bb=20,
            chip_unit=10,
            stack=1900,
            street=3,
            min_raise_add=80,
            num_samples=4096,
        )
        self.assertIn(act, ("Call", "Raise", "AllIn"))

        # 3. GPU Tensor-DCFR Flop solver + isomorphic cache hit
        oop_r = parse_range_spec("66+,A9s+,KTs+,QTs+,JTs,ATo+,KQo")
        ip_r = parse_range_spec("55+,A8s+,K9s+,Q9s+,J9s+,T9s,AJo+,KQo")
        hits_before = GPU_STATS["flop_cache_hits"]
        act1, _ = gpu_flop_dcfr_decide(
            hero_cards=[_c("As"), _c("Ah")],
            flop_cards=[_c("Kd"), _c("8c"), _c("3h")],
            oop_range_dict=oop_r,
            ip_range_dict=ip_r,
            hero_is_ip=False,
            starting_pot=120,
            effective_stack=1800,
            facing_bet=0,
            options=["Check", "Bet", "AllIn"],
            bb=20,
            chip_unit=10,
            stack=1800,
            hero_cur=0,
            min_raise_add=20,
        )
        self.assertIn(act1, ("Check", "Bet", "AllIn"))
        # Same suit-isomorphic flop (Kc 8h 3s) should hit the isomorphic cache!
        act2, _ = gpu_flop_dcfr_decide(
            hero_cards=[_c("Ad"), _c("As")],
            flop_cards=[_c("Kc"), _c("8h"), _c("3s")],
            oop_range_dict=oop_r,
            ip_range_dict=ip_r,
            hero_is_ip=False,
            starting_pot=120,
            effective_stack=1800,
            facing_bet=0,
            options=["Check", "Bet", "AllIn"],
            bb=20,
            chip_unit=10,
            stack=1800,
            hero_cur=0,
            min_raise_add=20,
        )
        self.assertIn(act2, ("Check", "Bet", "AllIn"))
        self.assertGreater(GPU_STATS["flop_cache_hits"], hits_before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
