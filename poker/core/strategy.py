"""
GTO-grounded Texas Hold'em strategy, range-weighted Monte Carlo equity,
board texture & draw/blocker analysis, and live opponent statistics tracking.
"""

import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from poker.core.cards import Deck, HandRank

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

# Positional preflop rank buckets (0 = earliest/tightest, 5 = Button/widest)
POSITION_BUCKETS = {
    "UTG": 0,
    "UTG+1": 1,
    "UTG+2": 1,
    "UTG+3": 2,
    "HiJack": 2,
    "CutOff": 3,
    "Dealer": 4,
    "Small Blind": 3,
    "Big Blind": 4,
}

# Solved GTO-inspired 169-hand preflop tiers (lower tier = stronger / earlier position)
# Tier 1: Premium (3-bet/4-bet value from any position) ~4%
TIER_1 = {"AA", "KK", "QQ", "JJ", "AKs", "AKo"}

# Tier 2: Strong value / standard 3-bet & UTG opens ~9%
TIER_2 = {"TT", "99", "AQs", "AQo", "AJs", "KQs", "ATs", "KJs"}

# Tier 3: Solid UTG/MP opens & strong flats ~16%
TIER_3 = {
    "88", "77", "AJo", "ATo", "KQo", "KTs", "QJs", "QTs", "JTs",
    "A9s", "A5s", "A4s",
}

# Tier 4: HJ/CO opens, IP flats, & light 3-bet bluffs ~26%
TIER_4 = {
    "66", "55", "A8s", "A7s", "A6s", "A3s", "A2s",
    "KJo", "K9s", "QJo", "Q9s", "J9s", "T9s", "98s", "87s", "76s",
}

# Tier 5: BTN/SB opens & BB defense ~40%
TIER_5 = {
    "44", "33", "22", "A9o", "A8o", "KTo", "K8s", "K7s", "K6s", "K5s",
    "QTo", "Q8s", "JTo", "J8s", "T8s", "97s", "86s", "75s", "65s", "54s",
}

# Tier 6: Wide BTN steals & cheap BB defense ~54%
TIER_6 = {
    "A7o", "A6o", "A5o", "A4o", "K9o", "K4s", "K3s", "K2s",
    "Q9o", "Q7s", "Q6s", "J9o", "J7s", "T9o", "T7s", "98o", "96s",
    "85s", "64s", "53s", "43s",
}

# Polarized 3-bet / 4-bet bluff candidates (good blockers + playability)
POLAR_3BET_BLUFFS = {"A5s", "A4s", "A3s", "A2s", "KTs", "K9s", "QTs", "J9s", "T9s", "87s", "76s"}
POLAR_4BET_BLUFFS = {"A5s", "A4s", "AQo", "KQs"}


def canonical_hand(cards) -> str:
    """Convert two Card objects into canonical notation like 'AKs', 'QJo', or 'TT'."""
    c1, c2 = cards[0], cards[1]
    r1, r2 = RANK_ORDER[c1.rank], RANK_ORDER[c2.rank]
    if r2 > r1:
        c1, c2 = c2, c1
    if c1.rank == c2.rank:
        return f"{c1.rank}{c2.rank}"
    suited = "s" if c1.suit == c2.suit else "o"
    return f"{c1.rank}{c2.rank}{suited}"


def preflop_tier(cards) -> int:
    """Return 1 (strongest) to 7 (trash) based on GTO 169-hand ranges."""
    code = canonical_hand(cards)
    if code in TIER_1:
        return 1
    if code in TIER_2:
        return 2
    if code in TIER_3:
        return 3
    if code in TIER_4:
        return 4
    if code in TIER_5:
        return 5
    if code in TIER_6:
        return 6
    return 7


def preflop_percentile(cards) -> float:
    """Smooth [0.05, 0.99] preflop strength score aligned with GTO tiers."""
    code = canonical_hand(cards)
    tier = preflop_tier(cards)
    base_by_tier = {
        1: 0.93,
        2: 0.83,
        3: 0.72,
        4: 0.60,
        5: 0.48,
        6: 0.35,
        7: 0.16,
    }
    base = base_by_tier[tier]
    # Fine-grain within tier
    c1, c2 = cards[0], cards[1]
    hi = max(RANK_ORDER[c1.rank], RANK_ORDER[c2.rank])
    lo = min(RANK_ORDER[c1.rank], RANK_ORDER[c2.rank])
    if code == "AA":
        return 0.99
    if code == "KK":
        return 0.97
    if code == "QQ":
        return 0.95
    if code == "AKs":
        return 0.94
    bonus = ((hi + lo) / 28.0) * 0.06
    return max(0.05, min(0.99, base + bonus - 0.03))


def position_index(position_str: Optional[str]) -> int:
    """Map seat position label to 0 (UTG) .. 4 (BTN/BB)."""
    pos = (position_str or "").strip()
    if pos in POSITION_BUCKETS:
        return POSITION_BUCKETS[pos]
    for key, idx in POSITION_BUCKETS.items():
        if key in pos:
            return idx
    return 2


def is_in_position(hand, player) -> bool:
    """Return True if `player` acts last postflop among remaining non-folded players."""
    active = [p for p in hand.players if p.curbet != "Fold"]
    if len(active) <= 1:
        return True
    if getattr(hand, "street", 3) == 2:
        if getattr(hand, "start_players_n", len(hand.players)) == 2:
            return bool(getattr(player, "isdealer", False))
        ordered = sorted(active, key=lambda p: getattr(p, "flop_index", 0))
    else:
        ordered = active
    try:
        idx = ordered.index(player)
    except ValueError:
        return False
    return idx >= len(ordered) - 1


def analyze_board_and_hand(hole_cards, board_cards) -> dict:
    """
    Analyze board texture, made-hand category, draws, and key blockers.
    Returns a dictionary used by postflop decision logic.
    """
    board_ranks = sorted((RANK_ORDER[c.rank] for c in board_cards), reverse=True)
    board_suits = [c.suit for c in board_cards]
    suit_counts: Dict[str, int] = {}
    for s in board_suits:
        suit_counts[s] = suit_counts.get(s, 0) + 1
    max_board_suit_count = max(suit_counts.values(), default=0)
    dominant_suit = (
        max(suit_counts, key=lambda s: suit_counts[s]) if suit_counts else None
    )

    rank_counts: Dict[int, int] = {}
    for r in board_ranks:
        rank_counts[r] = rank_counts.get(r, 0) + 1
    max_board_rank_count = max(rank_counts.values(), default=0)

    is_monotone = len(board_cards) >= 3 and max_board_suit_count == len(board_cards)
    is_paired = max_board_rank_count >= 2
    flush_possible = max_board_suit_count >= 3
    four_flush_board = max_board_suit_count >= 4

    # Straight connectedness on board
    unique_board_ranks = sorted(set(board_ranks))
    if 14 in unique_board_ranks:
        unique_board_ranks_ace_low = [1] + unique_board_ranks
    else:
        unique_board_ranks_ace_low = unique_board_ranks
    max_window_cards = 0
    for i in range(len(unique_board_ranks_ace_low)):
        lo = unique_board_ranks_ace_low[i]
        cnt = sum(1 for r in unique_board_ranks_ace_low if lo <= r <= lo + 4)
        if cnt > max_window_cards:
            max_window_cards = cnt
    has_adjacent_connected = any(
        unique_board_ranks[i + 1] - unique_board_ranks[i] <= 2
        for i in range(len(unique_board_ranks) - 1)
    )
    straight_possible = max_window_cards >= 3
    is_wet = (
        (max_board_suit_count >= 2 and (max_window_cards >= 3 or has_adjacent_connected))
        or flush_possible
        or max_window_cards >= 4
    )
    is_dry = not is_wet and not is_paired and max_board_suit_count <= 2

    # Evaluate our current made hand
    all_cards = list(hole_cards) + list(board_cards)
    eval_res = HandRank(all_cards)
    rank_tier = int(eval_res["strength"])  # 0=HighCard, 1=Pair, 2=TwoPair, 3=Set, 4=Straight, 5=Flush, 6+=FH+

    hole_ranks = sorted((RANK_ORDER[c.rank] for c in hole_cards), reverse=True)
    board_high = board_ranks[0] if board_ranks else 0
    board_second = board_ranks[1] if len(board_ranks) > 1 else 0
    is_pocket_pair = hole_ranks[0] == hole_ranks[1]

    if rank_tier >= 6:
        made_category = "monster"
    elif rank_tier == 5:
        made_category = "flush"
    elif rank_tier == 4:
        made_category = "straight"
    elif rank_tier == 3:
        made_category = "trips_or_set"
    elif rank_tier == 2:
        # Distinguish real two-pair using our hole cards vs board-paired one-pair
        made_category = "two_pair" if not is_paired else "top_pair_good"
    elif rank_tier == 1:
        if is_pocket_pair and hole_ranks[0] > board_high:
            made_category = "overpair"
        elif board_high in hole_ranks:
            kicker = hole_ranks[1] if hole_ranks[0] == board_high else hole_ranks[0]
            made_category = "top_pair_good" if kicker >= 10 else "top_pair_weak"
        elif (is_pocket_pair and hole_ranks[0] > board_second) or (board_second in hole_ranks):
            made_category = "middle_pair"
        else:
            made_category = "weak_pair"
    else:
        made_category = "air"

    # Draw detection (only meaningful before the river)
    has_flush_draw = False
    has_nut_flush_draw = False
    has_oesd = False
    has_gutshot = False
    if len(board_cards) in (3, 4):
        all_suit_counts: Dict[str, int] = {}
        for c in all_cards:
            all_suit_counts[c.suit] = all_suit_counts.get(c.suit, 0) + 1
        for s, cnt in all_suit_counts.items():
            if cnt == 4 and any(c.suit == s for c in hole_cards):
                has_flush_draw = True
                if any(c.suit == s and c.rank == "A" for c in hole_cards):
                    has_nut_flush_draw = True

        # Straight draws: check how many distinct ranks complete a 5-card straight
        if rank_tier < 4:
            present = {RANK_ORDER[c.rank] for c in all_cards}
            if 14 in present:
                present.add(1)
            outs = 0
            for candidate in range(2, 15):
                if candidate in present:
                    continue
                test_set = present | {candidate}
                if candidate == 14:
                    test_set.add(1)
                # Check if any 5-consecutive run exists using at least one hole rank
                for start in range(1, 11):
                    if all((start + k) in test_set for k in range(5)):
                        outs += 1
                        break
            if outs >= 2:
                has_oesd = True
            elif outs == 1:
                has_gutshot = True

    is_combo_draw = has_flush_draw and (has_oesd or has_gutshot)
    has_strong_draw = has_nut_flush_draw or is_combo_draw or has_flush_draw or has_oesd

    # River / turn nut-flush blocker (holding Ace or King of a 3+ flush suit on board)
    has_flush_blocker = False
    if flush_possible and dominant_suit is not None and rank_tier < 5:
        has_flush_blocker = any(
            c.suit == dominant_suit and c.rank in ("A", "K") for c in hole_cards
        )

    overcards = sum(1 for r in hole_ranks if r > board_high)

    return {
        "board_high": board_high,
        "is_monotone": is_monotone,
        "is_paired": is_paired,
        "flush_possible": flush_possible,
        "four_flush_board": four_flush_board,
        "straight_possible": straight_possible,
        "is_wet": is_wet,
        "is_dry": is_dry,
        "rank_tier": rank_tier,
        "made_category": made_category,
        "has_flush_draw": has_flush_draw,
        "has_nut_flush_draw": has_nut_flush_draw,
        "has_oesd": has_oesd,
        "has_gutshot": has_gutshot,
        "is_combo_draw": is_combo_draw,
        "has_strong_draw": has_strong_draw,
        "has_flush_blocker": has_flush_blocker,
        "overcards": overcards,
    }


def range_monte_carlo_equity(
    hole_cards,
    board_cards,
    opp_range_floors: List[float],
    simulations: int = 120,
) -> float:
    """
    Estimate win/tie equity via Monte Carlo runouts where each active opponent's
    hole cards are sampled from a realistic preflop/action-conditioned range
    (hands with `preflop_percentile >= floor`), rather than completely random hands.
    """
    num_opponents = len(opp_range_floors)
    if num_opponents <= 0:
        return 1.0

    known = {(c.rank, c.suit) for c in hole_cards} | {
        (c.rank, c.suit) for c in board_cards
    }
    remaining = [c for c in Deck().contents if (c.rank, c.suit) not in known]
    cards_needed_board = max(0, 5 - len(board_cards))
    if cards_needed_board + 2 * num_opponents > len(remaining):
        return 0.5

    wins = 0.0
    n_rem = len(remaining)
    for _ in range(simulations):
        # Sample board runout first
        used_idx = set()
        sim_board = list(board_cards)
        while len(sim_board) < 5:
            idx = random.randrange(n_rem)
            if idx not in used_idx:
                used_idx.add(idx)
                sim_board.append(remaining[idx])

        my_strength = HandRank(list(hole_cards) + sim_board)["strength"]

        tied = 0
        beaten = False
        for floor in opp_range_floors:
            # Rejection-sample an opponent hand matching their estimated range floor
            chosen = None
            best_fallback = None
            best_score = -1.0
            for _attempt in range(8):
                i1 = random.randrange(n_rem)
                if i1 in used_idx:
                    continue
                i2 = random.randrange(n_rem)
                if i2 == i1 or i2 in used_idx:
                    continue
                cand = (remaining[i1], remaining[i2])
                if floor <= 0.20:
                    chosen = (i1, i2, cand)
                    break
                sc = preflop_percentile(cand)
                if sc >= floor:
                    chosen = (i1, i2, cand)
                    break
                if sc > best_score:
                    best_score = sc
                    best_fallback = (i1, i2, cand)

            pick = chosen or best_fallback
            if pick is None:
                continue
            i1, i2, opp_hole = pick
            used_idx.add(i1)
            used_idx.add(i2)

            opp_strength = HandRank([opp_hole[0], opp_hole[1]] + sim_board)["strength"]
            if opp_strength > my_strength:
                beaten = True
                break
            if opp_strength == my_strength:
                tied += 1

        if not beaten:
            wins += 1.0 / (tied + 1)

    return wins / simulations


@dataclass
class PlayerProfileStats:
    hands: int = 0
    vpip_hands: int = 0
    pfr_hands: int = 0
    three_bet_hands: int = 0
    postflop_bets_raises: int = 0
    postflop_calls: int = 0
    faced_bet_postflop: int = 0
    folded_to_bet_postflop: int = 0

    @property
    def vpip(self) -> float:
        return self.vpip_hands / self.hands if self.hands >= 6 else 0.26

    @property
    def pfr(self) -> float:
        return self.pfr_hands / self.hands if self.hands >= 6 else 0.19

    @property
    def fold_to_bet(self) -> float:
        return (
            self.folded_to_bet_postflop / self.faced_bet_postflop
            if self.faced_bet_postflop >= 5
            else 0.45
        )

    @property
    def aggression_factor(self) -> float:
        total = self.postflop_bets_raises + self.postflop_calls
        if total < 5:
            return 1.6
        return self.postflop_bets_raises / max(1, self.postflop_calls)


class OpponentStatsTracker:
    """
    Tracks live per-table player tendencies (VPIP, PFR, 3-Bet, Fold-to-Bet,
    Aggression Factor) so bots adapt exploitatively to human and bot opponents.
    """

    def __init__(self):
        self.stats: Dict[str, PlayerProfileStats] = {}
        self._hand_seen: Dict[str, set] = {}
        self._current_hand_id: Optional[str] = None
        self._preflop_raises: int = 0

    def _get(self, name: str) -> PlayerProfileStats:
        if name not in self.stats:
            self.stats[name] = PlayerProfileStats()
        return self.stats[name]

    def on_hand_started(self, hand_id: str, player_names: List[str]):
        self._current_hand_id = hand_id
        self._preflop_raises = 0
        self._hand_seen = {
            "vpip": set(),
            "pfr": set(),
            "three_bet": set(),
        }
        for name in player_names:
            self._get(name).hands += 1

    def on_player_acted(self, hand_id: str, street: str, player_name: str, action: str, faced_bet: bool):
        if hand_id != self._current_hand_id:
            return
        st = self._get(player_name)
        is_preflop = street == "PreFlop"

        if is_preflop:
            if action in ("Call", "Bet", "Raise", "MinRaise", "AllIn"):
                if player_name not in self._hand_seen["vpip"]:
                    self._hand_seen["vpip"].add(player_name)
                    st.vpip_hands += 1
            if action in ("Bet", "Raise", "MinRaise", "AllIn"):
                self._preflop_raises += 1
                if player_name not in self._hand_seen["pfr"]:
                    self._hand_seen["pfr"].add(player_name)
                    st.pfr_hands += 1
                if self._preflop_raises >= 2 and player_name not in self._hand_seen["three_bet"]:
                    self._hand_seen["three_bet"].add(player_name)
                    st.three_bet_hands += 1
        else:
            if faced_bet:
                st.faced_bet_postflop += 1
                if action == "Fold":
                    st.folded_to_bet_postflop += 1
            if action in ("Bet", "Raise", "MinRaise", "AllIn"):
                st.postflop_bets_raises += 1
            elif action == "Call":
                st.postflop_calls += 1

    def get_player_stats(self, name: str) -> PlayerProfileStats:
        return self._get(name)
