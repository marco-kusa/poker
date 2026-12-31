from fractions import Fraction

RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
RED = "\033[91m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
WHITE = "\033[97m"

WIDTH = 66
DIVIDER = f"{CYAN}{'═' * WIDTH}{RESET}"
SUBDIVIDER = f"{DIM}  {'-' * (WIDTH - 2)}{RESET}"


def _clear_screen(hand):
    if getattr(hand, "clear_screen", False):
        # Clear only the visible viewport without erasing terminal scrollback
        print("\033[2J\033[H", end="", flush=True)


def _all_players(hand):
    return list(hand.players) + list(getattr(hand, "folded_players", []))


def _display_name(player):
    return f"{player.name} [BOT]" if player.is_bot else f"{player.name} (YOU)"


def _human_player(hand):
    return next((p for p in _all_players(hand) if not p.is_bot), None)


def _human_names(hand):
    return {p.name for p in _all_players(hand) if not p.is_bot}


def _format_card(card):
    text = (
        f"{card.rank}{card.suit}"
        if hasattr(card, "rank") and hasattr(card, "suit")
        else str(card)
    )
    color = RED if ("♥" in text or "♦" in text) else WHITE
    return f"{BOLD}{color}{text}{RESET}"


def _format_cards(cards):
    return "  ".join(_format_card(c) for c in cards) if cards else f"{DIM}--{RESET}"


def _format_pots(hand):
    if not hand.pots:
        return f"{YELLOW}POT 1: $0{RESET}"
    parts = [
        f"{YELLOW}POT {i}: ${pot.value}{RESET}"
        for i, pot in enumerate(hand.pots, start=1)
    ]
    return "  |  ".join(parts)


def _format_your_hand(hand):
    me = _human_player(hand)
    if not me or not getattr(me, "cards", None):
        return None
    if me.curbet == "Fold":
        status = f"{DIM}FOLDED{RESET}"
    elif me.stack.value == 0:
        status = f"{BOLD}{RED}ALL-IN{RESET}"
    else:
        status = f"Stack: {GREEN}${me.stack.value}{RESET}"
    pos = (me.position or "").strip()
    return (
        f"  {BOLD}{CYAN}YOUR HAND:{RESET} [ {_format_cards(me.cards)} ]  "
        f"({pos} | {status})"
    )


def _format_history_line(entry, human_names):
    if isinstance(entry, str):
        return f"  {entry}"
    if isinstance(entry, (list, tuple)):
        if len(entry) == 2:
            if entry[0] == "New Street:":
                return f"  {CYAN}{entry[0]} {BOLD}{entry[1]}{RESET}"
            return f"  {DIM}{entry[0]} {entry[1]}{RESET}"
        if len(entry) == 4:
            # Fold entries: [street, name, "Fold", position]
            street, name, action, position = entry
            is_you = name in human_names
            label = f"{name} (YOU)" if is_you else name
            label_col = f"{CYAN}{label:<16}{RESET}" if is_you else f"{label:<16}"
            pos = (position or "").strip()
            return f"  {DIM}{street:<7}{RESET} {label_col} {DIM}{action:<9} {'':<6} {pos}{RESET}"
        if len(entry) >= 5:
            street, name, action, amount, position = entry[:5]
            is_you = name in human_names
            label = f"{name} (YOU)" if is_you else name
            label_col = f"{CYAN}{label:<16}{RESET}" if is_you else f"{label:<16}"
            amt = f"${amount}" if amount else ""
            amt_col = f"{YELLOW}{amt:<6}{RESET}" if amt else f"{'':<6}"
            pos = (position or "").strip()
            return f"  {DIM}{street:<7}{RESET} {label_col} {action:<9} {amt_col} {DIM}{pos}{RESET}"
    return f"  {' '.join(str(x) for x in entry)}"


def render_history(hand, title="Full Hand History", limit=None):
    print(f"\n{DIM}--- {title} ---{RESET}")
    human_names = _human_names(hand)
    entries = hand.history[-limit:] if limit else hand.history
    for entry in entries:
        print(_format_history_line(entry, human_names))


def render_table(hand, street_name, active_player=None, recent_limit=8):
    """Render the live table state with the human's hole cards pinned at the top."""
    _clear_screen(hand)

    board_str = f"[ {_format_cards(hand.comcards)} ]"
    print(DIVIDER)
    print(
        f"  {BOLD}{WHITE}{street_name.upper()}{RESET}  |  "
        f"BOARD: {board_str}  |  {_format_pots(hand)}"
    )
    your_hand_line = _format_your_hand(hand)
    if your_hand_line:
        print(your_hand_line)
    session_line = _format_session_line(hand)
    if session_line:
        print(session_line)
    print(DIVIDER)
    print(DIVIDER)
    print()

    print(
        f"{DIM}  {'PLAYER':<16} {'POSITION':<14} {'STACK':>8} {'BET':>9}   STATUS{RESET}"
    )
    print(SUBDIVIDER)

    for p in hand.players:
        is_active = p is active_player
        is_folded = p.curbet == "Fold"
        marker = f"{BOLD}{YELLOW}>{RESET}" if is_active else " "
        name_raw = f"{_display_name(p):<16}"
        pos_raw = f"{(p.position or '').strip():<14}"
        stack_raw = f"{f'${p.stack.value}':>8}"

        if is_folded:
            bet_raw = f"{'-':>9}"
            print(
                f"{marker} {DIM}{name_raw} {pos_raw} {stack_raw} {bet_raw}   FOLDED{RESET}"
            )
            continue

        bet_raw = f"{f'${p.curbet}':>9}"
        name_col = f"{BOLD}{CYAN}{name_raw}{RESET}" if not p.is_bot else name_raw
        stack_col = (
            f"{GREEN}{stack_raw}{RESET}"
            if p.stack.value > 0
            else f"{RED}{stack_raw}{RESET}"
        )
        bet_col = (
            f"{YELLOW}{bet_raw}{RESET}" if p.curbet > 0 else f"{DIM}{bet_raw}{RESET}"
        )

        if is_active:
            status = (
                f"{YELLOW}<< THINKING{RESET}"
                if p.is_bot
                else f"{BOLD}{GREEN}<< YOUR TURN{RESET}"
            )
        elif p.stack.value == 0:
            status = f"{BOLD}{RED}ALL-IN{RESET}"
        else:
            status = ""

        print(f"{marker} {name_col} {pos_raw} {stack_col} {bet_col}   {status}")

    if hand.history:
        render_history(hand, title="Recent Action", limit=recent_limit)

    if active_player is not None and active_player.is_bot:
        pos = (active_player.position or "").strip()
        print(
            f"\n  {YELLOW}{_display_name(active_player)} ({pos}) is thinking...{RESET}",
            flush=True,
        )


def render_turn_prompt(hand, player, prev_highest):
    """Render human-specific turn details (hand strength, to-call, pot odds)."""
    pos = (player.position or "").strip()
    hand_name = player.hand["hand"] if player.hand else ""
    print(f"\n{BOLD}{YELLOW}--- Your Turn: {_display_name(player)} ({pos}) ---{RESET}")
    print(f"  Cards: [ {_format_cards(player.cards)} ]  ({CYAN}{hand_name}{RESET})")

    status_parts = [f"Stack: {GREEN}${player.stack.value}{RESET}"]
    raw_to_call = prev_highest - player.curbet
    if raw_to_call > 0:
        to_call = min(raw_to_call, player.stack.value)
        total_pots_value = sum(pot.value for pot in hand.pots)
        status_parts.append(f"To Call: {YELLOW}${to_call}{RESET}")
        if total_pots_value > 0:
            odds = to_call / total_pots_value
            frac = Fraction(odds).limit_denominator(20)
            status_parts.append(f"Pot Odds: {round(odds, 2)} ({frac})")
    print("  " + "  |  ".join(status_parts))


def render_showdown(hand, showdown_entries, show_full_history=True):
    """
    Render showdown results, payouts, and optional full hand history.
    showdown_entries: list of (player, rank_name, best_five_cards); pass [] on fold-out.
    """
    _clear_screen(hand)

    board_str = f"[ {_format_cards(hand.comcards)} ]"
    header_label = "SHOWDOWN" if showdown_entries else "HAND COMPLETE"

    print(DIVIDER)
    print(f"  {BOLD}{WHITE}{header_label}{RESET}  |  BOARD: {board_str}")
    print(DIVIDER)

    if showdown_entries:
        print()
        for player, rank_name, best_five in showdown_entries:
            name_raw = f"{_display_name(player):<16}"
            name_col = (
                f"{BOLD}{CYAN}{name_raw}{RESET}" if not player.is_bot else name_raw
            )
            hole_str = _format_cards(player.cards)
            best_str = _format_cards(best_five)
            print(
                f"  {name_col} [ {hole_str} ]  ->  {YELLOW}{rank_name:<14}{RESET} [ {best_str} ]"
            )

    print(f"\n{DIM}--- Payouts ---{RESET}")
    winners = [p for p in _all_players(hand) if getattr(p, "hand_winnings", 0) > 0]
    for p in winners:
        name_raw = f"{_display_name(p):<16}"
        name_col = f"{BOLD}{CYAN}{name_raw}{RESET}" if not p.is_bot else name_raw
        win_str = f"+${p.hand_winnings}"
        print(
            f"  {name_col} {BOLD}{GREEN}{win_str:<8}{RESET} (Stack: {GREEN}${p.stack.value}{RESET})"
        )

    if show_full_history:
        render_history(hand, title="Full Hand History")


def render_session(results):
    """Display per-hand net results and cumulative session profit/loss."""
    if not results:
        return
    total = sum(r["net"] for r in results)
    total_color = GREEN if total > 0 else (RED if total < 0 else DIM)
    total_sign = "+" if total > 0 else ""

    chips = []
    for r in results[-10:]:
        net = r["net"]
        c = GREEN if net > 0 else (RED if net < 0 else DIM)
        sign = "+" if net > 0 else ""
        chips.append(f"H{r['hand']}:{c}{sign}${net}{RESET}")

    print(f"\n{DIM}--- Session ({len(results)} hands) ---{RESET}")
    print("  " + "  ".join(chips))
    print(f"  Total Net: {BOLD}{total_color}{total_sign}${total}{RESET}")


def _format_session_line(hand):
    results = getattr(hand, "session_results", None)
    if not results:
        return None
    total = sum(r["net"] for r in results)
    total_color = GREEN if total > 0 else (RED if total < 0 else DIM)
    total_sign = "+" if total > 0 else ""

    chips = []
    for r in results[-8:]:
        net = r["net"]
        c = GREEN if net > 0 else (RED if net < 0 else DIM)
        sign = "+" if net > 0 else ""
        chips.append(f"H{r['hand']}:{c}{sign}${net}{RESET}")

    return (
        f"  {DIM}SESSION:{RESET} "
        + "  ".join(chips)
        + f"  |  Net: {BOLD}{total_color}{total_sign}${total}{RESET}"
    )
