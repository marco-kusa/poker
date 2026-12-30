from pprint import pprint
from modules.helper_funcs import StreetIdxToStreet, ValueContainer
from modules.bot_funcs import PokerBot

RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
RED = "\033[91m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
BLUE = "\033[94m"
CYAN = "\033[96m"
WHITE = "\033[97m"

SUIT_COLORS = {
    "♥": RED,
    "♦": BLUE,
    "♣": GREEN,
    "♠": WHITE,
}

ACTION_KEYS = {
    "Fold": "1",
    "Check": "2",
    "Call": "3",
    "Bet": "4",
    "Raise": "5",
    "AllIn": "6",
}


def PLAYERS():
    # Player0 is human (agent=None); bot seats pick a random style on init
    players = [
        (["Player0", 3000], {"debug_cards": ["6♣", "2♦"]}),
        (["Player1", 3000], {"debug_cards": ["8♥", "5♣"], "agent": PokerBot()}),
        (["Player2", 3000], {"debug_cards": ["8♣", "2♠"], "agent": PokerBot()}),
        (["Player3", 3000], {"debug_cards": ["7♦", "2♣"], "agent": PokerBot()}),
        (["Player4", 3000], {"debug_cards": ["K♣", "Q♦"], "agent": PokerBot()}),
        (["Player5", 3000], {"debug_cards": ["T♣", "9♠"], "agent": PokerBot()}),
    ]
    return [([p[0][0], ValueContainer(p[0][1])], p[1]) for p in players]


def PopulatePositions(players):
    number_of_players = len(players)
    positions = []
    if number_of_players > 2:
        positions.append(
            dict(
                [
                    (0, "UTG  "),
                    (1, "UTG+1"),
                    (2, "UTG+2"),
                    (3, "UTG+3"),
                    (4, "UTG+4"),
                    (5, "UTG+5"),
                    (6, "7th  "),
                    (7, "8th  "),
                    (8, "9th  "),
                    (9, "10th "),
                    (number_of_players - 1, "Big Blind  "),
                    (number_of_players - 2, "Small Blind"),
                    (number_of_players - 3, "Dealer     "),
                    (number_of_players - 4, "CutOff     "),
                    (number_of_players - 5, "HiJack     "),
                ]
            )
        )
    if number_of_players > 4 and number_of_players <= 6:
        positions.append(dict([(0, "UTG "), (1, "UTG+1")]))
    if number_of_players > 2 and number_of_players <= 4:
        positions.append(dict([(0, "UTG ")]))
    if number_of_players == 2:
        positions.append(dict([(1, "Big Blind"), (0, "Dealer/SmallBlind")]))
    for player in players:
        for pos_dict in positions:
            try:
                player.position = pos_dict[player.index]
            except:
                pass


def FoldedPlayers(players):
    return [p for p in players if p.curbet == "Fold"]


def AllinPlayers(players):
    return [p for p in players if p.stack.value == 0 and p.curbet != "Fold"]


def ActivePlayers(players):
    return list(set(players) - set(FoldedPlayers(players)))


def MyPots(player, pots):
    return [pot for pot in pots if player.name in pot.players_stakes.keys()]


def GetPotStakes(pot):
    stakes = []
    for player, stake in pot.players_stakes.items():
        stakes.append((player, stake.value))
    return stakes


def CleanPotStakes(pot):
    # Removes a player from a pot if his stake is zero, this
    # is needed if the big blind goes all in witha smaller stack
    # than a previous all-in, for example
    players_to_remove = []
    for player, stake in pot.players_stakes.items():
        if stake.value == 0:
            players_to_remove.append(player)
    for player in players_to_remove:
        del pot.players_stakes[player]


def PrintCards(cards):
    try:
        return [card.rank + card.suit for card in cards]
    except:
        return False


def PrintCardsAsString(cards):
    try:
        return " ".join([card.rank + card.suit for card in cards])
    except:
        return False


def PrintPlayers(hand):
    pprint(
        [
            (p.name, "$" + str(p.stack.value), "$" + str(p.curbet), p.position)
            for p in hand.players
        ]
    )
    print("\n")


def PrintPots(hand):
    for pot in hand.pots:
        print("POT N" + str(hand.pots.index(pot) + 1) + " =", "$" + str(pot.value))


def PrintPotsDebug(hand):
    for pot in hand.pots:
        print(hand.pots.index(pot), pot.value, GetPotStakes(pot), pot.MAX)


def ActivePlayersWithHand(players, hand):
    return [p for p in players if p.hand["strength"] == hand]


def GetPlayersInPot(players, pot):
    return [p for p in players if p.name in pot.players_stakes.keys()]


def GetHandWithStrength(strength, players):
    return next(iter([p.hand for p in players if p.hand["strength"] == strength]))


def GetPlayerNames(players):
    return [p.name for p in players]


def FormatCard(card):
    s = f"{card.rank}{card.suit}" if hasattr(card, "rank") else str(card)
    for suit, color in SUIT_COLORS.items():
        if suit in s:
            return f"{color}{BOLD}{s}{RESET}"
    return f"{WHITE}{BOLD}{s}{RESET}"


def FormatCards(cards):
    if not cards:
        return "--"
    return "[ " + "  ".join(FormatCard(c) for c in cards) + " ]"


def PrintTableState(hand, current_player, show_cards=False):
    street_name = StreetIdxToStreet(hand.street).upper()
    board_str = FormatCards(hand.comcards)
    pots_str = (
        "  |  ".join(
            f"POT {i + 1}: {YELLOW}${pot.value}{RESET}"
            for i, pot in enumerate(hand.pots)
            if pot.value > 0
        )
        or f"POT 1: {YELLOW}$0{RESET}"
    )

    bar = "═" * (76 if show_cards else 64)
    print(f"\n{CYAN}{bar}{RESET}")
    print(f"  {BOLD}{street_name}{RESET}  |  BOARD: {board_str}  |  {pots_str}")
    print(f"{CYAN}{bar}{RESET}\n")

    # Add a fixed-width CARDS column only when show_cards is enabled on the hand
    cards_header = f"  {'CARDS':<10}" if show_cards else ""
    print(
        f"  {'PLAYER':<11} {'POSITION':<14} {'STACK':>8} {'BET':>9}{cards_header}   {'STATUS'}"
    )
    print(f"  {'-' * (68 if show_cards else 56)}")

    for p in hand.players:
        is_current = p is current_player
        prefix = f"{YELLOW}>{RESET} " if is_current else "  "
        pos = (p.position or "").strip()
        stack_str = f"${p.stack.value}"

        if p.curbet == "Fold":
            bet_str = "--"
            # Render folded cards without inner color codes so ANSI resets don't cancel DIM
            if show_cards:
                plain_cards = (
                    f"[ {p.cards[0].rank}{p.cards[0].suit}  {p.cards[1].rank}{p.cards[1].suit} ]"
                    if p.cards
                    else f"{'--':<10}"
                )
                cards_col = f"  {plain_cards}"
            else:
                cards_col = ""
            row = f"{DIM}{prefix}{p.name:<11} {pos:<14} {stack_str:>8} {bet_str:>9}{cards_col}   FOLDED{RESET}"
            print(row)
            continue

        # Every 2-card hand is 10 visible chars ("[ 6♣  2♦ ]"), avoiding ANSI-width padding issues
        if show_cards:
            cards_str = FormatCards(p.cards) if p.cards else f"{'--':<10}"
            cards_col = f"  {cards_str}"
        else:
            cards_col = ""

        bet_str = f"${p.curbet}" if p.curbet else "$0"
        if is_current:
            # Show a distinct indicator when a bot is currently acting
            status = (
                f"{YELLOW}{BOLD}<< THINKING{RESET}"
                if p.agent is not None
                else f"{YELLOW}{BOLD}<< YOU{RESET}"
            )
            print(
                f"{prefix}{BOLD}{p.name:<11}{RESET} {pos:<14} {GREEN}{stack_str:>8}{RESET} {bet_str:>9}{cards_col}   {status}"
            )
        elif p.stack.value == 0:
            status = f"{RED}ALL-IN{RESET}"
            print(
                f"{prefix}{p.name:<11} {pos:<14} {stack_str:>8} {bet_str:>9}{cards_col}   {status}"
            )
        else:
            status = p.last_action or ""
            print(
                f"{prefix}{p.name:<11} {pos:<14} {stack_str:>8} {bet_str:>9}{cards_col}   {status}"
            )


def PrintRecentHistory(history, limit=8):
    if not history:
        return
    # Slice only when a limit is provided; limit=None dumps the entire hand
    entries = history[-limit:] if limit is not None else history
    header = "Recent Action" if limit is not None else "Full Hand History"
    print(f"\n{CYAN}--- {header} ---{RESET}")
    for entry in entries:
        print("  " + " ".join(str(x) for x in entry))


def PrintShowdown(hand, payouts):
    bar = "═" * 64
    print(f"\n{CYAN}{bar}{RESET}")
    print(f"  {BOLD}SHOWDOWN{RESET}  |  BOARD: {FormatCards(hand.comcards)}")
    print(f"{CYAN}{bar}{RESET}\n")

    for p in hand.players:
        if p.curbet == "Fold":
            continue
        hole = FormatCards(p.cards)
        best = FormatCards(p.hand["cards"])
        rank_name = p.hand["hand"]
        print(f"  {p.name:<12} {hole}  ->  {BOLD}{rank_name:<14}{RESET} {best}")

    if payouts:
        print(f"\n{GREEN}--- Payouts ---{RESET}")
        for player_name, amount in payouts:
            stack = next(
                (p.stack.value for p in hand.players if p.name == player_name), 0
            )
            print(f"  {player_name:<12} {GREEN}+${amount}{RESET}  (Stack: ${stack})")
    # Always show the full action log at showdown so bot-only streets aren't invisible
    PrintRecentHistory(hand.history, limit=None)


def Action(options):
    key_to_action = {ACTION_KEYS[opt]: opt for opt in options}
    prompt = "   ".join(f"{ACTION_KEYS[opt]}) {opt}" for opt in options)
    print(f"\n  {prompt}")
    while True:
        choice = input("  > ").strip()
        if choice in key_to_action:
            return key_to_action[choice]
        valid = ", ".join(key_to_action.keys())
        print(f"  Invalid choice. Pick one of: {valid}")
