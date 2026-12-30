import random
import time
from modules.hand_funcs import Deck, HandRank
from modules.helper_funcs import GetTotalPotsValue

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

# Personality knobs:
# - tightness:      threshold adjustment for playing/continuing (higher = tighter)
# - aggression:     tendency to bet/raise instead of check/call (higher = more aggressive)
# - bluff_freq:     probability of bluffing when checked to or facing a small bet
# - call_looseness: extra margin below raw pot odds a bot is willing to call
STYLES = {
    "TAG": {
        "tightness": 0.06,
        "aggression": 0.72,
        "bluff_freq": 0.14,
        "call_looseness": 0.03,
    },
    "LAG": {
        "tightness": -0.05,
        "aggression": 0.85,
        "bluff_freq": 0.28,
        "call_looseness": 0.08,
    },
    "NIT": {
        "tightness": 0.14,
        "aggression": 0.45,
        "bluff_freq": 0.04,
        "call_looseness": -0.02,
    },
    "CALLING_STATION": {
        "tightness": -0.08,
        "aggression": 0.25,
        "bluff_freq": 0.05,
        "call_looseness": 0.18,
    },
    "BALANCED": {
        "tightness": 0.02,
        "aggression": 0.60,
        "bluff_freq": 0.12,
        "call_looseness": 0.05,
    },
}


def _chen_score(cards):
    """Estimate pre-flop hand strength normalized roughly to [0.0, 1.0]."""
    c1, c2 = cards[0], cards[1]
    r1, r2 = RANK_ORDER[c1.rank], RANK_ORDER[c2.rank]
    # Keep the higher card first
    if r2 > r1:
        c1, c2 = c2, c1
        r1, r2 = r2, r1

    score = CHEN_VALUES[c1.rank]

    # Pocket pairs double their base score (minimum 5)
    if r1 == r2:
        score = max(5.0, score * 2.0)
    else:
        # Suited bonus
        if c1.suit == c2.suit:
            score += 2.0
        # Gap penalty between ranks
        gap = r1 - r2 - 1
        if gap == 1:
            score -= 1.0
        elif gap == 2:
            score -= 2.0
        elif gap == 3:
            score -= 4.0
        elif gap >= 4:
            score -= 5.0
        # Small bonus for connected low/mid cards (straight potential)
        if gap <= 1 and r1 < 12:
            score += 1.0

    # Map typical Chen range [-1, 20] into [0.05, 0.95]
    return max(0.05, min(0.95, (score + 1.0) / 21.0))


def _monte_carlo_equity(hole_cards, board_cards, num_opponents, simulations=150):
    """Estimate win/tie equity via random runouts against active opponents."""
    if num_opponents <= 0:
        return 1.0

    # Exclude known hole and board cards by rank/suit from a fresh deck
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


class PokerBot(object):
    def __init__(self, style=None, simulations=150, delay=(1, 15)):
        # Pick a random personality unless one is explicitly passed in
        if style is None:
            style = random.choice(list(STYLES.keys()))
        elif style not in STYLES:
            raise ValueError(f"Unknown bot style: {style!r}")
        self.style = style
        self.simulations = simulations
        # (min, max) seconds to pause before acting; pass None to disable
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
        return 0.0

    def _size_bet(self, target_add, min_add, stack):
        """Clamp a desired additional bet to the legal [min_add, stack] range, rounded to 10s."""
        rounded = int(round(target_add / 10.0) * 10)
        return max(min_add, min(rounded, stack))

    def decide(self, hand, player, options):
        """Return (action_name, betsize_or_False) where betsize is additional chips to put in."""
        if self.delay:
            pos = (player.position or "").strip()
            # Plain print avoids a circular import with player_funcs.py
            print(f"  {player.name} ({pos}) is thinking...", flush=True)
            time.sleep(random.uniform(*self.delay))

        highest_bet = max(
            (p.curbet for p in hand.players if isinstance(p.curbet, int)),
            default=0,
        )
        to_call = min(max(0, highest_bet - player.curbet), player.stack.value)
        pot = GetTotalPotsValue(hand.pots)
        pot_odds = (to_call / (pot + to_call)) if (pot + to_call) > 0 else 0.0

        num_opponents = sum(
            1 for p in hand.players if p is not player and p.curbet != "Fold"
        )

        # Evaluate raw strength: Chen formula pre-flop, Monte Carlo equity post-flop
        if hand.street == 2:
            equity = _chen_score(player.cards) + self._position_bonus(player)
        else:
            equity = _monte_carlo_equity(
                player.cards, hand.comcards, num_opponents, self.simulations
            )

        # Small random noise keeps bots from playing identically in repeat spots
        effective_equity = equity - self.tightness + random.uniform(-0.04, 0.04)
        bb = 2 * hand.small_blind

        # --- Case 1: Facing a bet ---
        if to_call > 0:
            raise_threshold = max(0.58, pot_odds + 0.25) - (self.aggression * 0.15)
            is_bluff = random.random() < (self.bluff_freq * 0.5)

            if effective_equity >= raise_threshold or is_bluff:
                if "Raise" in options:
                    min_add = max(1, player.GetMinRaise() - player.curbet)
                    # Size between min-raise and ~70% pot
                    desired = max(
                        min_add, int(to_call + pot * random.uniform(0.5, 0.75))
                    )
                    size = self._size_bet(desired, min_add, player.stack.value)
                    if size >= player.stack.value and "AllIn" in options:
                        return "AllIn", False
                    return "Raise", size
                if "AllIn" in options and effective_equity >= 0.65:
                    return "AllIn", False

            # Call if equity clears pot odds (adjusted by looseness)
            if effective_equity + self.call_looseness >= pot_odds:
                if "Call" in options:
                    return "Call", False
                if "AllIn" in options:
                    return "AllIn", False

            return "Fold", False

        # --- Case 2: Checked to us (or BB option pre-flop) ---
        bet_threshold = 0.52 - (self.aggression * 0.14)
        is_bluff = random.random() < self.bluff_freq

        if effective_equity >= bet_threshold or is_bluff:
            if "Bet" in options:
                min_add = bb
                desired = max(bb, int(pot * random.uniform(0.45, 0.75)))
                size = self._size_bet(desired, min_add, player.stack.value)
                if size >= player.stack.value and "AllIn" in options:
                    return "AllIn", False
                return "Bet", size
            if "Raise" in options:
                min_add = max(1, player.GetMinRaise() - player.curbet)
                desired = max(min_add, int(bb * random.uniform(2.5, 3.5)))
                size = self._size_bet(desired, min_add, player.stack.value)
                if size >= player.stack.value and "AllIn" in options:
                    return "AllIn", False
                return "Raise", size
            if "AllIn" in options and effective_equity >= 0.65:
                return "AllIn", False

        if "Check" in options:
            return "Check", False
        return options[0], False
