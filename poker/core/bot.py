import random
from poker.core.cards import Deck, HandRank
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

# Base rank values used by the Chen pre-flop formula
CHEN_VALUES = {
    "A": 10.0,
    "K": 8.0,
    "Q": 7.0,
    "J": 6.0,
    "T": 5.0,
    "9": 4.5,
    "8": 4.0,
    "7": 3.5,
    "6": 3.0,
    "5": 2.5,
    "4": 2.0,
    "3": 1.5,
    "2": 1.0,
}

RANK_ORDER = {
    "2": 2,
    "3": 3,
    "4": 4,
    "5": 5,
    "6": 6,
    "7": 7,
    "8": 8,
    "9": 9,
    "T": 10,
    "J": 11,
    "Q": 12,
    "K": 13,
    "A": 14,
}

# Balanced personality profiles:
# - tightness:      hand-selection strictness (higher = tighter)
# - aggression:     propensity to bet/raise with strong hands
# - bluff_freq:     controlled bluff frequency in good spots (heads-up / late pos)
# - call_looseness: willingness to peel marginal prices on small/medium bets
STYLES = {
    "TAG": {
        "tightness": 0.07,
        "aggression": 0.62,
        "bluff_freq": 0.08,
        "call_looseness": 0.01,
    },
    "LAG": {
        "tightness": -0.02,
        "aggression": 0.74,
        "bluff_freq": 0.14,
        "call_looseness": 0.04,
    },
    "NIT": {
        "tightness": 0.14,
        "aggression": 0.42,
        "bluff_freq": 0.03,
        "call_looseness": -0.03,
    },
    "CALLING_STATION": {
        "tightness": -0.03,
        "aggression": 0.25,
        "bluff_freq": 0.03,
        "call_looseness": 0.08,
    },
    "BALANCED": {
        "tightness": 0.04,
        "aggression": 0.54,
        "bluff_freq": 0.07,
        "call_looseness": 0.02,
    },
}


def _chen_score(cards):
    """Estimate pre-flop hand strength normalized roughly to [0.05, 0.96]."""
    c1, c2 = cards[0], cards[1]
    r1, r2 = RANK_ORDER[c1.rank], RANK_ORDER[c2.rank]
    if r2 > r1:
        c1, c2 = c2, c1
        r1, r2 = r2, r1

    score = CHEN_VALUES[c1.rank]

    if r1 == r2:
        score = max(5.0, score * 2.0)
    else:
        if c1.suit == c2.suit:
            score += 2.0
        gap = r1 - r2 - 1
        if gap == 1:
            score -= 1.0
        elif gap == 2:
            score -= 2.0
        elif gap == 3:
            score -= 4.0
        elif gap >= 4:
            score -= 5.0
        if gap <= 1 and r1 < 12:
            score += 1.0

    return max(0.05, min(0.96, (score + 1.0) / 21.0))


def _monte_carlo_equity(hole_cards, board_cards, num_opponents, simulations=200):
    """Estimate win/tie equity via random runouts against active opponents."""
    if num_opponents <= 0:
        return 1.0

    known = {(c.rank, c.suit) for c in hole_cards} | {
        (c.rank, c.suit) for c in board_cards
    }
    remaining = [c for c in Deck().contents if (c.rank, c.suit) not in known]

    cards_needed_board = max(0, 5 - len(board_cards))
    total_draw = cards_needed_board + (2 * num_opponents)
    if total_draw > len(remaining):
        return 0.5

    wins = 0.0
    for _ in range(simulations):
        sample = random.sample(remaining, total_draw)
        sim_board = list(board_cards) + sample[:cards_needed_board]
        my_strength = HandRank(list(hole_cards) + sim_board)["strength"]

        offset = cards_needed_board
        tied = 0
        beaten = False
        for i in range(num_opponents):
            opp_hole = sample[offset + 2 * i : offset + 2 * i + 2]
            opp_strength = HandRank(opp_hole + sim_board)["strength"]
            if opp_strength > my_strength:
                beaten = True
                break
            elif opp_strength == my_strength:
                tied += 1

        if not beaten:
            wins += 1.0 / (tied + 1)

    return wins / simulations


def _count_street_aggressions(hand):
    """Count Bet / Raise / MinRaise / AllIn actions on the current street."""
    count = 0
    for entry in reversed(hand.history):
        if not isinstance(entry, (list, tuple)) or not entry:
            continue
        if entry[0] == "New Street:":
            break
        if len(entry) >= 3 and entry[2] in ("Bet", "Raise", "MinRaise", "AllIn"):
            count += 1
    return count


class PokerBot(object):
    def __init__(self, style=None, simulations=160, delay=(1.2, 4.5)):
        if style is None:
            style = random.choice(list(STYLES.keys()))
        elif style not in STYLES:
            raise ValueError(f"Unknown bot style: {style!r}")
        self.style = style
        self.simulations = simulations
        # None disables delays (used in tests); tuple (min_s, max_s) scales human pacing
        self.delay = delay
        cfg = STYLES[style]
        self.tightness = cfg["tightness"]
        self.aggression = cfg["aggression"]
        self.bluff_freq = cfg["bluff_freq"]
        self.call_looseness = cfg["call_looseness"]

    def _position_bonus(self, player):
        pos = (player.position or "").strip()
        if "Dealer" in pos:
            return 0.06
        if "CutOff" in pos:
            return 0.04
        if "HiJack" in pos:
            return 0.02
        if "UTG" in pos and "+" not in pos:
            return -0.03
        return 0.0

    def _size_bet(self, target_add, min_add, stack, unit=10):
        """Clamp a desired additional bet to legal [min_add, stack], rounded to chip unit."""
        step = max(5, unit)
        rounded = int(round(target_add / float(step)) * step)
        return max(min_add, min(rounded, stack))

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

        # Quick snap-folds preflop with nothing invested
        if chosen_action == "Fold" and hand.street == 2 and player.curbet == 0:
            base = random.triangular(lo * 0.65, lo * 1.45, lo * 0.95)
        # Routine checks or small calls
        elif chosen_action == "Check" or (chosen_action == "Call" and call_ratio < 0.08):
            base = random.triangular(lo * 0.9, (lo + hi) * 0.55, lo * 1.25)
        # Big / tough spots: facing large bets, raising, all-ins, or river decisions
        elif (
            chosen_action == "AllIn"
            or call_ratio >= 0.25
            or aggressions >= 2
            or (hand.street == 5 and to_call > 0)
        ):
            base = random.triangular(lo * 1.6, hi * 1.35, hi * 0.95)
            # Occasional deeper "tank" on genuinely tough decisions
            if random.random() < 0.15:
                base += random.uniform(1.0, 2.2)
        # Standard opens, c-bets, calls, or raises
        else:
            base = random.triangular(lo * 1.05, hi * 0.95, (lo + hi) * 0.48)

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
        aggressions = _count_street_aggressions(hand)

        num_opponents = sum(
            1 for p in hand.players if p is not player and p.curbet != "Fold"
        )

        # --- PRE-FLOP LOGIC ---
        if hand.street == 2:
            raw_strength = _chen_score(player.cards) + self._position_bonus(player)
            eff = raw_strength - self.tightness + random.uniform(-0.035, 0.035)
            return self._decide_preflop(
                hand,
                player,
                options,
                eff,
                to_call,
                pot,
                pot_odds,
                bb,
                chip_unit,
                stack,
                call_stack_ratio,
                aggressions,
                num_opponents,
            )

        # --- POST-FLOP LOGIC ---
        raw_equity = _monte_carlo_equity(
            player.cards, hand.comcards, num_opponents, self.simulations
        )
        # Discount raw equity against random hands when opponent shows heavy aggression
        range_discount = 0.0
        if to_call > 0:
            pot_ratio = to_call / max(pot, bb)
            range_discount = min(0.22, 0.06 * aggressions + 0.08 * min(pot_ratio, 1.5))

        eff = raw_equity - range_discount - self.tightness + random.uniform(-0.03, 0.03)
        return self._decide_postflop(
            hand,
            player,
            options,
            raw_equity,
            eff,
            to_call,
            pot,
            pot_odds,
            bb,
            chip_unit,
            stack,
            call_stack_ratio,
            aggressions,
            num_opponents,
        )

    def _decide_preflop(
        self,
        hand,
        player,
        options,
        eff,
        to_call,
        pot,
        pot_odds,
        bb,
        chip_unit,
        stack,
        call_stack_ratio,
        aggressions,
        num_opponents,
    ):
        # Case A: Checked to BB (no raise preflop)
        if to_call == 0:
            if eff >= 0.62 - (self.aggression * 0.08) and "Raise" in options:
                min_add = max(1, player.GetMinRaise(hand) - player.curbet)
                desired = int(bb * random.uniform(2.5, 3.5))
                size = self._size_bet(desired, min_add, stack, chip_unit)
                if size < stack:
                    return "Raise", size
            if "Check" in options:
                return "Check", None
            return options[0], None

        # Case B: Unopened pot (only blinds posted -> aggressions == 0)
        if aggressions == 0:
            open_threshold = 0.48 - (self.aggression * 0.08)
            limp_threshold = 0.36 - (self.call_looseness * 0.5)

            if eff >= open_threshold and "Raise" in options:
                min_add = max(1, player.GetMinRaise(hand) - player.curbet)
                # Standard 2.2x - 3.0x BB open raise (slightly larger with limpers)
                limpers = max(0, (pot - (hand.small_blind + bb)) // max(1, bb))
                target_total = int(bb * (random.uniform(2.2, 3.0) + 0.5 * limpers))
                desired_add = max(min_add, target_total - player.curbet)
                size = self._size_bet(desired_add, min_add, stack, chip_unit)
                if size < stack:
                    return "Raise", size
                if eff >= 0.72 and "AllIn" in options:
                    return "AllIn", None

            # Occasional limp with speculative hands when cheap
            if eff >= limp_threshold and call_stack_ratio <= 0.05 and "Call" in options:
                return "Call", None

            return "Fold", None

        # Case C: Facing an open raise (aggressions == 1)
        if aggressions == 1:
            three_bet_threshold = 0.74 - (self.aggression * 0.08)
            is_light_3bet = (
                num_opponents <= 2
                and eff >= 0.48
                and random.random() < (self.bluff_freq * 0.45)
            )
            if (eff >= three_bet_threshold or is_light_3bet) and "Raise" in options:
                min_add = max(1, player.GetMinRaise(hand) - player.curbet)
                highest = max(
                    (p.curbet for p in hand.players if isinstance(p.curbet, int)),
                    default=bb,
                )
                # Realistic ~2.6x - 3.2x 3-bet sizing, capped so we don't punt stacks lightly
                target_total = int(highest * random.uniform(2.6, 3.2))
                desired_add = max(min_add, target_total - player.curbet)
                size = self._size_bet(desired_add, min_add, stack, chip_unit)
                if size < stack * 0.65:
                    return "Raise", size
                if eff >= 0.80 and "AllIn" in options:
                    return "AllIn", None

            # Calling an open raise: tighter as the raise consumes more of our stack
            call_needed = max(0.46, pot_odds + 0.14 + call_stack_ratio * 0.35)
            if eff + self.call_looseness >= call_needed:
                if "Call" in options:
                    return "Call", None
                if "AllIn" in options and eff >= 0.74:
                    return "AllIn", None

            return "Fold", None

        # Case D: Facing a 3-bet / 4-bet+ (aggressions >= 2) — very disciplined!
        if eff >= 0.85 and aggressions < 4:
            if "Raise" in options:
                min_add = max(1, player.GetMinRaise(hand) - player.curbet)
                highest = max(
                    (p.curbet for p in hand.players if isinstance(p.curbet, int)),
                    default=bb,
                )
                desired_add = max(min_add, int(highest * 2.2) - player.curbet)
                size = self._size_bet(desired_add, min_add, stack, chip_unit)
                if size < stack * 0.8:
                    return "Raise", size
            if "AllIn" in options and eff >= 0.86:
                return "AllIn", None

        call_needed = max(0.62, pot_odds + 0.22 + call_stack_ratio * 0.28)
        if eff + (self.call_looseness * 0.5) >= call_needed:
            if "Call" in options:
                return "Call", None
            if "AllIn" in options and eff >= 0.78:
                return "AllIn", None

        return "Fold", None

    def _decide_postflop(
        self,
        hand,
        player,
        options,
        raw_equity,
        eff,
        to_call,
        pot,
        pot_odds,
        bb,
        chip_unit,
        stack,
        call_stack_ratio,
        aggressions,
        num_opponents,
    ):
        # --- Facing a postflop bet ---
        if to_call > 0:
            # Raise only with genuinely strong hands (and stop escalating after 2 raises unless nuts)
            raise_threshold = 0.74 - (self.aggression * 0.08) + (0.08 * aggressions)
            can_semi_bluff = (
                aggressions == 1
                and num_opponents == 1
                and hand.street < 5
                and 0.32 <= raw_equity <= 0.48
                and call_stack_ratio < 0.15
                and random.random() < (self.bluff_freq * 0.4)
            )

            if (
                (eff >= raise_threshold or can_semi_bluff)
                and (aggressions < 2 or raw_equity >= 0.88)
                and "Raise" in options
            ):
                min_add = max(1, player.GetMinRaise(hand) - player.curbet)
                highest = max(
                    (p.curbet for p in hand.players if isinstance(p.curbet, int)),
                    default=bb,
                )
                target_total = int(highest * random.uniform(2.2, 2.7))
                desired_add = max(min_add, target_total - player.curbet)
                size = self._size_bet(desired_add, min_add, stack, chip_unit)
                # Avoid shoving unless we have a monster or are already pot-committed
                if size < stack * 0.7 or raw_equity >= 0.84:
                    if size >= stack and "AllIn" in options:
                        return "AllIn", None
                    return "Raise", size

            # Stack-commitment guard: require strong hands to call off big chunks of stack
            commitment_penalty = 0.0
            if call_stack_ratio >= 0.50:
                commitment_penalty = 0.24
            elif call_stack_ratio >= 0.25:
                commitment_penalty = 0.14
            elif call_stack_ratio >= 0.12:
                commitment_penalty = 0.06

            call_threshold = max(pot_odds + 0.04, pot_odds + commitment_penalty)
            if eff + self.call_looseness >= call_threshold:
                if "Call" in options:
                    return "Call", None
                if "AllIn" in options and raw_equity >= 0.68:
                    return "AllIn", None

            return "Fold", None

        # --- Checked to us postflop ---
        # Value bet strong hands, pot-control medium hands, occasional small c-bet/bluff
        value_threshold = 0.62 - (self.aggression * 0.10)
        is_bluff = (
            num_opponents <= 2
            and random.random() < (self.bluff_freq * (1.0 if num_opponents == 1 else 0.5))
        )

        if (eff >= value_threshold or is_bluff) and "Bet" in options:
            min_add = bb
            if raw_equity >= 0.78:
                # Strong value bet: 50% - 70% pot
                frac = random.uniform(0.50, 0.70)
            elif is_bluff and eff < value_threshold:
                # Disciplined small/medium bluff: 33% - 48% pot
                frac = random.uniform(0.33, 0.48)
            else:
                # Standard thin value / c-bet: 35% - 55% pot
                frac = random.uniform(0.35, 0.55)

            desired = max(min_add, int(pot * frac))
            # Never accidentally over-bet more than 60% of stack without a monster
            if raw_equity < 0.80:
                desired = min(desired, max(min_add, int(stack * 0.45)))

            size = self._size_bet(desired, min_add, stack, chip_unit)
            if size >= stack:
                if raw_equity >= 0.78 and "AllIn" in options:
                    return "AllIn", None
                if "Check" in options:
                    return "Check", None
            return "Bet", size

        if "Check" in options:
            return "Check", None
        return options[0], None
