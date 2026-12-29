from pprint import pprint
from modules.helper_funcs import *

# ANSI color codes
RESET  = "\033[0m"
BOLD   = "\033[1m"
DIM    = "\033[2m"
RED    = "\033[91m"
GREEN  = "\033[92m"
YELLOW = "\033[93m"
CYAN   = "\033[96m"
WHITE  = "\033[97m"
BLUE = "\033[94m"

SUIT_COLORS = {
    "♥": RED,
    "♦": BLUE,
    "♣": GREEN,
    "♠": WHITE,
}

def PLAYERS():
    players = [
        (["Player0", 500], {"debug_cards": ["6♣", "2♦"]}),
        (["Player1", 750], {"debug_cards": ["8♥", "5♣"]}),
        (["Player2", 800], {"debug_cards": ["8♣", "2♠"]}),
        (["Player3", 850], {"debug_cards": ["7♦", "2♣"]}),
        (["Player4", 2000], {"debug_cards": ["8♣", "2♠"]}),
        (["Player5", 1500], {"debug_cards": ["7♦", "2♣"]}),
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
    s = str(card)
    for suit, color in SUIT_COLORS.items():
        if suit in s:
            return f"{color}{BOLD}{s}{RESET}"
    return f"{WHITE}{BOLD}{s}{RESET}"


def FormatCards(cards):
    if not cards:
        return f"{DIM}--{RESET}"
    return "[ " + "  ".join(FormatCard(c) for c in cards) + " ]"


def PrintTableHeader(street_name, comcards, pots):
    pot_str = "  |  ".join(
        f"{YELLOW}{BOLD}POT {i + 1}: ${p.value}{RESET}"
        for i, p in enumerate(pots)
        if p.value > 0 or i == 0
    )
    board_str = FormatCards(comcards)
    print(f"{CYAN}{'═' * 64}{RESET}")
    print(f"  {BOLD}{street_name.upper()}{RESET}  |  BOARD: {board_str}  |  {pot_str}")
    print(f"{CYAN}{'═' * 64}{RESET}\n")


def PrintPlayersTable(players, current_player):
    print(f"  {DIM}{'PLAYER':<12}{'POSITION':<14}{'STACK':>9}{'BET':>10}   {'STATUS'}{RESET}")
    print(f"  {DIM}{'-' * 56}{RESET}")
    for p in players:
        pos = p.position.strip()
        is_folded = p.curbet == "Fold"
        is_all_in = (not is_folded) and p.stack.value == 0
        is_turn = p is current_player

        bet_str = "-" if is_folded or p.curbet == 0 else f"${p.curbet}"
        stack_str = f"${p.stack.value}"

        if is_turn:
            marker = f"{GREEN}{BOLD}> "
            status = f"{GREEN}{BOLD}<< YOU{RESET}"
            row_color = f"{GREEN}{BOLD}"
        elif is_folded:
            marker = "  "
            status = "FOLDED"
            row_color = DIM
        elif is_all_in:
            marker = "  "
            status = f"{YELLOW}{BOLD}ALL-IN{RESET}"
            row_color = ""
        else:
            marker = "  "
            status = ""
            row_color = ""

        print(
            f"{marker}{row_color}{p.name:<12}{pos:<14}{stack_str:>9}{bet_str:>10}{RESET}   {status}"
        )
    print()


def PrintRecentHistory(history, limit=8):
    print(f"{DIM}--- Recent Action ---{RESET}")
    for entry in history[-limit:]:
        # Strip the repetitive "Hand History:" prefix if stored in the string
        clean = str(entry).replace("Hand History:", "").strip()
        print(f"  {DIM}{clean}{RESET}")
    print()