"""
Solved 6-Max 100bb GTO Preflop Charts & Range Generator.

Provides realistic mixed-frequency preflop strategies for:
- RFI (Raise First In) by position: UTG, HJ, CO, BTN, SB
- Facing RFI (3-bet / Call / Fold) by hero position & opener position
- Facing 3-bet (4-bet / Call / Fold)
- Facing 4-bet (5-bet Jam / Call / Fold)
- Short-stack Push/Fold (< 18 BB)

Also exports weighted canonical-hand dictionaries for Bayesian range tracking
and `postflop-solver` range string formatting.
"""

from typing import Dict, Iterable, List, Optional, Tuple

RANKS = "AKQJT98765432"
RANK_IDX = {r: i for i, r in enumerate(RANKS)}

# All 169 canonical hands in standard order
ALL_169: List[str] = []
for _i, _r1 in enumerate(RANKS):
    for _j, _r2 in enumerate(RANKS):
        if _i == _j:
            ALL_169.append(_r1 + _r2)
        elif _i < _j:
            ALL_169.append(_r1 + _r2 + "s")
        else:
            ALL_169.append(_r2 + _r1 + "o")


def parse_range_spec(spec: str) -> Dict[str, float]:
    """
    Parse compact poker range notation into {canonical_hand: weight (0..1)}.
    Supports:
      - Pairs: '77', '77+', 'TT-66'
      - Suited/offsuit: 'ATs+', 'KQo', 'A5s-A2s', 'QTs:0.5'
    """
    out: Dict[str, float] = {}
    if not spec:
        return out

    for raw_tok in spec.split(","):
        tok = raw_tok.strip()
        if not tok:
            continue
        weight = 1.0
        if ":" in tok:
            tok, w_str = tok.split(":", 1)
            tok = tok.strip()
            try:
                weight = max(0.0, min(1.0, float(w_str.strip())))
            except ValueError:
                weight = 1.0

        hands: List[str] = []
        if "-" in tok:
            lo_hi = tok.split("-", 1)
            a, b = lo_hi[0].strip(), lo_hi[1].strip()
            if len(a) == 2 and a[0] == a[1] and len(b) == 2 and b[0] == b[1]:
                i1, i2 = RANK_IDX[a[0]], RANK_IDX[b[0]]
                start, end = min(i1, i2), max(i1, i2)
                hands = [RANKS[k] * 2 for k in range(start, end + 1)]
            elif len(a) == 3 and len(b) == 3 and a[0] == b[0] and a[2] == b[2]:
                high = a[0]
                suf = a[2]
                i1, i2 = RANK_IDX[a[1]], RANK_IDX[b[1]]
                start, end = min(i1, i2), max(i1, i2)
                hands = [f"{high}{RANKS[k]}{suf}" for k in range(start, end + 1)]
        elif tok.endswith("+"):
            base = tok[:-1]
            if len(base) == 2 and base[0] == base[1]:
                idx = RANK_IDX[base[0]]
                hands = [RANKS[k] * 2 for k in range(0, idx + 1)]
            elif len(base) == 3:
                high, low, suf = base[0], base[1], base[2]
                hi_idx, lo_idx = RANK_IDX[high], RANK_IDX[low]
                hands = [f"{high}{RANKS[k]}{suf}" for k in range(hi_idx + 1, lo_idx + 1)]
        else:
            hands = [tok]

        for h in hands:
            if h in out:
                out[h] = max(out[h], weight)
            else:
                out[h] = weight
    return out


def normalize_position(pos: str, num_players: Optional[int] = None, seat_index: Optional[int] = None) -> str:
    """
    Map any 2-to-9-max seat position to its true effective 6-max/HU bucket.
    When `num_players` and `seat_index` (0 = first to act preflop, N-1 = BB) are
    provided, uses exact distance from Big Blind so 5-max UTG+1 is CO, 5-max UTG
    is HJ, 4-max UTG is CO, 3-max UTG is BTN, and 2-max Dealer/SB is HU_BTN.
    """
    p = (pos or "").strip()
    if num_players is not None and seat_index is not None and num_players >= 2:
        if num_players == 2:
            return "BB" if seat_index == 1 else "HU_BTN"
        seats_behind = (num_players - 1) - seat_index
        if seats_behind <= 0:
            return "BB"
        if seats_behind == 1:
            return "SB"
        if seats_behind == 2:
            return "BTN"
        if seats_behind == 3:
            return "CO"
        if seats_behind == 4:
            return "HJ"
        return "UTG"

    if p == "Dealer/SmallBlind":
        return "HU_BTN"
    if p in ("UTG", "UTG+1", "UTG+2"):
        return "UTG"
    if p in ("UTG+3", "HiJack"):
        return "HJ"
    if p == "CutOff":
        return "CO"
    if p == "Dealer":
        return "BTN"
    if p == "Small Blind":
        return "SB"
    if p == "Big Blind":
        return "BB"
    return "CO"


# ---------------------------------------------------------------------------
# 1. RFI (Raise First In) — 100bb 6-Max & HU GTO Opening Ranges
# ---------------------------------------------------------------------------
RFI_SPECS: Dict[str, str] = {
    # ~20% UTG (6-max LJ)
    "UTG": (
        "55+,44:0.5,"
        "A9s+,A5s-A2s:0.85,"
        "KTs+,K9s:0.65,QTs+,JTs,T9s,98s:0.85,87s:0.65,76s:0.5,"
        "ATo+,KJo+,QJo:0.5"
    ),
    # ~26% HJ (5-max UTG / 6-max HJ)
    "HJ": (
        "44+,33:0.65,22:0.5,"
        "A5s+,A4s-A2s:0.85,"
        "K9s+,K8s:0.5,Q9s+,J9s+,T9s,T8s:0.6,98s,87s,76s:0.85,65s:0.7,54s:0.5,"
        "ATo+,KJo+,KTo:0.5,QJo"
    ),
    # ~33% CO (4-max UTG / 5-max UTG+1 / 6-max CO)
    "CO": (
        "22+,"
        "A2s+,"
        "K6s+,K5s:0.75,Q8s+,Q7s:0.5,J8s+,T8s+,97s+,86s+,76s,65s,54s,"
        "A8o+,A7o:0.5,KTo+,K9o:0.5,QTo+,JTo"
    ),
    # ~50% BTN
    "BTN": (
        "22+,"
        "A2s+,"
        "K2s+,Q2s+,J4s+,T6s+,96s+,85s+,75s+,64s+,53s+,43s,"
        "A2o+,K7o+,K6o:0.6,Q8o+,J8o+,T8o+,98o,87o:0.65"
    ),
    # ~46% SB
    "SB": (
        "22+,"
        "A2s+,"
        "K2s+,Q4s+,J6s+,T6s+,96s+,86s+,75s+,64s+,54s,"
        "A3o+,K8o+,Q9o+,J9o+,T9o,98o:0.75"
    ),
    # ~78% Heads-Up BTN/SB
    "HU_BTN": (
        "22+,"
        "A2s+,K2s+,Q2s+,J2s+,T2s+,94s+,84s+,74s+,63s+,53s+,43s,"
        "A2o+,K2o+,Q5o+,J7o+,T7o+,97o+,87o,76o"
    ),
    # BB iso-raise vs limp
    "BB": (
        "66+,A8s+,A5s-A4s,K9s+,QTs+,JTs,T9s,98s,ATo+,KJo+,QJo"
    ),
}

# ---------------------------------------------------------------------------
# 2. Facing RFI — 3-Bet & Cold-Call Ranges
# ---------------------------------------------------------------------------
# Value + polarized blocker 3-bets vs early/mid/late opens
THREEBET_VS_EARLY_SPEC = (
    "QQ+,JJ:0.75,TT:0.35,"
    "AKs,AQs:0.85,AJs:0.45,A5s:0.85,A4s:0.6,"
    "KQs:0.6,KJs:0.35,QJs:0.3,"
    "AKo,AQo:0.6"
)
CALL_VS_EARLY_SPEC = (
    "JJ:0.25,TT:0.65,99-66,55:0.6,"
    "AQs:0.15,AJs:0.55,ATs,KQs:0.4,KJs:0.65,KTs:0.6,QJs:0.7,QTs:0.65,JTs,T9s:0.75,98s:0.65,87s:0.5,"
    "AQo:0.4,AJo:0.45,KQo:0.55"
)

THREEBET_VS_MID_SPEC = (
    "JJ+,TT:0.65,99:0.3,"
    "AJs+,ATs:0.5,A5s-A3s:0.75,"
    "KQs,KJs:0.65,KTs:0.45,QJs:0.5,JTs:0.35,T9s:0.3,"
    "AQo+,AJo:0.5,KQo:0.55"
)
CALL_VS_MID_SPEC = (
    "TT:0.35,99:0.7,88-44,"
    "ATs:0.5,A9s-A6s:0.65,KJs:0.35,KTs:0.55,K9s:0.5,QJs:0.5,QTs,Q9s:0.5,JTs:0.65,J9s:0.55,T9s:0.7,98s,87s,76s:0.75,65s:0.6,"
    "AJo:0.5,ATo:0.5,KQo:0.45,KJo:0.55,QJo:0.45"
)

THREEBET_VS_LATE_SPEC = (
    "99+,88:0.5,77:0.3,"
    "ATs+,A9s:0.45,A5s-A2s:0.85,"
    "KTs+,K9s:0.45,QTs+,JTs:0.65,T9s:0.5,98s:0.4,87s:0.35,"
    "AJo+,ATo:0.55,KQo,KJo:0.5,QJo:0.35"
)
CALL_VS_LATE_SPEC = (
    "88:0.5,77:0.7,66-22,"
    "A9s:0.55,A8s-A6s,K9s:0.55,K8s-K5s:0.65,Q9s-Q6s:0.7,J9s-J7s:0.7,T9s:0.5,T8s-T7s:0.7,98s:0.6,97s:0.7,87s:0.65,86s:0.6,76s,75s:0.6,65s,54s,"
    "ATo:0.45,A9o-A7o:0.65,KJo:0.5,KTo-K9o:0.65,QJo:0.65,QTo:0.7,JTo:0.75,T9o:0.6"
)

# Big Blind defense (wide call + polarized 3-bet) vs late opens (CO/BTN/SB/HU)
BB_3BET_VS_LATE_SPEC = (
    "99+,88:0.45,"
    "ATs+,A5s-A2s:0.75,"
    "KJs+,KTs:0.55,QJs:0.6,QTs:0.4,JTs:0.5,T9s:0.35,98s:0.3,87s:0.3,76s:0.3,"
    "AJo+,KQo:0.75,KJo:0.35"
)
BB_CALL_VS_LATE_SPEC = (
    "88:0.55,77-22,"
    "A9s-A6s,A5s-A2s:0.25,"
    "KTs:0.45,K9s-K2s,QJs:0.4,QTs:0.6,Q9s-Q2s,JTs:0.5,J9s-J2s,T9s:0.65,T8s-T4s,98s:0.7,97s-94s,87s:0.7,86s-84s,76s:0.7,75s-74s,65s-63s,54s-52s,43s,42s:0.6,32s:0.6,"
    "ATo-A2o,KJo:0.65,KTo-K5o,QJo-Q6o,JTo-J7o,T9o-T7o,98o-97o,87o-86o:0.8,76o:0.8,65o:0.6"
)
# Big Blind defense vs HJ/UTG opens (real 100bb BB defends ~40-46% vs 2.5x open)
BB_CALL_VS_EARLY_SPEC = (
    "TT:0.65,99-22,"
    "AJs:0.55,ATs-A2s,KQs:0.4,KJs:0.65,KTs-K5s,QJs:0.7,QTs-Q7s,JTs,J9s-J8s,T9s-T8s,98s-97s,87s-86s,76s-75s,65s-64s,54s,43s:0.7,"
    "AQo:0.4,AJo:0.65,ATo-A8o,KQo:0.7,KJo-KTo,QJo-QTo,JTo"
)

# ---------------------------------------------------------------------------
# 3. Facing 3-Bet — 4-Bet & Call Ranges
# ---------------------------------------------------------------------------
FOURBET_VALUE_AND_BLUFF_SPEC = (
    "KK+,QQ:0.85,JJ:0.45,"
    "AKs,AQs:0.5,A5s:0.8,A4s:0.55,"
    "KQs:0.35,"
    "AKo,AQo:0.45"
)
CALL_VS_3BET_IP_SPEC = (
    "QQ:0.15,JJ:0.55,TT-66,55:0.5,"
    "AQs:0.5,AJs,ATs:0.75,A5s:0.2,A4s:0.35,"
    "KQs:0.65,KJs:0.75,KTs:0.55,QJs:0.8,QTs:0.6,JTs:0.85,T9s:0.75,98s:0.65,87s:0.55,76s:0.45,"
    "AQo:0.55,AJo:0.35,KQo:0.5"
)
CALL_VS_3BET_OOP_SPEC = (
    "QQ:0.15,JJ:0.55,TT-77,66:0.5,"
    "AQs:0.5,AJs:0.85,ATs:0.55,"
    "KQs:0.65,KJs:0.55,QJs:0.65,JTs:0.7,T9s:0.55,98s:0.45,"
    "AQo:0.45,KQo:0.35"
)

# ---------------------------------------------------------------------------
# 4. Facing 4-Bet — 5-Bet Jam & Call Ranges
# ---------------------------------------------------------------------------
FIVEBET_JAM_SPEC = "AA,KK,QQ:0.7,AKs:0.8,AKo:0.65,A5s:0.45,JJ:0.25"
CALL_VS_4BET_SPEC = "QQ:0.3,JJ:0.55,TT:0.45,AKs:0.2,AQs:0.55,AJs:0.25,KQs:0.35,AKo:0.35"

# ---------------------------------------------------------------------------
# 5. Short-Stack Push/Fold (< 16 BB)
# ---------------------------------------------------------------------------
SHOVE_EARLY_SPEC = "55+,A9s+,A5s-A4s,KTs+,QJs,ATo+,KQo"
SHOVE_MID_SPEC = "33+,A4s+,K9s+,QTs+,JTs,T9s,A8o+,KJo+,QJo"
SHOVE_LATE_SPEC = "22+,A2s+,K5s+,Q8s+,J8s+,T8s+,98s,87s,A4o+,K9o+,QTo+,JTo"
CALL_SHOVE_SPEC = "77+,ATs+,KQs,AJo+,KQo:0.6"

# Pre-parsed caches for O(1) runtime lookup
RFI_CHARTS: Dict[str, Dict[str, float]] = {
    pos: parse_range_spec(spec) for pos, spec in RFI_SPECS.items()
}
THREEBET_EARLY = parse_range_spec(THREEBET_VS_EARLY_SPEC)
CALL_EARLY = parse_range_spec(CALL_VS_EARLY_SPEC)
THREEBET_MID = parse_range_spec(THREEBET_VS_MID_SPEC)
CALL_MID = parse_range_spec(CALL_VS_MID_SPEC)
THREEBET_LATE = parse_range_spec(THREEBET_VS_LATE_SPEC)
CALL_LATE = parse_range_spec(CALL_VS_LATE_SPEC)
BB_3BET_LATE = parse_range_spec(BB_3BET_VS_LATE_SPEC)
BB_CALL_LATE = parse_range_spec(BB_CALL_VS_LATE_SPEC)
BB_CALL_EARLY = parse_range_spec(BB_CALL_VS_EARLY_SPEC)

FOURBET_CHART = parse_range_spec(FOURBET_VALUE_AND_BLUFF_SPEC)
CALL_3BET_IP = parse_range_spec(CALL_VS_3BET_IP_SPEC)
CALL_3BET_OOP = parse_range_spec(CALL_VS_3BET_OOP_SPEC)

FIVEBET_CHART = parse_range_spec(FIVEBET_JAM_SPEC)
CALL_4BET_CHART = parse_range_spec(CALL_VS_4BET_SPEC)

SHOVE_CHARTS = {
    "UTG": parse_range_spec(SHOVE_EARLY_SPEC),
    "HJ": parse_range_spec(SHOVE_MID_SPEC),
    "CO": parse_range_spec(SHOVE_MID_SPEC),
    "BTN": parse_range_spec(SHOVE_LATE_SPEC),
    "SB": parse_range_spec(SHOVE_LATE_SPEC),
    "HU_BTN": parse_range_spec(SHOVE_LATE_SPEC),
    "BB": parse_range_spec(CALL_SHOVE_SPEC),
}
CALL_SHOVE_CHART = parse_range_spec(CALL_SHOVE_SPEC)


def gto_preflop_probs(
    hand: str,
    hero_pos: str,
    scenario: str,
    opener_pos: str = "CO",
    in_position: bool = True,
    eff_bb: float = 100.0,
    num_players: Optional[int] = None,
    hero_seat_index: Optional[int] = None,
    opener_seat_index: Optional[int] = None,
) -> Tuple[float, float, float]:
    """
    Return GTO mixed-strategy probabilities `(raise_prob, call_prob, fold_prob)`
    for a canonical 169 hand (`"AKs"`, `"TT"`, `"QJo"`).

    `scenario`:
      - `"rfi"`         : unopened pot (raise vs fold; call is 0 except SB complete)
      - `"vs_rfi"`      : facing a single open raise
      - `"vs_3bet"`     : facing a 3-bet
      - `"vs_4bet"`     : facing a 4-bet / 5-bet
      - `"vs_shove"`    : facing an all-in jam
    """
    hpos = normalize_position(hero_pos, num_players=num_players, seat_index=hero_seat_index)
    opos = normalize_position(opener_pos, num_players=num_players, seat_index=opener_seat_index)

    # Short-stack push/fold adjustment (< 16 BB)
    if eff_bb <= 16.0:
        if scenario == "rfi":
            p_shove = SHOVE_CHARTS.get(hpos, SHOVE_CHARTS["CO"]).get(hand, 0.0)
            return (p_shove, 0.0, max(0.0, 1.0 - p_shove))
        if scenario in ("vs_shove", "vs_4bet"):
            p_call = CALL_SHOVE_CHART.get(hand, 0.0)
            return (0.0, p_call, max(0.0, 1.0 - p_call))

    if scenario == "rfi":
        p_raise = RFI_CHARTS.get(hpos, RFI_CHARTS["CO"]).get(hand, 0.0)
        return (p_raise, 0.0, max(0.0, 1.0 - p_raise))

    if scenario == "vs_rfi":
        if hpos == "BB" and opos in ("CO", "BTN", "SB", "HU_BTN"):
            p_3b = BB_3BET_LATE.get(hand, 0.0)
            p_call = BB_CALL_LATE.get(hand, 0.0)
        elif hpos == "BB" and opos in ("UTG", "HJ"):
            p_3b = (THREEBET_EARLY if opos == "UTG" else THREEBET_MID).get(hand, 0.0)
            p_call = BB_CALL_EARLY.get(hand, 0.0)
        elif opos == "UTG":
            p_3b = THREEBET_EARLY.get(hand, 0.0)
            p_call = CALL_EARLY.get(hand, 0.0)
        elif opos in ("HJ", "CO"):
            p_3b = THREEBET_MID.get(hand, 0.0)
            p_call = CALL_MID.get(hand, 0.0)
        else:
            p_3b = THREEBET_LATE.get(hand, 0.0)
            p_call = CALL_LATE.get(hand, 0.0)
        total = p_3b + p_call
        if total > 1.0:
            p_call = max(0.0, 1.0 - p_3b)
        return (p_3b, p_call, max(0.0, 1.0 - p_3b - p_call))

    if scenario == "vs_3bet":
        p_4b = FOURBET_CHART.get(hand, 0.0)
        p_call = (CALL_3BET_IP if in_position else CALL_3BET_OOP).get(hand, 0.0)
        if p_4b + p_call > 1.0:
            p_call = max(0.0, 1.0 - p_4b)
        return (p_4b, p_call, max(0.0, 1.0 - p_4b - p_call))

    if scenario == "vs_4bet":
        p_5b = FIVEBET_CHART.get(hand, 0.0)
        p_call = CALL_4BET_CHART.get(hand, 0.0)
        if p_5b + p_call > 1.0:
            p_call = max(0.0, 1.0 - p_5b)
        return (p_5b, p_call, max(0.0, 1.0 - p_5b - p_call))

    if scenario == "vs_shove":
        p_call = CALL_SHOVE_CHART.get(hand, 0.0)
        return (0.0, p_call, max(0.0, 1.0 - p_call))

    return (0.0, 0.0, 1.0)


def range_dict_for_action(
    action_kind: str,
    position: str,
    opener_pos: str = "CO",
    in_position: bool = True,
) -> Dict[str, float]:
    """
    Return the GTO canonical-hand range dict `{hand: weight}` corresponding to
    an opponent's observed preflop action:
      `"open"`, `"call_open"`, `"3bet"`, `"call_3bet"`, `"4bet"`, `"bb_check"`, `"limp"`
    """
    pos = normalize_position(position)
    opos = normalize_position(opener_pos)

    if action_kind == "open":
        return dict(RFI_CHARTS.get(pos, RFI_CHARTS["CO"]))
    if action_kind == "3bet":
        if pos == "BB" and opos in ("CO", "BTN", "SB"):
            return dict(BB_3BET_LATE)
        if opos == "UTG":
            return dict(THREEBET_EARLY)
        if opos in ("HJ", "CO"):
            return dict(THREEBET_MID)
        return dict(THREEBET_LATE)
    if action_kind == "call_open":
        if pos == "BB" and opos in ("CO", "BTN", "SB"):
            return dict(BB_CALL_LATE)
        if opos == "UTG":
            return dict(CALL_EARLY)
        if opos in ("HJ", "CO"):
            return dict(CALL_MID)
        return dict(CALL_LATE)
    if action_kind == "4bet":
        return dict(FOURBET_CHART)
    if action_kind == "call_3bet":
        return dict(CALL_3BET_IP if in_position else CALL_3BET_OOP)
    if action_kind == "bb_check":
        # Wide unraised BB/limped range
        return parse_range_spec("22+,A2s+,K2s+,Q2s+,J4s+,T5s+,95s+,85s+,74s+,64s+,53s+,43s,A2o+,K7o+,Q8o+,J8o+,T8o+,97o+,87o")
    # Default fallback: broad reasonable range
    return dict(RFI_CHARTS["CO"])
