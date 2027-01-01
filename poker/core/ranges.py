"""
1,326-Combo Bayesian Range Tracker & Fast `phevaluator` Equity Engine.

Maintains a live probability distribution over canonical hands (and exact
2-card combos) for every active player at the table, updating weights from
observed preflop & postflop actions.

Exports:
- `format_solver_range()` : weighted range string for Rust `postflop-solver`
  (guarantees hero's exact combo is present with non-zero weight!)
- `fast_range_equity()`   : ultra-fast `phevaluator` Monte Carlo equity vs
  1..N opponents' exact narrowed ranges (used for multiway pots & fallback).
"""

import random
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from phevaluator import evaluate_cards

from poker.core.preflop_gto import ALL_169, normalize_position, range_dict_for_action

SUIT_UNICODE_TO_ASCII = {"♠": "s", "♥": "h", "♦": "d", "♣": "c"}
ASCII_SUITS = ("s", "h", "d", "c")
RANKS_DESC = "AKQJT98765432"


def card_to_ascii(card) -> str:
    """Convert a poker.core.cards.Card (or string like 'A♠'/'As') to 'As'."""
    if isinstance(card, str):
        if len(card) == 2 and card[1] in SUIT_UNICODE_TO_ASCII:
            return card[0] + SUIT_UNICODE_TO_ASCII[card[1]]
        return card
    return f"{card.rank}{SUIT_UNICODE_TO_ASCII.get(card.suit, card.suit)}"


def hand_to_canonical_ascii(c1_str: str, c2_str: str) -> str:
    """Convert two ASCII cards ('As', 'Kd') to canonical 169 notation ('AKo')."""
    r1, s1 = c1_str[0], c1_str[1]
    r2, s2 = c2_str[0], c2_str[1]
    i1, i2 = RANKS_DESC.index(r1), RANKS_DESC.index(r2)
    if i1 == i2:
        return r1 + r2
    if i1 > i2:
        r1, r2 = r2, r1
    return f"{r1}{r2}{'s' if s1 == s2 else 'o'}"


def expand_canonical_to_combos(canonical: str, dead: set) -> List[Tuple[str, str]]:
    """Expand a canonical hand ('AKs', 'TT', 'QJo') into live 2-card ASCII combos."""
    combos: List[Tuple[str, str]] = []
    if len(canonical) == 2:
        r = canonical[0]
        for i in range(4):
            c1 = r + ASCII_SUITS[i]
            if c1 in dead:
                continue
            for j in range(i + 1, 4):
                c2 = r + ASCII_SUITS[j]
                if c2 not in dead:
                    combos.append((c1, c2))
    elif canonical[2] == "s":
        r1, r2 = canonical[0], canonical[1]
        for s in ASCII_SUITS:
            c1, c2 = r1 + s, r2 + s
            if c1 not in dead and c2 not in dead:
                combos.append((c1, c2))
    else:
        r1, r2 = canonical[0], canonical[1]
        for s1 in ASCII_SUITS:
            c1 = r1 + s1
            if c1 in dead:
                continue
            for s2 in ASCII_SUITS:
                if s1 == s2:
                    continue
                c2 = r2 + s2
                if c2 not in dead:
                    combos.append((c1, c2))
    return combos


def infer_player_range(
    player_name: str,
    position: str,
    hand_history_actions: Sequence[dict],
    opp_vpip: Optional[float] = None,
    opp_pfr: Optional[float] = None,
    ensure_canonical: Optional[str] = None,
) -> Dict[str, float]:
    """
    Reconstruct a player's current 169-hand weighted range from the hand's
    preflop action sequence + live VPIP/PFR stats (if available).
    """
    preflop_acts = [a for a in hand_history_actions if a.get("street") == "PreFlop"]
    opener_pos = "CO"
    raise_count = 0
    player_action_kind = "bb_check"

    for a in preflop_acts:
        act = a.get("action", "")
        pname = a.get("player", "")
        ppos = a.get("position", "")
        is_raise = act in ("Raise", "Bet", "AllIn", "MinRaise")
        if is_raise:
            raise_count += 1
            if raise_count == 1:
                opener_pos = ppos or opener_pos

        if pname == player_name:
            if is_raise:
                if raise_count == 1:
                    player_action_kind = "open"
                elif raise_count == 2:
                    player_action_kind = "3bet"
                else:
                    player_action_kind = "4bet"
            elif act == "Call":
                if raise_count == 0:
                    player_action_kind = "bb_check"
                elif raise_count == 1:
                    player_action_kind = "call_open"
                else:
                    player_action_kind = "call_3bet"
            elif act == "Check":
                player_action_kind = "bb_check"

    base = range_dict_for_action(
        player_action_kind,
        position=position,
        opener_pos=opener_pos,
        in_position=normalize_position(position) in ("BTN", "CO"),
    )

    # Blend gently with opponent VPIP/PFR if we have enough samples
    if opp_vpip is not None:
        if opp_vpip > 0.36:
            # Loose player: add partial weight to extra suited/broadway hands
            for h in ALL_169:
                if h not in base and (h.endswith("s") or h[0] in "AKQ"):
                    base[h] = 0.25
        elif opp_vpip < 0.16 and player_action_kind in ("open", "call_open"):
            # Nit: trim marginal hands
            for h in list(base.keys()):
                if base[h] < 0.7:
                    base[h] *= 0.4

    # Always guarantee hero's actual hand is in their own solver range
    if ensure_canonical:
        base[ensure_canonical] = max(base.get(ensure_canonical, 0.0), 1.0)

    return base


def format_solver_range(
    range_dict: Dict[str, float],
    ensure_canonical: Optional[str] = None,
    min_weight: float = 0.05,
) -> str:
    """
    Convert `{canonical_hand: weight}` into a valid `postflop-solver` range string,
    e.g. `"AA,KK,AKs:0.85,..."`.
    """
    parts: List[str] = []
    seen = set()
    for h, w in range_dict.items():
        if w < min_weight:
            continue
        seen.add(h)
        if w >= 0.995:
            parts.append(h)
        else:
            parts.append(f"{h}:{w:.2f}")
    if ensure_canonical and ensure_canonical not in seen:
        parts.append(ensure_canonical)
    if not parts:
        return "22+,A2s+,K9s+,QTs+,JTs,ATo+,KQo"
    return ",".join(parts)


# Precomputed 52-card ASCII deck
FULL_ASCII_DECK: Tuple[str, ...] = tuple(
    r + s for r in RANKS_DESC for s in ASCII_SUITS
)


def fast_range_equity(
    hero_cards,
    board_cards,
    opp_ranges: Sequence[Dict[str, float]],
    iterations: int = 450,
) -> float:
    """
    Ultra-fast `phevaluator` Monte Carlo equity for hero against 1..N opponents,
    each sampled from their weighted 169-hand range with full card-removal.
    Lower `evaluate_cards()` score = stronger hand in `phevaluator`.
    """
    hero_ascii = [card_to_ascii(c) for c in hero_cards]
    board_ascii = [card_to_ascii(c) for c in board_cards]
    dead_base = set(hero_ascii) | set(board_ascii)
    cards_needed = 5 - len(board_ascii)
    num_opps = max(1, len(opp_ranges))

    # Pre-expand each opponent's live weighted combo list once
    opp_pools: List[Tuple[List[Tuple[str, str]], List[float]]] = []
    for rdict in opp_ranges:
        combos: List[Tuple[str, str]] = []
        weights: List[float] = []
        for h, w in rdict.items():
            if w <= 0.0:
                continue
            for combo in expand_canonical_to_combos(h, dead_base):
                combos.append(combo)
                weights.append(w)
        if not combos:
            # Fallback to any live cards
            rem = [c for c in FULL_ASCII_DECK if c not in dead_base]
            for i in range(0, min(len(rem) - 1, 80), 2):
                combos.append((rem[i], rem[i + 1]))
                weights.append(1.0)
        opp_pools.append((combos, weights))

    remaining_deck = [c for c in FULL_ASCII_DECK if c not in dead_base]
    wins = 0.0
    valid = 0

    for _ in range(iterations):
        used = set()
        opp_hands: List[Tuple[str, str]] = []
        ok = True
        for combos, weights in opp_pools:
            picked = None
            for _attempt in range(8):
                c = random.choices(combos, weights=weights, k=1)[0]
                if c[0] not in used and c[1] not in used:
                    picked = c
                    break
            if picked is None:
                ok = False
                break
            used.add(picked[0])
            used.add(picked[1])
            opp_hands.append(picked)
        if not ok:
            continue

        if cards_needed > 0:
            avail = [c for c in remaining_deck if c not in used]
            if len(avail) < cards_needed:
                continue
            runout = board_ascii + random.sample(avail, cards_needed)
        else:
            runout = board_ascii

        hero_score = evaluate_cards(hero_ascii[0], hero_ascii[1], *runout)
        best_opp = 999999
        num_tied_best = 0
        for oc1, oc2 in opp_hands:
            s = evaluate_cards(oc1, oc2, *runout)
            if s < best_opp:
                best_opp = s
                num_tied_best = 1
            elif s == best_opp:
                num_tied_best += 1

        # In phevaluator, LOWER score is STRONGER
        if hero_score < best_opp:
            wins += 1.0
        elif hero_score == best_opp:
            wins += 1.0 / (1.0 + num_tied_best)
        valid += 1

    return (wins / valid) if valid > 0 else 0.5
