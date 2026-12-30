# Idea
# Hand lists wit ID and bets..cards and results
# Somehow map positions to poker names of positions and maybe area as well

import random
from random import shuffle
import numpy as np
from collections import deque
import inspect
from collections import defaultdict
from modules.hand_funcs import *
from modules.player_funcs import *
from modules import cli_ui
from pprint import pprint
from fractions import Fraction
from uuid import uuid1


def MapStreet(idx):
    streets = dict([(2, "PreFlop"), (3, "Flop"), (4, "Turn"), (5, "River")])
    return streets[idx]


def PickRandomCards(number):
    cards = np.random.choice(hand.deck.contents, number, replace=False)
    for card in cards:
        hand.deck.RemoveCard(card)
    return SortCardsByRank(list(cards))


class Player(object):
    @property
    def stack(self):
        return self._stack

    @stack.setter
    def stack(self, stack):
        self._stack = stack
        # When a player hits 0 chips, cap pots at their total hand commitment (starting_stack),
        # not curbet which resets on every street
        if self._stack.value == 0 and getattr(self, "starting_stack", 0) > 0:
            hand.pots[0].SetMax(self.starting_stack)

    def __init__(
        self, name, stack, straddle=0, debug_cards=None, agent=None, is_bot=None
    ):
        self.index = None
        self.last_action = None
        self.debug_cards = debug_cards
        self.agent = agent
        # Explicit is_bot flag; defaults from whether an agent is attached
        self.is_bot = (agent is not None) if is_bot is None else is_bot
        self.straddle = straddle
        self.flop_index = None
        self.position = None
        self.name = name
        self.stack = stack
        self.info = []
        self.starting_stack = stack.value
        self.hand_winnings = 0
        self.curbet = 0
        self._cards = None
        self.hand = None
        self.isdealer = False

    def GetHandRank(self):
        self.hand = HandRank([x for x in self.cards] + [x for x in hand.comcards])

    @property
    def cards(self):
        return self._cards

    @cards.setter
    def cards(self, cards):
        self._cards = cards
        self.GetHandRank()

    def reset_for_hand(self):
        self.index = None
        self.flop_index = None
        self.position = None
        self.last_action = None
        self.starting_stack = self.stack.value
        self.hand_winnings = 0
        self.curbet = 0
        self._cards = None
        self.hand = None
        self.isdealer = False

    def GetMinRaise(self):
        highest_bet = max(
            (p.curbet for p in hand.players if isinstance(p.curbet, int)),
            default=0,
        )
        return highest_bet + hand.min_raise_delta

    def GenOptions(self):
        options = []
        # You can always fold
        options.append("Fold")
        # Let's differentiate between call, raise and check, bet
        # You call if there is a bet which is higher than you current bet
        if any(
            p.curbet > self.curbet
            for p in [p for p in hand.players if isinstance(p.curbet, int)]
        ):
            options.append("Call")
            options.append("Raise")
        elif hand.street == 2 and self.curbet == hand.small_blind * 2:
            options.append("Check")
            options.append("Raise")
        else:
            options.append("Check")
            options.append("Bet")
        options.append("AllIn")
        # and they are in the same pot, which they wouldnt be if they went all in on flop with smaller stack
        if (
            any(
                [
                    p
                    for p in hand.players
                    if isinstance(p.curbet, int) and p.curbet >= self.stack.value
                ]
            )
            or
            # if minraise is bigger than our stack, we can only call or go all in
            self.GetMinRaise() > self.stack.value
        ):
            options.remove("Raise")
        return options

    def BetPrompt(self, minbet):
        while True:
            try:
                betsize = int(
                    input(
                        "%s, enter bet size %s-%s\n"
                        % (self.name, minbet, self.stack.value)
                    )
                )
                if betsize < minbet or betsize > self.stack.value:
                    raise ValueError
                return betsize
            except ValueError:
                print(
                    "Invalid integer. The number must be in the range of %s-%s."
                    % (minbet, self.stack.value)
                )

    def _bet(self, minbet=False, betsize=False):
        minbet = minbet - self.curbet
        if betsize is False:
            betsize = self.BetPrompt(minbet)
        ## Action special definitions
        if betsize == self.stack.value:
            self.last_action = "AllIn"
        ## Big and small blind "Post" the blinds
        if (
            hand.street == 2
            and (betsize == hand.small_blind or betsize == hand.small_blind * 2)
            and self.index >= hand.start_players_n - 2
            and self.curbet == 0
        ):
            self.last_action = "Post"
        if self.last_action == "Raise" and betsize == minbet:
            self.last_action = "MinRaise"
        TakeValue(self.stack, betsize)
        self.curbet = self.curbet + betsize
        # Need to trigger value change
        self.stack = self.stack
        # self.stack = self.stack - betsize
        main_pot = hand.pots[0]
        main_pot.Add((betsize), self.name)
        # hand.minbet = self.curbet
        betsize_in_hand_history = str(betsize) if self.last_action != "Check" else ""
        hand.history.append(
            [
                StreetIdxToStreet(hand.street),
                self.name,
                self.last_action,
                betsize_in_hand_history,
                self.position,
            ]
        )
        return self.curbet

    def Raise(self, *args, betsize=False, **kwargs):
        self.last_action = "Raise"
        minbet = self.GetMinRaise()
        return self._bet(minbet=minbet, betsize=betsize)

    def Bet(self, minbet, betsize=False):
        self.last_action = "Bet"
        return self._bet(minbet=minbet, betsize=betsize)

    def Check(self, minbet):
        self.last_action = "Check"
        return self._bet(minbet=minbet, betsize=0)

    def AllIn(self, minbet):
        self.last_action = "AllIn"
        return self._bet(minbet=minbet, betsize=self.stack.value)

    def Call(self, minbet):
        self.last_action = "Call"
        minbet = minbet - self.curbet
        betsize = minbet if minbet <= self.stack.value else self.stack.value
        return self._bet(minbet=minbet, betsize=betsize)

    def Fold(self, *args, **kwargs):
        # hand.players.remove(self)
        self.last_action = "Fold"
        hand.history.append(
            [StreetIdxToStreet(hand.street), self.name, "Fold", self.position]
        )
        self.curbet = "Fold"


class StakesDict(defaultdict):
    def __missing__(self, key):
        self[key] = value = ValueContainer(0)
        return value


class Pot(object):
    def __init__(self, MAX=float("inf")):
        self.players_stakes = StakesDict()
        self.MAX = MAX

    @property
    def value(self):
        return sum([x.value for x in self.players_stakes.values()])

    def SetMax(self, MAX):
        # Ignore non-positive caps so we never create a dead 0-cap side pot
        if MAX <= 0:
            return

        if self.MAX != float("inf"):
            # Pot is already capped at this exact amount (e.g., two equal stacks all-in)
            if MAX == self.MAX:
                return
            if MAX > self.MAX:
                try:
                    next_pot = hand.pots[hand.pots.index(self) + 1]
                except IndexError:
                    hand.pots.append(Pot())
                    next_pot = hand.pots[hand.pots.index(self) + 1]
                next_pot.SetMax(MAX - self.MAX)
            else:
                new_pot_index = hand.pots.index(self)
                hand.pots.insert(new_pot_index, Pot(MAX=MAX))
                for player, potstake in hand.pots[
                    new_pot_index + 1
                ].players_stakes.items():
                    hand.pots[new_pot_index].players_stakes[player].value += TakeValue(
                        potstake, MAX
                    )
                CleanPotStakes(hand.pots[new_pot_index + 1])
                self.MAX = self.MAX - MAX
        else:
            self.MAX = MAX
            # Spill any chips already above the new cap into the next side pot
            excess_stakes = []
            for player, potstake in self.players_stakes.items():
                if potstake.value > MAX:
                    excess = potstake.value - MAX
                    potstake.value = MAX
                    excess_stakes.append((player, excess))
            if excess_stakes:
                next_index = hand.pots.index(self) + 1
                if next_index >= len(hand.pots):
                    hand.pots.append(Pot())
                for player, excess in excess_stakes:
                    hand.pots[next_index].Add(excess, player)

    def Add(self, value, player):
        if self.players_stakes[player].value + value <= self.MAX:
            self.players_stakes[player].value += value
        else:
            bet = ValueContainer(value)
            player_max = self.MAX - self.players_stakes[player].value
            pot_max = TakeValue(bet, player_max)
            self.players_stakes[player].value += pot_max
            if bet.value > 0:
                next_index = hand.pots.index(self) + 1
                if next_index >= len(hand.pots):
                    hand.pots.append(Pot())
                hand.pots[next_index].Add(bet.value, player)


class Hand(object):
    def __init__(
        self,
        debug=False,
        show_cards=False,
        clear_screen=True,
        ui=None,
        players=None,
        dealer_idx=None,
        session_results=None,
    ):
        self.init = False
        self.ui = ui
        self.session_results = session_results or []
        self.init = False
        self.ui = ui
        self.id = str(uuid1().hex)
        self.history = []
        self.history.append(["Hand Id:", self.id])
        self.over = False
        self.complete = False
        self.street_complete = True
        self.clear_screen = clear_screen if not debug else True
        self.betting = True
        self.debug = debug
        self.show_cards = show_cards if not debug else True
        self.deck = Deck()
        self.pots = [Pot()]
        self.street = 2
        self.debug_board = ["J♥", "T♥", "9♦", "7♠", "T♠"] if debug == True else None
        self.small_blind = 10
        self.min_raise_delta = 2 * self.small_blind
        self._comcards = []
        self.folded_players = []
        self.winning_hands = []

        if players is not None:
            for p in players:
                p.reset_for_hand()
            self.players = deque(players)
        else:
            self.players = deque(
                [Player(*args, **kwargs) for args, kwargs in PLAYERS()]
            )
        self.start_players_n = len(self.players)

        if dealer_idx is not None:
            self.first_dealer_idx = dealer_idx % len(self.players)
        else:
            self.first_dealer_idx = (
                list(self.players).index(
                    np.random.choice(self.players, 1, replace=False)[0]
                )
                if not debug
                else 1
            )

        self.players[self.first_dealer_idx].isdealer = True
        # Now let's rotate the players so that the dealer is in position -3
        rotate = (len(self.players) - self.first_dealer_idx) - 3
        self.players.rotate(rotate)
        # Lets write the initial index inside the players so that we never loose track of what the inital positions were
        for idx, p in enumerate(self.players):
            p.index = idx
        # Lets rotate the players again to get the order they play on the flop onwards
        self.players.rotate(2)
        for idx, p in enumerate(self.players):
            p.flop_index = idx
        # Lets reposition the players
        self.players.rotate(-2)
        # Let's turn players into a list again to be able to remove items while looping - (not used anymore..)
        self.players = list(self.players)
        # Let's convert player indexes into table positions
        PopulatePositions(self.players)
        # The last player to act was the big blind, or straddle when we introduce it..
        # So we might change this to player with biggest bet etc
        self.last_player_to_act = {}

        if self.debug:
            for card_str in self.debug_board or []:
                self._reserve_debug_card(card_str)
            for p in self.players:
                for card_str in p.debug_cards or []:
                    self._reserve_debug_card(card_str)

    def __getstate__(self):
        state = self.__dict__.copy()
        # Exclude the UI module from pickled hand state
        state["ui"] = None
        return state

    @property
    def comcards(self):
        return self._comcards

    @comcards.setter
    def comcards(self, cards):
        self._comcards = cards
        for p in self.players:
            p.GetHandRank()

    def _reserve_debug_card(self, card_str):
        if len(card_str) != 2:
            raise ValueError(f"Invalid debug card format: {card_str!r}")
        rank, suit = card_str[0], card_str[1]
        match = next(
            (c for c in self.deck.contents if c.rank == rank and c.suit == suit),
            None,
        )
        if match is None:
            raise ValueError(f"Duplicate or invalid debug card: {card_str}")
        self.deck.RemoveCard(match)

    def DealOntable(self, number):
        self.comcards = (
            [*self.comcards, *PickRandomCards(number)]
            if not self.debug_board
            else GetCardsfromPrintCards(self.debug_board[: len(self.comcards) + number])
        )

    def NewStreet(self):
        if not self.street_complete:
            return False
        self.street_complete = False
        self.history.append(["New Street:", StreetIdxToStreet(self.street)])
        # Move foldeed players
        self.folded_players = self.folded_players + [
            p for p in self.players if p.curbet == "Fold"
        ]
        # Remove folded players
        self.players = [p for p in self.players if not p.curbet == "Fold"]
        # At each street we need to clear the bets
        for p in self.players:
            p.curbet = 0
        # and set the minimum bet to the big blind again
        self.minbet = self.small_blind * 2
        self.curbet = self.minbet if self.street == 2 else 0
        self.min_raise_delta = 2 * self.small_blind

    def _close_street(self):
        # 1. Decide how many community cards to deal
        if self.HandBettingOver():
            # Betting is finished for the whole hand:
            # - All-in showdown (not self.over) -> run out whatever is left to reach 5 board cards
            # - Fold-out win (self.over is True) -> deal nothing
            cards_to_deal = 5 - len(self.comcards) if not self.over else 0
        elif self.street < 5:
            # Normal street advance: 3 cards for flop (street 2), 1 for turn (3) or river (4)
            cards_to_deal = 3 if self.street == 2 else 1
        else:
            # River (street 5) just finished -> no more cards to deal
            cards_to_deal = 0

        if cards_to_deal > 0:
            self.DealOntable(cards_to_deal)

        # 2. Rotate seating order from pre-flop (UTG first) to post-flop (SB first)
        if self.street == 2:
            self.PositionPlayersForFlop()

        # 3. Mark street finished, advance street counter, and save state
        self.street_complete = True
        self.street += 1
        PersistHand(self)

    def PlayerBettingOver(self):
        # Skip betting turn if player has folded or is all in
        return True if p.curbet == "Fold" or p.stack.value == 0 else False

    def StreetBettingOver(self, idx):
        if self.street == 2:  # PreFlop
            if (
                # All players have the same bet, hence the last has called closing the round
                all(
                    p.curbet == self.curbet
                    for p in list(
                        set(self.players)
                        - set(FoldedPlayers(self.players))
                        - set(AllinPlayers(self.players))
                    )
                )
                and
                # We are not in the big blind on the next round. Preflop the big blind will have the same bet as everyone else, but still gets to decide what to do
                # This is the only instance when this happens in a hand
                not (
                    idx == len(self.players) - 2 and self.curbet == self.small_blind * 2
                )
            ):
                return True
        else:  # Postflop
            if (
                # All players have the same bet, hence the last has called closing the round and it's not the start of a betting round when the current bet is zero
                (
                    all(
                        p.curbet == self.curbet
                        for p in list(
                            set(self.players)
                            - set(FoldedPlayers(self.players))
                            - set(AllinPlayers(self.players))
                        )
                    )
                    and self.curbet != 0
                )
                or
                # All the players left in the hand have checked, the round is over
                (
                    all(
                        p.curbet == 0
                        for p in [p for p in self.players if isinstance(p.curbet, int)]
                    )
                    and idx == len(self.players) - 1
                )
            ):
                return True
        return False

    def HandBettingOver(self):
        betting_players = list(
            set(self.players)
            - set(FoldedPlayers(self.players))
            - set(AllinPlayers(self.players))
        )
        active_players = list(set(self.players) - set(FoldedPlayers(self.players)))
        if len(betting_players) > 1:
            self.betting = True
        elif len(betting_players) == 1:
            # Needed if all players are all-in preflop before the big blind, otherwise would skip it
            self.betting = False if betting_players[0].curbet >= self.curbet else True
        else:
            self.betting = False
        # Note that betting might be over but we still need to go to showdown
        # Guard with `not self.over` so repeated calls (e.g. from _close_street) never pay out twice
        if not self.over and not self.betting and len(active_players) == 1:
            self.over = True
            winning_player = next(filter(lambda p: p.curbet != "Fold", self.players))
            for pot in self.pots:
                value_taken = TakeValueFromPot(pot, 1)
                winning_player.stack.value += value_taken
                winning_player.hand_winnings += value_taken

        if self.debug:
            PrintPotsDebug(self)
            pprint(
                [
                    (
                        p.name,
                        p.starting_stack,
                        p.stack.value,
                        (p.stack.value - p.starting_stack),
                    )
                    for p in self.players
                ]
            )
        return not self.betting

    def SkipBettingTurn(self, player):
        # Skip betting turn if player has folded or is all in
        return True if (player.curbet == "Fold" or player.stack.value == 0) else False

    def BettingRound(self):
        # If resuming mid-street, seek forward once to the player after last_player_to_act
        seeking = self.last_player_to_act.get("street") == self.street
        end = False
        while True:
            for idx, p in enumerate(self.players):
                if seeking:
                    prev_idx = (idx - 1) % len(self.players)
                    if self.last_player_to_act["index"] != prev_idx:
                        continue
                    seeking = False
                if self.HandBettingOver():
                    self._close_street()
                    end = True
                    break
                if self.SkipBettingTurn(p):
                    # Skip if player has folded or is all in
                    if self.StreetBettingOver(idx):
                        self._close_street()
                        end = True
                        break
                    continue

                player_options = p.GenOptions()
                prev_highest = max(
                    (pl.curbet for pl in self.players if isinstance(pl.curbet, int)),
                    default=0,
                )

                # Delegate all table and history rendering to the UI layer
                if self.ui:
                    self.ui.render_table(
                        self, StreetIdxToStreet(self.street), active_player=p
                    )

                if p.is_bot:
                    # Bot turn: choose action/size programmatically without blocking on CLI input
                    chosen_action, bot_betsize = p.agent.decide(self, p, player_options)
                    if chosen_action in ("Bet", "Raise"):
                        bet = getattr(p, chosen_action)(
                            minbet=self.minbet, betsize=bot_betsize
                        )
                    else:
                        bet = getattr(p, chosen_action)(minbet=self.minbet)
                else:
                    # Human turn: render turn details via UI, then prompt for action
                    if self.ui:
                        self.ui.render_turn_prompt(self, p, prev_highest)
                    bet = getattr(p, Action(player_options))(minbet=self.minbet)

                if p.curbet != "Fold" and bet > prev_highest:
                    raise_delta = bet - prev_highest
                    if raise_delta > self.min_raise_delta:
                        self.min_raise_delta = raise_delta
                    self.curbet = bet
                    self.minbet = bet

                # This is the point of save of the single player betting action
                self.last_player_to_act = {
                    "index": self.players.index(p),
                    "street": self.street,
                }
                PersistHand(self)
                if self.StreetBettingOver(idx):
                    self._close_street()
                    end = True
                    break
            if end:
                break

    def ShowDown(self):
        active_players = ActivePlayers(self.players)
        ranked_unique_hands = sorted(
            list(set(p.hand["strength"] for p in active_players)), reverse=True
        )
        for hand in ranked_unique_hands:
            hand_value = 0
            players_with_hand = ActivePlayersWithHand(self.players, hand)
            for pot in self.pots:
                # How many players with this hand have a stake in the pot?
                hand_players_in_pot = GetPlayersInPot(players_with_hand, pot)
                # We take our share, once taken we need decrease the share divisor
                share = len(hand_players_in_pot)
                # If we are iterating, we are in the pot!
                for player in hand_players_in_pot:
                    # We get the value of the pot divided by the number of the hand_players in pot
                    value_taken = TakeValueFromPot(pot, share)
                    player.stack.value += value_taken
                    player.hand_winnings += value_taken
                    hand_value += value_taken
                    share -= 1
            # Nothing more to take, we are done
            self.winning_hands += [
                GetHandCards(GetHandWithStrength(hand, active_players)),
                GetPlayerNames(players_with_hand),
                hand_value,
                [(p.name, p.hand_winnings) for p in players_with_hand],
            ]
            # log winning hands and value taken by players
            # Nothing more to take, we are done
            if not len(PotsWithValue(self.pots)):
                break

        if self.ui:
            showdown_entries = [
                (p, p.hand["hand"], GetHandCards(p.hand)) for p in active_players
            ]
            self.ui.render_showdown(self, showdown_entries)

    def PositionPlayersForFlop(self):
        # Sort remaining players based on their flop_index, unless it's heads up and they need to be swapped
        if self.start_players_n > 2:
            self.players.sort(key=lambda p: p.flop_index)
        else:
            self.players[0], self.players[1] = self.players[1], self.players[0]

    def DealCardsToPlayers(self):
        for p in self.players:
            p.cards = (
                GetCardsfromPrintCards(p.debug_cards)
                if (self.debug == True and p.debug_cards)
                else PickRandomCards(2)
            )

    def PreFlop(self):
        self.NewStreet()
        # Small and big blind, pay!
        # Do not pay again if Preflop is being resumed
        if not self.last_player_to_act:
            self.players[-2]._bet(betsize=self.small_blind)
            self.players[-1]._bet(betsize=self.small_blind * 2)
            self.last_player_to_act["index"] = self.start_players_n - 1
            self.last_player_to_act["street"] = self.street
        # Start betting round
        self.BettingRound()

    def Flop(self):
        if self.over:
            return True
        self.NewStreet()
        if self.betting:
            self.BettingRound()

    def Turn(self):
        if self.over:
            return True
        self.NewStreet()
        if self.betting:
            self.BettingRound()

    def River(self):
        if self.over:
            return True
        self.NewStreet()
        if self.betting:
            self.BettingRound()
        self.ShowDown()

    # Streets are starting to look the same, we might want to generalize this
    def Run(self):
        #!! This code runs only the FIRST time the hand is run
        # We deal cards to players before saving the hand, if the hand during preflop betting, we want the cards to be the same
        if not self.init:
            self.DealCardsToPlayers()
            self.init = True
            PersistHand(self)
        for street in STREETS():
            # Skip completed streets if we are resuming
            if StreetNameToIdx(street) >= self.street:
                getattr(self, street)()
        # If the hand ended by fold-out before River, ShowDown() never ran—still render payouts
        if self.over and not self.winning_hands and self.ui:
            self.ui.render_showdown(self, [])
        if self.debug:
            PrintPotsDebug(self)
            pprint(self.winning_hands)
            pprint(
                [
                    (
                        p.name,
                        p.starting_stack,
                        p.stack.value,
                        (p.stack.value - p.starting_stack),
                    )
                    for p in self.players
                ]
            )


seats = [Player(*args, **kwargs) for args, kwargs in PLAYERS()]
dealer_idx = 0  # Starts on seat 0, then moves clockwise every hand (or use random.randrange(len(seats)) for a random Hand 1 button)
session_results = []
hand_num = 0

while True:
    hand_num += 1
    hand = Hand(
        debug=False,
        ui=cli_ui,
        players=seats,
        dealer_idx=dealer_idx,
        session_results=session_results,
    )
    try:
        hand.Run()
    except Exception:
        print(
            f"\n{RED}{BOLD}=== CRASH STATE (Hand {hand.id}, street={hand.street}) ==={RESET}"
        )
        print(f"  Board: {FormatCards(hand.comcards)}")
        PrintRecentHistory(hand.history, limit=20)
        PrintPotsDebug(hand)
        raise

    me = next((p for p in seats if not p.is_bot), None)
    if me is not None:
        session_results.append(
            {
                "hand": hand_num,
                "won": me.hand_winnings,
                "net": me.stack.value - me.starting_stack,
                "stack": me.stack.value,
            }
        )
    cli_ui.render_session(session_results)

    # Pick the next surviving dealer clockwise BEFORE removing busted players
    next_dealer = next(
        (
            seats[(dealer_idx + offset) % len(seats)]
            for offset in range(1, len(seats) + 1)
            if seats[(dealer_idx + offset) % len(seats)].stack.value > 0
        ),
        None,
    )

    seats = [p for p in seats if p.stack.value > 0]
    if me is None or me.stack.value <= 0:
        print("\nYou busted out! Session over.")
        break
    if len(seats) < 2:
        print("\nYou won the table! Session over.")
        break

    dealer_idx = seats.index(next_dealer)
    choice = input("\nPress Enter for next hand (or 'q' to quit): ").strip().lower()
    if choice == "q":
        break