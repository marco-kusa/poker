import random
from typing import Optional

from poker.core.strategy import (
    OpponentStatsTracker,
    POLAR_3BET_BLUFFS,
    POLAR_4BET_BLUFFS,
    analyze_board_and_hand,
    canonical_hand,
    is_in_position,
    position_index,
    preflop_percentile,
    preflop_tier,
    range_monte_carlo_equity,
)
from poker.core.utils import GetTotalPotsValue

# Realistic human first names for bots (always paired with `is_bot=True` / BOT tag)
BOT_NAMES = [
    "Elena",
    "Marcus",
    "Sofia",
    "Liam",
    "Nadia",
    "Devon",
    "Chloe",
    "Victor",
    "Maya",
    "Julian",
    "Tessa",
    "Owen",
    "Hannah",
    "Lucas",
    "Aria",
    "Noah",
    "Claire",
    "Ethan",
    "Zoe",
    "Caleb",
    "Layla",
    "Miles",
    "Ruby",
    "Sam",
]

# Winning-regular & realistic casino archetypes:
# - tightness:      hand-selection strictness (higher = tighter)
# - aggression:     value-bet, 3-bet, and c-bet initiative (0..1)
# - bluff_freq:     controlled semi-bluff & river blocker-bluff rate
# - call_looseness: willingness to defend bluff-catchers / peel draws
# - trap_freq:      tendency to slow-play monsters on dry boards / check-raise
STYLES = {
    "GTO_PRO": {
        "tightness": 0.03,
        "aggression": 0.68,
        "bluff_freq": 0.24,
        "call_looseness": 0.02,
        "trap_freq": 0.18,
    },
    "TAG": {
        "tightness": 0.06,
        "aggression": 0.66,
        "bluff_freq": 0.18,
        "call_looseness": 0.00,
        "trap_freq": 0.12,
    },
    "LAG": {
        "tightness": -0.04,
        "aggression": 0.78,
        "bluff_freq": 0.30,
        "call_looseness": 0.05,
        "trap_freq": 0.15,
    },
    "TRAPPY_REG": {
        "tightness": 0.04,
        "aggression": 0.60,
        "bluff_freq": 0.20,
        "call_looseness": 0.03,
        "trap_freq": 0.34,
    },
    "NIT": {
        "tightness": 0.12,
        "aggression": 0.48,
        "bluff_freq": 0.08,
        "call_looseness": -0.04,
        "trap_freq": 0.10,
    },
    "BALANCED": {
        "tightness": 0.03,
        "aggression": 0.62,
        "bluff_freq": 0.20,
        "call_looseness": 0.02,
        "trap_freq": 0.16,
    },
    "CALLING_STATION": {
        "tightness": -0.05,
        "aggression": 0.34,
        "bluff_freq": 0.08,
        "call_looseness": 0.10,
        "trap_freq": 0.08,
    },
}

# Weighted selection for table lineups: mostly tough, disciplined regs with occasional variety
DEFAULT_STYLE_WEIGHTS = [
    ("GTO_PRO", 30),
    ("TAG", 25),
    ("LAG", 18),
    ("TRAPPY_REG", 12),
    ("BALANCED", 8),
    ("NIT", 4),
    ("CALLING_STATION", 3),
]


def _pick_default_style() -> str:
    styles, weights = zip(*DEFAULT_STYLE_WEIGHTS)
    return random.choices(styles, weights=weights, k=1)[0]


def _parse_hand_narrative(hand):
    """
    Extract key narrative context from `hand.history`:
    - current street aggression count
    - preflop aggressor (last player to raise preflop)
    - per-player aggression count across the hand (for range estimation)
    - last aggressor on the current street
    """
    street_aggressions = 0
    preflop_aggressor = None
    last_street_aggressor = None
    player_agg = {}
    player_preflop_raises = {}

    cur_street = "PreFlop"
    for entry in hand.history:
        if not isinstance(entry, (list, tuple)) or not entry:
            continue
        if entry[0] == "New Street:":
            cur_street = entry[1] if len(entry) > 1 else cur_street
            street_aggressions = 0
            last_street_aggressor = None
            continue
        if len(entry) >= 3 and entry[0] != "Hand Id:":
            pname = entry[1]
            act = entry[2]
            if act in ("Bet", "Raise", "MinRaise", "AllIn"):
                street_aggressions += 1
                last_street_aggressor = pname
                player_agg[pname] = player_agg.get(pname, 0) + 1
                if cur_street == "PreFlop":
                    preflop_aggressor = pname
                    player_preflop_raises[pname] = player_preflop_raises.get(pname, 0) + 1

    return {
        "street_aggressions": street_aggressions,
        "preflop_aggressor": preflop_aggressor,
        "last_street_aggressor": last_street_aggressor,
        "player_agg": player_agg,
        "player_preflop_raises": player_preflop_raises,
    }


def _count_street_aggressions(hand) -> int:
    return _parse_hand_narrative(hand)["street_aggressions"]


class PokerBot(object):
    def __init__(
        self,
        style: Optional[str] = None,
        simulations: int = 130,
        delay=(1.8, 6.75),
        tracker: Optional[OpponentStatsTracker] = None,
    ):
        if style is None:
            style = _pick_default_style()
        elif style not in STYLES:
            raise ValueError(f"Unknown bot style: {style!r}")
        self.style = style
        self.simulations = simulations
        # None disables delays (used in tests); tuple (min_s, max_s) scales human pacing
        self.delay = delay
        self.tracker = tracker

        cfg = STYLES[style]
        self.tightness = cfg["tightness"]
        self.aggression = cfg["aggression"]
        self.bluff_freq = cfg["bluff_freq"]
        self.call_looseness = cfg["call_looseness"]
        self.trap_freq = cfg["trap_freq"]

    def _size_bet(self, target_add, min_add, stack, unit=10):
        """Clamp a desired additional bet to legal [min_add, stack], rounded to chip unit."""
        step = max(5, unit)
        rounded = int(round(target_add / float(step)) * step)
        return max(min_add, min(rounded, stack))

    def _estimate_opponent_floors(self, hand, player, narrative):
        """
        Estimate each remaining opponent's preflop/action-conditioned range floor
        for range-weighted Monte Carlo equity.
        """
        floors = []
        for opp in hand.players:
            if opp is player or opp.curbet == "Fold":
                continue
            pf_raises = narrative["player_preflop_raises"].get(opp.name, 0)
            total_agg = narrative["player_agg"].get(opp.name, 0)

            if pf_raises >= 2:
                floor = 0.78  # 3-bet/4-bet range
            elif pf_raises == 1:
                floor = 0.54  # open-raise range
            else:
                floor = 0.34  # calling / blind defense range

            # Tighten estimated range if opponent has been firing postflop
            if total_agg > pf_raises:
                floor = min(0.84, floor + 0.10 * (total_agg - pf_raises))

            # Adjust using live table HUD stats if available
            if self.tracker is not None:
                st = self.tracker.get_player_stats(opp.name)
                if st.hands >= 8:
                    # Loose player -> wider range; nit -> tighter range
                    floor += (0.26 - st.vpip) * 0.65

            floors.append(max(0.18, min(0.86, floor)))
        return floors

    def _exploit_adjustments(self, hand, player, narrative):
        """
        Compute live exploitative adjustments against the primary villain
        (the last aggressor or remaining heads-up opponent).
        """
        bluff_mult = 1.0
        value_thin_bonus = 0.0
        call_wider_bonus = 0.0

        if self.tracker is None:
            return bluff_mult, value_thin_bonus, call_wider_bonus

        opps = [p for p in hand.players if p is not player and p.curbet != "Fold"]
        if not opps:
            return bluff_mult, value_thin_bonus, call_wider_bonus

        primary_name = narrative["last_street_aggressor"] or opps[0].name
        st = self.tracker.get_player_stats(primary_name)
        if st.hands < 8:
            return bluff_mult, value_thin_bonus, call_wider_bonus

        # Against players who over-fold to bets: bluff more, value-bet slightly less thin
        if st.fold_to_bet >= 0.58:
            bluff_mult = 1.35
        # Against calling stations: drastically cut bluffs, value-bet thinner!
        elif st.fold_to_bet <= 0.32 or st.vpip >= 0.44:
            bluff_mult = 0.45
            value_thin_bonus = 0.06

        # Against hyper-aggressive maniacs: bluff-catch wider
        if st.aggression_factor >= 2.8 or st.pfr >= 0.32:
            call_wider_bonus = 0.05

        return bluff_mult, value_thin_bonus, call_wider_bonus

    def think_time(self, hand, player, options, chosen_action, amount=None):
        """
        Compute a realistic human thinking duration (seconds) based on decision complexity.
        Returns 0.0 when `self.delay` is None.
        """
        if not self.delay:
            return 0.0

        lo, hi = self.delay
        highest_bet = max(
            (p.curbet for p in hand.players if isinstance(p.curbet, int)),
            default=0,
        )
        to_call = min(max(0, highest_bet - player.curbet), player.stack.value)
        stack = max(1, player.stack.value)
        call_ratio = to_call / stack
        aggressions = _count_street_aggressions(hand)

        if chosen_action == "Fold" and hand.street == 2 and player.curbet == 0:
            base = random.triangular(lo * 0.65, lo * 1.4, lo * 0.95)
        elif chosen_action == "Check" or (chosen_action == "Call" and call_ratio < 0.08):
            base = random.triangular(lo * 0.9, (lo + hi) * 0.55, lo * 1.25)
        elif (
            chosen_action == "AllIn"
            or call_ratio >= 0.25
            or aggressions >= 2
            or (hand.street == 5 and to_call > 0)
        ):
            base = random.triangular(lo * 1.5, hi * 1.3, hi * 0.95)
            if random.random() < 0.14:
                base += random.uniform(1.0, 2.0)
        else:
            base = random.triangular(lo * 1.0, hi * 0.9, (lo + hi) * 0.48)

        return max(0.4, round(base, 2))

    def decide(self, hand, player, options):
        """
        Pure decision logic: return (action_name, betsize_or_None) where betsize is
        additional chips to put in. Delays are handled by the caller via `think_time()`.
        """
        highest_bet = max(
            (p.curbet for p in hand.players if isinstance(p.curbet, int)),
            default=0,
        )
        to_call = min(max(0, highest_bet - player.curbet), player.stack.value)
        pot = GetTotalPotsValue(hand.pots)
        pot_odds = (to_call / (pot + to_call)) if (pot + to_call) > 0 else 0.0
        bb = 2 * hand.small_blind
        chip_unit = max(5, hand.small_blind)
        stack = player.stack.value
        call_stack_ratio = (to_call / stack) if stack > 0 else 1.0
        narrative = _parse_hand_narrative(hand)
        aggressions = narrative["street_aggressions"]

        num_opponents = sum(
            1 for p in hand.players if p is not player and p.curbet != "Fold"
        )

        # --- PRE-FLOP (GTO Positional Ranges) ---
        if hand.street == 2:
            return self._decide_preflop(
                hand,
                player,
                options,
                to_call,
                pot,
                pot_odds,
                bb,
                chip_unit,
                stack,
                call_stack_ratio,
                aggressions,
                num_opponents,
                narrative,
            )

        # --- POST-FLOP (Range-Weighted Equity + Texture + Draws + Blockers + SPR) ---
        opp_floors = self._estimate_opponent_floors(hand, player, narrative)
        range_equity = range_monte_carlo_equity(
            player.cards, hand.comcards, opp_floors, simulations=self.simulations
        )
        analysis = analyze_board_and_hand(player.cards, hand.comcards)
        return self._decide_postflop(
            hand,
            player,
            options,
            range_equity,
            analysis,
            to_call,
            pot,
            pot_odds,
            bb,
            chip_unit,
            stack,
            call_stack_ratio,
            aggressions,
            num_opponents,
            narrative,
        )

    def _decide_preflop(
        self,
        hand,
        player,
        options,
        to_call,
        pot,
        pot_odds,
        bb,
        chip_unit,
        stack,
        call_stack_ratio,
        aggressions,
        num_opponents,
        narrative,
    ):
        code = canonical_hand(player.cards)
        tier = preflop_tier(player.cards)
        pct = preflop_percentile(player.cards)
        pos_idx = position_index(player.position)
        in_pos = is_in_position(hand, player)
        is_bb = "Big Blind" in (player.position or "")
        is_sb = "Small Blind" in (player.position or "")

        bluff_mult, _, _ = self._exploit_adjustments(hand, player, narrative)

        # Max tier to open-raise first-in by position (UTG=3, MP=3..4, HJ=4, CO=4..5, BTN=5..6)
        rfi_max_tier_by_pos = {0: 3, 1: 3, 2: 4, 3: 5, 4: 5}
        max_open_tier = rfi_max_tier_by_pos.get(pos_idx, 4)
        if self.tightness <= -0.02 and pos_idx >= 3:
            max_open_tier = min(6, max_open_tier + 1)
        elif self.tightness >= 0.10:
            max_open_tier = max(2, max_open_tier - 1)

        # Case A: Checked to BB (unraised limped pot)
        if to_call == 0:
            if (tier <= 3 or (tier == 4 and random.random() < self.aggression * 0.6)) and "Raise" in options:
                min_add = max(1, player.GetMinRaise(hand) - player.curbet)
                limpers = max(1, (pot - (hand.small_blind + bb)) // max(1, bb))
                desired = int(bb * (3.0 + 0.8 * limpers))
                size = self._size_bet(desired, min_add, stack, chip_unit)
                if size < stack:
                    return "Raise", size
            if "Check" in options:
                return "Check", None
            return options[0], None

        # Case B: Unopened pot (or limpers only -> aggressions == 0)
        if aggressions == 0:
            limpers = max(0, (pot - (hand.small_blind + bb)) // max(1, bb))
            should_open = tier <= max_open_tier or (
                tier == max_open_tier + 1
                and pos_idx >= 3
                and random.random() < (0.35 + self.aggression * 0.25)
            )
            if should_open and "Raise" in options:
                min_add = max(1, player.GetMinRaise(hand) - player.curbet)
                # Modern GTO open sizing: 2.3x-2.5x BTN/CO, 2.5x-2.8x EP/MP, 3x SB, +0.8x per limper
                base_mult = 3.0 if is_sb else (2.4 if pos_idx >= 3 else 2.6)
                target_total = int(bb * (base_mult + 0.8 * limpers))
                desired_add = max(min_add, target_total - player.curbet)
                size = self._size_bet(desired_add, min_add, stack, chip_unit)
                if size < stack:
                    return "Raise", size
                if tier <= 2 and "AllIn" in options:
                    return "AllIn", None

            # Disciplined: only complete SB or over-limp very cheaply with speculative hands
            if (
                (is_sb or limpers >= 1)
                and tier <= 5
                and call_stack_ratio <= 0.03
                and self.call_looseness >= 0.02
                and "Call" in options
            ):
                return "Call", None

            return "Fold", None

        # Case C: Facing an open raise (aggressions == 1)
        if aggressions == 1:
            # Value 3-bet range: Tier 1 always, Tier 2 frequently (especially IP or vs late opens)
            is_value_3bet = tier == 1 or (
                tier == 2 and random.random() < (0.45 + self.aggression * 0.45)
            )
            # Polarized 3-bet bluffs with blockers (A5s-A2s, suited connectors/broadways)
            is_bluff_3bet = (
                code in POLAR_3BET_BLUFFS
                and num_opponents <= 2
                and call_stack_ratio < 0.12
                and random.random() < (self.bluff_freq * 0.75 * bluff_mult)
            )

            if (is_value_3bet or is_bluff_3bet) and "Raise" in options:
                min_add = max(1, player.GetMinRaise(hand) - player.curbet)
                highest = max(
                    (p.curbet for p in hand.players if isinstance(p.curbet, int)),
                    default=bb,
                )
                # GTO 3-bet sizing: ~3.0x IP, ~3.8x OOP
                mult = random.uniform(2.8, 3.2) if in_pos else random.uniform(3.4, 4.0)
                target_total = int(highest * mult)
                desired_add = max(min_add, target_total - player.curbet)
                size = self._size_bet(desired_add, min_add, stack, chip_unit)
                if size < stack * 0.60:
                    return "Raise", size
                if tier == 1 and "AllIn" in options:
                    return "AllIn", None

            # Calling an open raise: BB gets a good price; IP flats playable hands; OOP folds weak offsuit
            if is_bb and call_stack_ratio <= 0.08:
                defend_tier = 5 if to_call <= bb * 2.5 else 4
                if self.call_looseness >= 0.04:
                    defend_tier = min(6, defend_tier + 1)
                if tier <= defend_tier and "Call" in options:
                    return "Call", None
            elif in_pos and call_stack_ratio <= 0.09:
                flat_tier = 4 if self.tightness >= 0.05 else 5
                if tier <= flat_tier and "Call" in options:
                    return "Call", None
            else:
                # Out of position or facing a large open: stay tight
                call_needed = max(0.58, pot_odds + 0.18 + call_stack_ratio * 0.35)
                if pct + self.call_looseness - self.tightness >= call_needed:
                    if "Call" in options:
                        return "Call", None
                    if "AllIn" in options and tier == 1:
                        return "AllIn", None

            return "Fold", None

        # Case D: Facing a 3-bet / 4-bet+ (aggressions >= 2)
        is_4bet_value = code in ("AA", "KK", "QQ", "AKs") or (
            code == "AKo" and aggressions == 2 and random.random() < 0.65
        )
        is_4bet_bluff = (
            aggressions == 2
            and code in POLAR_4BET_BLUFFS
            and call_stack_ratio < 0.18
            and random.random() < (self.bluff_freq * 0.35 * bluff_mult)
        )

        if (is_4bet_value or is_4bet_bluff) and aggressions < 4:
            if "Raise" in options:
                min_add = max(1, player.GetMinRaise(hand) - player.curbet)
                highest = max(
                    (p.curbet for p in hand.players if isinstance(p.curbet, int)),
                    default=bb,
                )
                desired_add = max(min_add, int(highest * 2.3) - player.curbet)
                size = self._size_bet(desired_add, min_add, stack, chip_unit)
                if size < stack * 0.75:
                    return "Raise", size
            if "AllIn" in options and code in ("AA", "KK", "QQ", "AKs"):
                return "AllIn", None

        # Calling a 3-bet (IP with strong suited hands/pairs; tighter OOP or vs 4-bet)
        if aggressions == 2 and call_stack_ratio <= 0.20:
            if tier == 1 or (tier == 2 and (in_pos or call_stack_ratio <= 0.12)):
                if "Call" in options:
                    return "Call", None
            if in_pos and tier == 3 and call_stack_ratio <= 0.11 and random.random() < 0.55:
                if "Call" in options:
                    return "Call", None

        if "AllIn" in options and code in ("AA", "KK"):
            return "AllIn", None

        return "Fold", None

    def _decide_postflop(
        self,
        hand,
        player,
        options,
        equity,
        info,
        to_call,
        pot,
        pot_odds,
        bb,
        chip_unit,
        stack,
        call_stack_ratio,
        aggressions,
        num_opponents,
        narrative,
    ):
        street = hand.street  # 3=Flop, 4=Turn, 5=River
        spr = stack / max(pot, bb)
        is_pfa = narrative["preflop_aggressor"] == player.name
        in_pos = is_in_position(hand, player)
        cat = info["made_category"]
        strong_value = cat in ("monster", "flush", "straight", "trips_or_set", "two_pair")
        good_one_pair = cat in ("overpair", "top_pair_good")
        medium_pair = cat in ("top_pair_weak", "middle_pair")

        bluff_mult, value_thin_bonus, call_wider_bonus = self._exploit_adjustments(
            hand, player, narrative
        )

        # Effective strength adjusts equity for board danger & personal tightness
        eff = equity - self.tightness * 0.5 + random.uniform(-0.025, 0.025)

        # ===================== FACING A POSTFLOP BET / RAISE =====================
        if to_call > 0:
            # 1. Value Raise / Check-Raise with very strong hands
            should_value_raise = (
                (strong_value and equity >= 0.72)
                or (good_one_pair and spr <= 2.5 and aggressions == 1 and equity >= 0.68)
            )
            # Slow-play / trap occasionally on dry boards in position
            if should_value_raise and info["is_dry"] and in_pos and street < 5 and random.random() < self.trap_freq:
                should_value_raise = False

            # 2. Semi-bluff raise on Flop/Turn with strong draws (nut flush draw, combo draw, OESD)
            should_semibluff_raise = (
                street < 5
                and aggressions == 1
                and num_opponents == 1
                and (info["is_combo_draw"] or info["has_nut_flush_draw"] or (info["has_flush_draw"] and not info["is_paired"]))
                and call_stack_ratio < 0.22
                and random.random() < (self.bluff_freq * 0.75 * bluff_mult)
            )

            # 3. Rare polarized river blocker bluff-raise
            should_river_bluff_raise = (
                street == 5
                and aggressions == 1
                and num_opponents == 1
                and cat == "air"
                and info["has_flush_blocker"]
                and call_stack_ratio < 0.25
                and random.random() < (self.bluff_freq * 0.25 * bluff_mult)
            )

            if (
                (should_value_raise or should_semibluff_raise or should_river_bluff_raise)
                and (aggressions < 2 or equity >= 0.85)
                and "Raise" in options
            ):
                min_add = max(1, player.GetMinRaise(hand) - player.curbet)
                highest = max(
                    (p.curbet for p in hand.players if isinstance(p.curbet, int)),
                    default=bb,
                )
                mult = random.uniform(2.5, 3.0) if street == 3 else random.uniform(2.2, 2.6)
                target_total = int(highest * mult)
                desired_add = max(min_add, target_total - player.curbet)
                size = self._size_bet(desired_add, min_add, stack, chip_unit)
                if size < stack * 0.70 or equity >= 0.82 or (info["is_combo_draw"] and spr <= 3.0):
                    if size >= stack and "AllIn" in options:
                        return "AllIn", None
                    return "Raise", size

            # 4. Calling decision: pot odds + implied odds for draws + SPR/multi-street discipline
            implied_bonus = 0.0
            if street < 5:
                if info["is_combo_draw"]:
                    implied_bonus = 0.14
                elif info["has_nut_flush_draw"] or info["has_flush_draw"]:
                    implied_bonus = 0.09
                elif info["has_oesd"]:
                    implied_bonus = 0.07
                elif info["has_gutshot"] and info["overcards"] >= 1:
                    implied_bonus = 0.03

            # Penalize calling huge chunks of stack with just one pair on dangerous boards
            danger_penalty = 0.0
            if not strong_value:
                if info["four_flush_board"] and cat != "flush":
                    danger_penalty += 0.18
                if aggressions >= 2:
                    danger_penalty += 0.14
                if call_stack_ratio >= 0.45 and spr >= 3.0:
                    danger_penalty += 0.14
                elif call_stack_ratio >= 0.25:
                    danger_penalty += 0.07

            # Never fold strong two-pair+ to a single normal bet unless 4-flush board
            if strong_value and not (info["four_flush_board"] and cat != "flush") and aggressions <= 1:
                if "Call" in options:
                    return "Call", None
                if "AllIn" in options:
                    return "AllIn", None

            call_threshold = pot_odds + 0.02 + danger_penalty
            if eff + implied_bonus + self.call_looseness + call_wider_bonus >= call_threshold:
                if "Call" in options:
                    return "Call", None
                if "AllIn" in options and (equity >= 0.58 or info["is_combo_draw"]):
                    return "AllIn", None

            return "Fold", None

        # ===================== CHECKED TO US POSTFLOP =====================
        if "Bet" not in options:
            return "Check" if "Check" in options else options[0], None

        # Determine whether to value-bet, c-bet, semi-bluff, or check back for pot control
        bet_reason = None
        bet_frac = 0.50

        # 1. Strong value hands (two pair+, sets, straights, flushes, monsters)
        if strong_value:
            # Occasional slow-play trap on dry boards when heads-up
            if street < 5 and info["is_dry"] and num_opponents == 1 and random.random() < self.trap_freq:
                return "Check", None
            bet_reason = "value_strong"
            bet_frac = random.uniform(0.60, 0.80) if (info["is_wet"] or street == 5) else random.uniform(0.45, 0.65)

        # 2. Good one pair (overpair / top pair good kicker)
        elif good_one_pair:
            if street == 5 and (info["four_flush_board"] or (num_opponents >= 2 and equity < 0.55)):
                return "Check", None
            if equity + value_thin_bonus >= 0.56 or (is_pfa and street == 3):
                bet_reason = "value_medium"
                bet_frac = random.uniform(0.33, 0.45) if info["is_dry"] else random.uniform(0.52, 0.68)

        # 3. Medium showdown value (top pair weak / middle pair): mostly check for pot control
        elif medium_pair:
            if is_pfa and street == 3 and info["is_dry"] and num_opponents == 1 and random.random() < 0.55:
                bet_reason = "cbet_small"
                bet_frac = random.uniform(0.30, 0.38)
            elif street == 5 and value_thin_bonus > 0 and equity >= 0.58 and num_opponents == 1:
                # Thin value vs calling station
                bet_reason = "value_thin"
                bet_frac = random.uniform(0.38, 0.52)

        # 4. Semi-bluffing strong draws on Flop / Turn
        elif street < 5 and info["has_strong_draw"]:
            semi_prob = (0.72 if info["is_combo_draw"] else 0.52) * (1.0 if num_opponents == 1 else 0.6) * bluff_mult
            if random.random() < semi_prob:
                bet_reason = "semi_bluff"
                bet_frac = random.uniform(0.55, 0.72)

        # 5. Range C-bet on dry boards when we have preflop initiative (PFA)
        elif is_pfa and street == 3 and info["is_dry"] and num_opponents <= 2:
            cbet_prob = (0.68 if num_opponents == 1 else 0.38) * bluff_mult
            if random.random() < cbet_prob:
                bet_reason = "cbet_range"
                bet_frac = random.uniform(0.30, 0.38)

        # 6. Polarized River Bluffs (prefer missed draws & flush blockers!)
        elif street == 5 and num_opponents == 1 and cat in ("air", "weak_pair"):
            blocker_bonus = 1.6 if info["has_flush_blocker"] else 0.85
            if random.random() < (self.bluff_freq * 0.9 * blocker_bonus * bluff_mult):
                bet_reason = "river_bluff"
                bet_frac = random.uniform(0.62, 0.82)

        # 7. Delayed stab IP when everyone checked to us on turn/flop
        elif street < 5 and in_pos and num_opponents == 1 and (info["overcards"] >= 2 or info["has_gutshot"]):
            if random.random() < (self.bluff_freq * 0.8 * bluff_mult):
                bet_reason = "stab"
                bet_frac = random.uniform(0.40, 0.55)

        if bet_reason is None:
            return "Check", None

        min_add = bb
        desired = max(min_add, int(pot * bet_frac))
        # Cap non-monster bets so we don't punt deep stacks
        if bet_reason not in ("value_strong", "river_bluff") and spr >= 3.0:
            desired = min(desired, max(min_add, int(stack * 0.45)))

        size = self._size_bet(desired, min_add, stack, chip_unit)
        if size >= stack:
            if (strong_value or (good_one_pair and spr <= 2.2) or info["is_combo_draw"]) and "AllIn" in options:
                return "AllIn", None
            return "Check", None

        return "Bet", size
