from collections import defaultdict, deque
from itertools import combinations
import random
import time
from uuid import uuid1

from phevaluator import evaluate_cards

from poker.core.events import EventBus, make_event
from poker.core.cards import Deck, HandRank, SortCardsByRank
from poker.core.utils import (
    GetCardsfromPrintCards,
    GetHandCards,
    GetTotalPotsValue,
    PersistHand,
    PotsWithValue,
    StreetIdxToStreet,
    TakeValue,
    TakeValueFromPot,
)
from poker.core.seats import (
    ActivePlayers,
    ActivePlayersWithHand,
    AllinPlayers,
    CleanPotStakes,
    FoldedPlayers,
    GetHandWithStrength,
    GetPlayerNames,
    GetPlayersInPot,
    PLAYERS,
    PopulatePositions,
)


class InvalidActionError(ValueError):
    """Raised when an out-of-turn, illegal, or out-of-range action is submitted."""


def MapStreet(idx):
    streets = {2: "PreFlop", 3: "Flop", 4: "Turn", 5: "River"}
    return streets[idx]


def PickRandomCards(deck, number):
    cards = random.sample(deck.contents, number)
    for card in cards:
        deck.RemoveCard(card)
    return SortCardsByRank(list(cards))


_SUIT_TO_ASCII = {"♠": "s", "♥": "h", "♦": "d", "♣": "c"}
_ALL_ASCII_CARDS = [
    f"{r}{s}" for r in "23456789TJQKA" for s in "shdc"
]


def _card_to_ascii(card) -> str:
    rank = "T" if str(card.rank) == "10" else str(card.rank)
    suit = _SUIT_TO_ASCII.get(str(card.suit), str(card.suit).lower())
    return f"{rank}{suit}"


def _compute_allin_equities(active_players, comcards) -> dict:
    """
    Compute live win/tie equity percentages (0.0–100.0) for all active players
    in an all-in runout: exact enumeration on Flop/Turn/River, 1500-sample MC on PreFlop.
    """
    valid = [p for p in active_players if p.cards and len(p.cards) == 2]
    if len(valid) < 2:
        return {}
    holes = [(_card_to_ascii(p.cards[0]), _card_to_ascii(p.cards[1])) for p in valid]
    board = [_card_to_ascii(c) for c in comcards]
    dead = set(board)
    for c1, c2 in holes:
        dead.add(c1)
        dead.add(c2)
    rem = [c for c in _ALL_ASCII_CARDS if c not in dead]
    n_players = len(valid)
    shares = [0.0] * n_players
    cards_needed = max(0, 5 - len(board))

    def eval_board(full_board):
        scores = [evaluate_cards(h[0], h[1], *full_board) for h in holes]
        best = min(scores)  # phevaluator: lower rank is stronger
        winners = [i for i, sc in enumerate(scores) if sc == best]
        share = 1.0 / len(winners)
        for i in winners:
            shares[i] += share

    total = 0
    if cards_needed == 0:
        eval_board(board[:5])
        total = 1
    elif cards_needed == 1:
        for r1 in rem:
            eval_board(board + [r1])
            total += 1
    elif cards_needed == 2:
        for r1, r2 in combinations(rem, 2):
            eval_board(board + [r1, r2])
            total += 1
    else:
        samples = 1500
        for _ in range(samples):
            drawn = random.sample(rem, cards_needed)
            eval_board(board + drawn)
            total += 1

    if total <= 0:
        return {}
    return {
        valid[i].name: round(100.0 * shares[i] / total, 1)
        for i in range(n_players)
    }


def _card_to_str(card):
    return f"{card.rank}{card.suit}" if hasattr(card, "rank") else str(card)


class Player(object):
    @property
    def stack(self):
        return self._stack

    @stack.setter
    def stack(self, stack):
        self._stack = stack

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
        self._stack = stack
        self.info = []
        self.starting_stack = stack.value
        self.hand_winnings = 0
        self.curbet = 0
        self._cards = None
        self.hand = None
        self.isdealer = False

    def GetHandRank(self, comcards=()):
        if not self._cards:
            self.hand = None
            return
        self.hand = HandRank([x for x in self._cards] + [x for x in comcards])

    @property
    def cards(self):
        return self._cards

    @cards.setter
    def cards(self, cards):
        self._cards = cards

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

    def GetMinRaise(self, hand):
        highest_bet = max(
            hand.curbet,
            max(
                (p.curbet for p in hand.players if isinstance(p.curbet, int)),
                default=0,
            ),
        )
        return highest_bet + hand.min_raise_delta

    def GenOptions(self, hand):
        options = ["Fold"]
        highest_bet = max(
            hand.curbet,
            max(
                (p.curbet for p in hand.players if isinstance(p.curbet, int)),
                default=0,
            ),
        )
        max_total_bet = self.curbet + self.stack.value
        acted_set = getattr(hand, "acted_this_street", set())
        can_reopen = self.name not in acted_set

        if highest_bet > self.curbet:
            if highest_bet < max_total_bet:
                options.append("Call")
            if can_reopen and self.GetMinRaise(hand) < max_total_bet:
                options.append("Raise")
            if can_reopen or max_total_bet <= highest_bet:
                options.append("AllIn")
        elif hand.street == 2 and self.curbet == hand.small_blind * 2:
            options.append("Check")
            if self.GetMinRaise(hand) < max_total_bet:
                options.append("Raise")
            options.append("AllIn")
        else:
            options.append("Check")
            if hand.minbet < self.stack.value:
                options.append("Bet")
            options.append("AllIn")

        return options

    def _bet(self, hand, minbet=0, betsize=0, is_blind=False):
        min_add = minbet - self.curbet
        actual_bet = TakeValue(self.stack, betsize)

        if is_blind:
            self.last_action = "AllIn" if self.stack.value == 0 and actual_bet > 0 else "Post"
        elif self.stack.value == 0 and actual_bet > 0:
            self.last_action = "AllIn"
        elif self.last_action == "Raise" and actual_bet == min_add:
            self.last_action = "MinRaise"

        self.curbet = self.curbet + actual_bet

        # Cap main/side pots at total hand commitment when player hits 0 chips
        if self.stack.value == 0 and self.starting_stack > 0:
            hand.pots[0].SetMax(self.starting_stack, hand.pots)

        hand.pots[0].Add(actual_bet, self.name, hand.pots)
        betsize_in_hand_history = str(actual_bet) if self.last_action != "Check" else ""
        hand.history.append(
            [
                StreetIdxToStreet(hand.street),
                self.name,
                self.last_action,
                betsize_in_hand_history,
                self.position,
            ]
        )
        if hasattr(hand, "history_timestamps"):
            hand.history_timestamps.append(round(time.time(), 3))
        return self.curbet, actual_bet

    def Raise(self, hand, betsize):
        self.last_action = "Raise"
        minbet = self.GetMinRaise(hand)
        return self._bet(hand, minbet=minbet, betsize=betsize)

    def Bet(self, hand, minbet, betsize):
        self.last_action = "Bet"
        return self._bet(hand, minbet=minbet, betsize=betsize)

    def Check(self, hand, minbet=0):
        self.last_action = "Check"
        return self._bet(hand, minbet=minbet, betsize=0)

    def AllIn(self, hand, minbet=0):
        self.last_action = "AllIn"
        return self._bet(hand, minbet=minbet, betsize=self.stack.value)

    def Call(self, hand, minbet):
        self.last_action = "Call"
        to_call = max(0, minbet - self.curbet)
        betsize = to_call if to_call <= self.stack.value else self.stack.value
        return self._bet(hand, minbet=minbet, betsize=betsize)

    def Fold(self, hand):
        self.last_action = "Fold"
        hand.history.append(
            [StreetIdxToStreet(hand.street), self.name, "Fold", self.position]
        )
        if hasattr(hand, "history_timestamps"):
            hand.history_timestamps.append(round(time.time(), 3))
        self.curbet = "Fold"
        return "Fold", 0

    def to_dict(self, reveal_cards=False, is_current=False):
        folded = self.curbet == "Fold"
        return {
            "name": self.name,
            "position": (self.position or "").strip(),
            "stack": self.stack.value,
            "starting_stack": self.starting_stack,
            "curbet": 0 if folded else self.curbet,
            "folded": folded,
            "all_in": (not folded) and self.stack.value == 0,
            "last_action": self.last_action,
            "is_bot": self.is_bot,
            "is_dealer": self.isdealer,
            "is_current": is_current,
            "hand_winnings": self.hand_winnings,
            "cards": (
                [_card_to_str(c) for c in self.cards]
                if (reveal_cards and self.cards)
                else None
            ),
            "hand_name": (
                self.hand["hand"] if (reveal_cards and self.hand) else None
            ),
        }


class StakesDict(defaultdict):
    def __missing__(self, key):
        from poker.core.utils import ValueContainer

        self[key] = value = ValueContainer(0)
        return value


class Pot(object):
    def __init__(self, MAX=float("inf")):
        self.players_stakes = StakesDict()
        self.MAX = MAX

    @property
    def value(self):
        return sum(x.value for x in self.players_stakes.values())

    def SetMax(self, MAX, pots):
        # Ignore non-positive caps so we never create a dead 0-cap side pot
        if MAX <= 0:
            return

        if self.MAX != float("inf"):
            if MAX == self.MAX:
                return
            if MAX > self.MAX:
                try:
                    next_pot = pots[pots.index(self) + 1]
                except IndexError:
                    pots.append(Pot())
                    next_pot = pots[pots.index(self) + 1]
                next_pot.SetMax(MAX - self.MAX, pots)
            else:
                new_pot_index = pots.index(self)
                pots.insert(new_pot_index, Pot(MAX=MAX))
                for player, potstake in pots[
                    new_pot_index + 1
                ].players_stakes.items():
                    pots[new_pot_index].players_stakes[player].value += TakeValue(
                        potstake, MAX
                    )
                CleanPotStakes(pots[new_pot_index + 1])
                self.MAX = self.MAX - MAX
        else:
            self.MAX = MAX
            excess_stakes = []
            for player, potstake in self.players_stakes.items():
                if potstake.value > MAX:
                    excess = potstake.value - MAX
                    potstake.value = MAX
                    excess_stakes.append((player, excess))
            if excess_stakes:
                next_index = pots.index(self) + 1
                if next_index >= len(pots):
                    pots.append(Pot())
                for player, excess in excess_stakes:
                    pots[next_index].Add(excess, player, pots)

    def Add(self, value, player, pots):
        if self.players_stakes[player].value + value <= self.MAX:
            self.players_stakes[player].value += value
        else:
            from poker.core.utils import ValueContainer

            bet = ValueContainer(value)
            player_max = self.MAX - self.players_stakes[player].value
            pot_max = TakeValue(bet, player_max)
            self.players_stakes[player].value += pot_max
            if bet.value > 0:
                next_index = pots.index(self) + 1
                if next_index >= len(pots):
                    pots.append(Pot())
                pots[next_index].Add(bet.value, player, pots)

    def to_dict(self):
        return {
            "value": self.value,
            "max": None if self.MAX == float("inf") else self.MAX,
            "stakes": {
                player: stake.value for player, stake in self.players_stakes.items()
            },
        }


class Hand(object):
    """Non-blocking, event-driven Texas Hold'em hand state machine."""

    def __setstate__(self, state):
        self.__dict__.update(state)
        self.__dict__.setdefault("rake_pct", 0.0)
        self.__dict__.setdefault("rake_cap", 0)
        self.__dict__.setdefault("rake_taken", 0)
        self.__dict__.setdefault("should_run_it_twice", None)
        self.__dict__.setdefault("run_it_twice", False)
        self.__dict__.setdefault("comcards_second", [])
        self.__dict__.setdefault("showdown_entries_second", [])

    def __init__(
        self,
        debug=False,
        show_cards=False,
        clear_screen=True,
        players=None,
        dealer_idx=None,
        session_results=None,
        small_blind=10,
        persist=True,
        event_bus=None,
        hand_number=None,
        paced_runout=False,
        rake_pct=0.0,
        rake_cap=0,
        should_run_it_twice=None,
    ):
        self.init = False
        self.persist = persist
        self.event_bus = event_bus
        self.hand_number = hand_number
        self.paced_runout = bool(paced_runout)
        self.rake_pct = max(0.0, float(rake_pct or 0.0))
        self.rake_cap = max(0, int(rake_cap or 0))
        self.rake_taken = 0
        self.should_run_it_twice = should_run_it_twice
        self.run_it_twice = False
        self.comcards_second = []
        self.showdown_entries_second = []
        self.session_results = session_results or []
        self.id = str(uuid1().hex)
        self.started_at = round(time.time(), 3)
        self.history = [["Hand Id:", self.id]]
        self.history_timestamps = [self.started_at]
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
        self.debug_board = ["J♥", "T♥", "9♦", "7♠", "T♠"] if debug else None
        self.small_blind = small_blind
        self.minbet = small_blind * 2
        self.curbet = 0
        self.min_raise_delta = 2 * self.small_blind
        self._comcards = []
        self.folded_players = []
        self.winning_hands = []
        self.showdown_entries = []
        self.voluntary_show_players = set()
        self.runout_equities = {}
        self.acted_this_street = set()
        self.bb_has_acted = False

        # State machine tracking
        self.phase = "INIT"  # "INIT" | "WAITING_FOR_ACTION" | "RUNOUT" | "HAND_OVER"
        self.current_player_idx = None

        if players is not None:
            for p in players:
                p.reset_for_hand()
            self.seat_order = [p.name for p in players]
            self.players = deque(players)
        else:
            self.seat_order = []
            self.players = deque(
                [Player(*args, **kwargs) for args, kwargs in PLAYERS()]
            )
        self.start_players_n = len(self.players)

        if dealer_idx is not None:
            self.first_dealer_idx = dealer_idx % len(self.players)
        else:
            self.first_dealer_idx = (
                random.randrange(len(self.players)) if not debug else 1
            )

        self.players[self.first_dealer_idx].isdealer = True
        # Rotate so dealer is at -3 (or -2 in heads-up, where Dealer is Small Blind)
        dealer_offset = 2 if len(self.players) == 2 else 3
        rotate = (len(self.players) - self.first_dealer_idx) - dealer_offset
        self.players.rotate(rotate)
        for idx, p in enumerate(self.players):
            p.index = idx
        self.players.rotate(2)
        for idx, p in enumerate(self.players):
            p.flop_index = idx
        self.players.rotate(-2)
        self.players = list(self.players)
        PopulatePositions(self.players)
        self.last_player_to_act = {}

        if self.debug:
            for card_str in self.debug_board or []:
                self._reserve_debug_card(card_str)
            for p in self.players:
                for card_str in p.debug_cards or []:
                    self._reserve_debug_card(card_str)

    def __getstate__(self):
        state = self.__dict__.copy()
        state["event_bus"] = None
        state["should_run_it_twice"] = None
        return state

    @property
    def comcards(self):
        return self._comcards

    @comcards.setter
    def comcards(self, cards):
        self._comcards = cards
        for p in self.players:
            p.GetHandRank(self._comcards)

    @property
    def current_actor(self):
        if self.phase != "WAITING_FOR_ACTION" or self.current_player_idx is None:
            return None
        return self.players[self.current_player_idx]

    def _emit(self, events, event_type, **payload):
        evt = make_event(event_type, hand_id=self.id, **payload)
        events.append(evt)
        if self.event_bus is not None:
            self.event_bus.emit(evt)
        return evt

    def _persist(self):
        if self.persist:
            PersistHand(self)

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
        remaining_slots = max(0, 5 - len(self.comcards))
        number = min(max(0, int(number)), remaining_slots)
        if number <= 0:
            return []
        new_cards = (
            PickRandomCards(self.deck, number)
            if not self.debug_board
            else GetCardsfromPrintCards(
                self.debug_board[len(self.comcards) : len(self.comcards) + number]
            )
        )
        self.comcards = [*self.comcards, *new_cards]
        return new_cards

    def DealCardsToPlayers(self):
        for p in self.players:
            p.cards = (
                GetCardsfromPrintCards(p.debug_cards)
                if (self.debug and p.debug_cards)
                else PickRandomCards(self.deck, 2)
            )
            p.GetHandRank(self.comcards)

    def NewStreet(self):
        if not self.street_complete:
            return False
        self.street_complete = False
        self.history.append(["New Street:", StreetIdxToStreet(self.street)])
        if hasattr(self, "history_timestamps"):
            self.history_timestamps.append(round(time.time(), 3))
        self.folded_players = self.folded_players + [
            p for p in self.players if p.curbet == "Fold"
        ]
        self.players = [p for p in self.players if p.curbet != "Fold"]
        for p in self.players:
            p.curbet = 0
            p.last_action = None
        self.minbet = self.small_blind * 2
        self.curbet = self.minbet if self.street == 2 else 0
        self.min_raise_delta = 2 * self.small_blind
        self.acted_this_street = set()
        self.bb_has_acted = False
        return True

    def PositionPlayersForFlop(self):
        if self.start_players_n > 2:
            self.players.sort(key=lambda p: p.flop_index)
        else:
            self.players[0], self.players[1] = self.players[1], self.players[0]

    def StreetBettingOver(self, idx):
        if self.street == 2:  # PreFlop
            betting = list(
                set(self.players)
                - set(FoldedPlayers(self.players))
                - set(AllinPlayers(self.players))
            )
            bb_player = self.players[-1]
            bb_has_option = (
                not getattr(self, "bb_has_acted", False)
                and bb_player in betting
                and self.curbet == self.small_blind * 2
                and bb_player.curbet == self.small_blind * 2
            )
            if all(p.curbet == self.curbet for p in betting) and not bb_has_option:
                return True
        else:  # Postflop
            betting = list(
                set(self.players)
                - set(FoldedPlayers(self.players))
                - set(AllinPlayers(self.players))
            )
            if (
                all(p.curbet == self.curbet for p in betting) and self.curbet != 0
            ) or (
                all(
                    p.curbet == 0
                    for p in [p for p in self.players if isinstance(p.curbet, int)]
                )
                and idx == len(self.players) - 1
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
            self.betting = False if betting_players[0].curbet >= self.curbet else True
        else:
            self.betting = False

        if not self.over and not self.betting and len(active_players) == 1:
            self.over = True
            self._apply_rake()
            winning_player = next(p for p in self.players if p.curbet != "Fold")
            for pot in self.pots:
                value_taken = TakeValueFromPot(pot, 1)
                winning_player.stack.value += value_taken
                winning_player.hand_winnings += value_taken

        return not self.betting

    def _apply_rake(self):
        """Deduct cash-table rake (No Flop, No Drop) from pots before paying winners."""
        if self.rake_taken > 0 or self.rake_pct <= 0 or len(self.comcards) == 0:
            return 0
        total_pot = sum(pot.value for pot in self.pots)
        if total_pot <= 0:
            return 0
        target = int(total_pot * (self.rake_pct / 100.0))
        if self.rake_cap > 0:
            target = min(target, int(self.rake_cap))
        target = min(target, total_pot)
        if target <= 0:
            return 0
        remaining = target
        taken = 0
        for pot in self.pots:
            if remaining <= 0:
                break
            for stake in pot.players_stakes.values():
                if remaining <= 0:
                    break
                chunk = TakeValue(stake, remaining)
                taken += chunk
                remaining -= chunk
        self.rake_taken = taken
        return taken

    def SkipBettingTurn(self, player):
        return player.curbet == "Fold" or player.stack.value == 0

    def _maybe_enable_run_it_twice(self):
        if self.run_it_twice or self.over or self.should_run_it_twice is None:
            return
        if len(self.comcards) >= 5:
            return
        active = ActivePlayers(self.players)
        if len(active) < 2:
            return
        if bool(self.should_run_it_twice(active)):
            self.run_it_twice = True
            self.comcards_second = list(self.comcards)

    def _deal_second_board_cards(self, count):
        if not self.run_it_twice or count <= 0:
            return []
        dealt = []
        for _ in range(count):
            if not self.deck.contents:
                break
            c = random.choice(self.deck.contents)
            self.deck.RemoveCard(c)
            self.comcards_second.append(c)
            dealt.append(c)
        return dealt

    def _close_street(self, events):
        if self.HandBettingOver():
            if self.over:
                cards_to_deal = 0
            else:
                self._maybe_enable_run_it_twice()
                if self.paced_runout:
                    # Defer remaining board cards to step_runout() so each street deals with visible pacing
                    cards_to_deal = 0
                else:
                    cards_to_deal = 5 - len(self.comcards)
        elif self.street < 5:
            cards_to_deal = 3 if self.street == 2 else 1
        else:
            cards_to_deal = 0

        new_cards = []
        if cards_to_deal > 0:
            new_cards = self.DealOntable(cards_to_deal)
            if self.run_it_twice:
                self._deal_second_board_cards(cards_to_deal)

        if self.street == 2:
            self.PositionPlayersForFlop()

        self.street_complete = True
        self.street += 1
        self._persist()

        if new_cards:
            street_label = (
                StreetIdxToStreet(min(self.street, 5))
                if len(self.comcards) <= 5
                else "River"
            )
            self._emit(
                events,
                "STREET_DEALT",
                street=street_label,
                new_cards=[_card_to_str(c) for c in new_cards],
                board=[_card_to_str(c) for c in self.comcards],
                pots=[pot.to_dict() for pot in self.pots],
            )

    def _update_runout_equities(self):
        active = ActivePlayers(self.players)
        self.runout_equities = _compute_allin_equities(active, self.comcards)

    def _award_pots_for_board(self, active_players, board_cards, pot_slices):
        """Evaluate active players against `board_cards` and award each `(eligible_set, amount)` slice."""
        for p in active_players:
            p.GetHandRank(board_cards)
        ranked_unique_hands = sorted(
            list({p.hand["strength"] for p in active_players}), reverse=True
        )
        entries = [(p, p.hand["hand"], GetHandCards(p.hand)) for p in active_players]
        for eligible, total_amt in pot_slices:
            rem = int(total_amt)
            if rem <= 0:
                continue
            for hand_strength in ranked_unique_hands:
                winners = [
                    p
                    for p in ActivePlayersWithHand(active_players, hand_strength)
                    if p.name in eligible
                ]
                if not winners:
                    continue
                share = len(winners)
                for idx, player in enumerate(winners):
                    chunk = (rem + (share - idx) - 1) // (share - idx)
                    player.stack.value += chunk
                    player.hand_winnings += chunk
                    rem -= chunk
                break
        return entries

    def _run_showdown(self, events):
        self._apply_rake()
        active_players = ActivePlayers(self.players)
        self.runout_equities = _compute_allin_equities(active_players, self.comcards)

        if self.run_it_twice and len(self.comcards_second) == 5:
            slices_1 = []
            slices_2 = []
            for pot in self.pots:
                val = pot.value
                if val <= 0:
                    continue
                eligible = set(pot.players_stakes.keys())
                half1 = (val + 1) // 2
                half2 = val - half1
                slices_1.append((eligible, half1))
                slices_2.append((eligible, half2))
                pot.players_stakes.clear()
            self.showdown_entries = self._award_pots_for_board(
                active_players, self.comcards, slices_1
            )
            self.showdown_entries_second = self._award_pots_for_board(
                active_players, self.comcards_second, slices_2
            )
            self._emit(
                events,
                "SHOWDOWN",
                run_it_twice=True,
                board=[_card_to_str(c) for c in self.comcards],
                board_second=[_card_to_str(c) for c in self.comcards_second],
                entries=[
                    {
                        "player": p.name,
                        "cards": [_card_to_str(c) for c in p.cards],
                        "hand_name": rank_name,
                        "best_five": list(best_five),
                    }
                    for p, rank_name, best_five in self.showdown_entries
                ],
                entries_second=[
                    {
                        "player": p.name,
                        "cards": [_card_to_str(c) for c in p.cards],
                        "hand_name": rank_name,
                        "best_five": list(best_five),
                    }
                    for p, rank_name, best_five in self.showdown_entries_second
                ],
                winning_hands=self.winning_hands,
            )
            return

        ranked_unique_hands = sorted(
            list({p.hand["strength"] for p in active_players}), reverse=True
        )
        for hand_strength in ranked_unique_hands:
            hand_value = 0
            players_with_hand = ActivePlayersWithHand(active_players, hand_strength)
            for pot in self.pots:
                hand_players_in_pot = GetPlayersInPot(players_with_hand, pot)
                share = len(hand_players_in_pot)
                for player in hand_players_in_pot:
                    value_taken = TakeValueFromPot(pot, share)
                    player.stack.value += value_taken
                    player.hand_winnings += value_taken
                    hand_value += value_taken
                    share -= 1
            self.winning_hands += [
                GetHandCards(GetHandWithStrength(hand_strength, active_players)),
                GetPlayerNames(players_with_hand),
                hand_value,
                [(p.name, p.hand_winnings) for p in players_with_hand],
            ]
            if not len(PotsWithValue(self.pots)):
                break

        self.showdown_entries = [
            (p, p.hand["hand"], GetHandCards(p.hand)) for p in active_players
        ]
        self._emit(
            events,
            "SHOWDOWN",
            board=[_card_to_str(c) for c in self.comcards],
            entries=[
                {
                    "player": p.name,
                    "cards": [_card_to_str(c) for c in p.cards],
                    "hand_name": rank_name,
                    "best_five": list(best_five),
                }
                for p, rank_name, best_five in self.showdown_entries
            ],
            winning_hands=self.winning_hands,
        )

    def _maybe_bot_voluntary_show(self, winner):
        """Allow a bot that wins by fold-out to occasionally show a bluff or strong hand."""
        if not winner or not winner.is_bot or not winner.cards:
            return
        # Only consider showing if the bot actively bet/raised (not a passive BB walk)
        bot_aggressions = [
            row
            for row in self.history
            if len(row) >= 3
            and row[1] == winner.name
            and row[2] in ("Bet", "Raise", "MinRaise", "AllIn")
        ]
        if not bot_aggressions:
            return

        prob = 0.10
        if len(self.comcards) >= 3:
            try:
                winner.GetHandRank(self.comcards)
                hand_name = (
                    winner.hand.get("hand", "")
                    if isinstance(winner.hand, dict)
                    else ""
                )
            except Exception:
                hand_name = ""
            # Bluff (High Card on board) -> bots love flashing a bluff more often (~35%)
            if hand_name in ("", "High Card"):
                prob = 0.35
            # Pair -> modest chance (~10%)
            elif hand_name == "Pair":
                prob = 0.10
            # Monster (Two Pair or better) -> occasionally flash the goods (~20%)
            else:
                prob = 0.20
        else:
            # Preflop fold-out: higher chance to show a 3-bet+ bluff or pocket monsters
            ranks = {c.rank for c in winner.cards}
            is_pair = len(ranks) == 1
            high_ranks = {"A", "K", "Q", "J"}
            is_monster = is_pair and bool(ranks & high_ranks)
            is_bluff_like = (not is_pair) and not (ranks & high_ranks)
            if is_bluff_like and len(bot_aggressions) >= 2:
                prob = 0.35
            elif is_bluff_like:
                prob = 0.22
            elif is_monster:
                prob = 0.18

        if random.random() < prob:
            self.voluntary_show_players.add(winner.name)

    def _finish_hand(self, events, reason):
        self.phase = "HAND_OVER"
        self.current_player_idx = None
        self.complete = True
        all_players = list(self.players) + list(self.folded_players)
        if reason == "fold_out":
            winners = [p for p in all_players if p.hand_winnings > 0]
            if len(winners) == 1:
                self._maybe_bot_voluntary_show(winners[0])
        payouts = [
            {
                "player": p.name,
                "amount": p.hand_winnings,
                "stack": p.stack.value,
            }
            for p in all_players
            if p.hand_winnings > 0
        ]
        self._persist()
        self._emit(
            events,
            "HAND_ENDED",
            reason=reason,
            board=[_card_to_str(c) for c in self.comcards],
            payouts=payouts,
            rake=self.rake_taken,
        )

    def _advance_after_street_close(self, events):
        if self.over:
            self._finish_hand(events, reason="fold_out")
            return
        if not self.betting:
            if self.paced_runout and len(self.comcards) < 5:
                self.phase = "RUNOUT"
                self.current_player_idx = None
                self._update_runout_equities()
                self._persist()
                return
            self._run_showdown(events)
            self._finish_hand(events, reason="showdown")
            return
        if self.street > 5:
            self._run_showdown(events)
            self._finish_hand(events, reason="showdown")
            return
        self.NewStreet()
        self._advance_to_next_actor(events, start_idx=0)

    def step_runout(self):
        """Deal the next single street during a paced all-in runout, or resolve showdown once 5 board cards are dealt."""
        if self.phase != "RUNOUT":
            return []
        events = []
        if len(self.comcards) < 5:
            cards_to_deal = 3 if len(self.comcards) == 0 else 1
            self.street_complete = True
            self.NewStreet()
            new_cards = self.DealOntable(cards_to_deal)
            if self.run_it_twice:
                self._deal_second_board_cards(cards_to_deal)
            self.street += 1
            self._update_runout_equities()
            self._persist()
            street_label = {3: "Flop", 4: "Turn", 5: "River"}.get(
                len(self.comcards), "River"
            )
            self._emit(
                events,
                "STREET_DEALT",
                street=street_label,
                new_cards=[_card_to_str(c) for c in new_cards],
                board=[_card_to_str(c) for c in self.comcards],
                pots=[pot.to_dict() for pot in self.pots],
            )
            return events

        self._run_showdown(events)
        self._finish_hand(events, reason="showdown")
        return events

    def _advance_to_next_actor(self, events, start_idx):
        n = len(self.players)
        if n == 0:
            self._finish_hand(events, reason="fold_out")
            return

        for offset in range(n):
            idx = (start_idx + offset) % n
            if self.HandBettingOver():
                self._close_street(events)
                self._advance_after_street_close(events)
                return

            player = self.players[idx]
            if self.SkipBettingTurn(player):
                if self.StreetBettingOver(idx):
                    self._close_street(events)
                    self._advance_after_street_close(events)
                    return
                continue

            self.current_player_idx = idx
            self.phase = "WAITING_FOR_ACTION"
            ctx = self.get_turn_context()
            self._emit(
                events,
                "TURN_STARTED",
                street=StreetIdxToStreet(self.street),
                player=player.name,
                is_bot=player.is_bot,
                options=ctx["options"],
                prev_highest=ctx["prev_highest"],
                to_call=ctx["to_call"],
                min_bet=ctx["min_bet"],
                min_raise_add=ctx["min_raise_add"],
                max_bet_add=ctx["max_bet_add"],
                pot_total=ctx["pot_total"],
            )
            return

        # All players skipped (e.g. everyone all-in) -> close street
        self._close_street(events)
        self._advance_after_street_close(events)

    def start(self):
        """Start the hand: deal cards, post blinds, and advance to the first actor."""
        if self.phase != "INIT":
            raise InvalidActionError(f"Hand already started (phase={self.phase})")

        events = []
        if not self.init:
            self.DealCardsToPlayers()
            self.init = True
            self._persist()

        self.NewStreet()
        self._emit(
            events,
            "HAND_STARTED",
            hand_number=self.hand_number,
            street=StreetIdxToStreet(self.street),
            dealer_idx=self.first_dealer_idx,
            players=[p.name for p in self.players],
        )

        # Post small blind and big blind if not resuming mid-preflop
        if not self.last_player_to_act:
            sb_player = self.players[-2]
            bb_player = self.players[-1]
            sb_bet, sb_actual = sb_player._bet(
                self, betsize=self.small_blind, is_blind=True
            )
            bb_bet, bb_actual = bb_player._bet(
                self, betsize=self.small_blind * 2, is_blind=True
            )
            full_bb = self.small_blind * 2
            self.curbet = max(full_bb, sb_bet, bb_bet)
            self.minbet = self.curbet
            self.last_player_to_act = {
                "index": self.start_players_n - 1,
                "street": self.street,
            }
            self._emit(
                events,
                "BLINDS_POSTED",
                posts=[
                    {
                        "player": sb_player.name,
                        "amount": sb_actual,
                        "position": (sb_player.position or "").strip(),
                    },
                    {
                        "player": bb_player.name,
                        "amount": bb_actual,
                        "position": (bb_player.position or "").strip(),
                    },
                ],
                pot_total=GetTotalPotsValue(self.pots),
            )
            self._persist()

        start_idx = (self.last_player_to_act["index"] + 1) % len(self.players)
        self._advance_to_next_actor(events, start_idx=start_idx)
        return events

    def get_turn_context(self):
        """Return legal options and bet bounds for the current actor."""
        if self.phase != "WAITING_FOR_ACTION" or self.current_player_idx is None:
            return None
        player = self.players[self.current_player_idx]
        options = player.GenOptions(self)
        prev_highest = max(
            self.curbet,
            max(
                (pl.curbet for pl in self.players if isinstance(pl.curbet, int)),
                default=0,
            ),
        )
        to_call = min(max(0, prev_highest - player.curbet), player.stack.value)
        min_bet = max(1, self.minbet - player.curbet)
        min_raise_add = max(1, player.GetMinRaise(self) - player.curbet)
        return {
            "player": player.name,
            "is_bot": player.is_bot,
            "options": options,
            "prev_highest": prev_highest,
            "to_call": to_call,
            "min_bet": min_bet,
            "min_raise_add": min_raise_add,
            "max_bet_add": player.stack.value,
            "pot_total": GetTotalPotsValue(self.pots),
        }

    def apply_action(self, player_name, action, amount=None):
        """
        Apply a single player's action without blocking and return emitted events.
        For 'Bet' and 'Raise', `amount` is the additional chips to put in.
        """
        if self.phase != "WAITING_FOR_ACTION" or self.current_player_idx is None:
            raise InvalidActionError(f"Hand is not waiting for action (phase={self.phase})")

        idx = self.current_player_idx
        player = self.players[idx]
        if player.name != player_name:
            raise InvalidActionError(
                f"It is {player.name}'s turn, not {player_name}'s"
            )

        ctx = self.get_turn_context()
        if action not in ctx["options"]:
            raise InvalidActionError(
                f"Illegal action {action!r} for {player.name}; legal options: {ctx['options']}"
            )

        if action in ("Bet", "Raise"):
            if isinstance(amount, bool) or not isinstance(amount, int):
                raise InvalidActionError(
                    f"Action {action!r} requires an integer amount, got {amount!r}"
                )
            min_add = ctx["min_bet"] if action == "Bet" else ctx["min_raise_add"]
            max_add = ctx["max_bet_add"]
            if amount < min_add or amount > max_add:
                raise InvalidActionError(
                    f"{action} amount {amount} out of legal range [{min_add}, {max_add}]"
                )

        prev_highest = ctx["prev_highest"]
        if action == "Bet":
            bet, actual_bet = player.Bet(self, minbet=self.minbet, betsize=amount)
        elif action == "Raise":
            bet, actual_bet = player.Raise(self, betsize=amount)
        elif action == "Call":
            bet, actual_bet = player.Call(self, minbet=self.minbet)
        elif action == "Check":
            bet, actual_bet = player.Check(self, minbet=self.minbet)
        elif action == "AllIn":
            bet, actual_bet = player.AllIn(self, minbet=self.minbet)
        elif action == "Fold":
            bet, actual_bet = player.Fold(self)
        else:
            raise InvalidActionError(f"Unknown action: {action!r}")

        if not hasattr(self, "acted_this_street"):
            self.acted_this_street = set()
        if self.street == 2 and idx == len(self.players) - 1:
            self.bb_has_acted = True

        if player.curbet != "Fold" and bet > prev_highest:
            raise_delta = bet - prev_highest
            is_full_raise = (prev_highest == 0 and bet >= self.minbet) or (
                raise_delta >= self.min_raise_delta
            )
            if raise_delta > self.min_raise_delta:
                self.min_raise_delta = raise_delta
            self.curbet = bet
            self.minbet = bet
            if is_full_raise:
                self.acted_this_street = {player.name}
            else:
                self.acted_this_street.add(player.name)
        else:
            self.acted_this_street.add(player.name)

        self.last_player_to_act = {"index": idx, "street": self.street}
        self._persist()

        events = []
        self._emit(
            events,
            "PLAYER_ACTED",
            street=StreetIdxToStreet(self.street),
            player=player.name,
            action=player.last_action,
            amount=actual_bet,
            curbet=0 if player.curbet == "Fold" else player.curbet,
            stack=player.stack.value,
            position=(player.position or "").strip(),
            pot_total=GetTotalPotsValue(self.pots),
        )

        if self.HandBettingOver() or self.StreetBettingOver(idx):
            self._close_street(events)
            self._advance_after_street_close(events)
        else:
            self._advance_to_next_actor(events, start_idx=(idx + 1) % len(self.players))

        return events

    def to_dict(self, viewer=None, reveal_all=False):
        """
        Return a JSON-serializable snapshot of the hand.
        Masks opponents' hole cards unless `viewer` matches the player,
        `show_cards` / `reveal_all` is enabled, or the hand ended at showdown.
        """
        is_showdown = self.phase in ("HAND_OVER", "RUNOUT") and not self.over
        current = self.current_actor
        all_players = list(self.players) + list(self.folded_players)

        voluntary_show = getattr(self, "voluntary_show_players", set())
        players_data = []
        for p in all_players:
            reveal = (
                reveal_all
                or self.show_cards
                or (viewer is not None and p.name == viewer)
                or (is_showdown and p.curbet != "Fold")
                or (self.phase == "HAND_OVER" and p.name in voluntary_show)
            )
            players_data.append(
                p.to_dict(reveal_cards=reveal, is_current=(p is current))
            )

        if self.phase == "RUNOUT":
            street_name = {0: "PreFlop", 3: "Flop", 4: "Turn", 5: "River"}.get(
                len(self.comcards), StreetIdxToStreet(min(self.street, 5))
            )
        else:
            street_name = StreetIdxToStreet(min(self.street, 5))

        return {
            "hand_id": self.id,
            "hand_number": self.hand_number,
            "phase": self.phase,
            "street": street_name,
            "board": [_card_to_str(c) for c in self.comcards],
            "run_it_twice": bool(getattr(self, "run_it_twice", False)),
            "board_second": [_card_to_str(c) for c in getattr(self, "comcards_second", [])] if getattr(self, "run_it_twice", False) else [],
            "pots": [pot.to_dict() for pot in self.pots],
            "pot_total": GetTotalPotsValue(self.pots),
            "rake": int(getattr(self, "rake_taken", 0) or 0),
            "small_blind": self.small_blind,
            "curbet": self.curbet,
            "minbet": self.minbet,
            "players": players_data,
            "seat_order": list(getattr(self, "seat_order", [])),
            "runout_equities": dict(getattr(self, "runout_equities", {})),
            "turn": self.get_turn_context(),
            "history": [list(entry) for entry in self.history],
            "showdown": [
                {
                    "player": p.name,
                    "cards": [_card_to_str(c) for c in p.cards],
                    "hand_name": rank_name,
                    "best_five": list(best_five),
                }
                for p, rank_name, best_five in self.showdown_entries
            ],
            "showdown_second": [
                {
                    "player": p.name,
                    "cards": [_card_to_str(c) for c in p.cards],
                    "hand_name": rank_name,
                    "best_five": list(best_five),
                }
                for p, rank_name, best_five in getattr(self, "showdown_entries_second", [])
            ],
            "voluntary_show_players": sorted(voluntary_show),
            "over": self.over,
            "complete": self.complete,
        }


class Table(object):
    """Manages multi-hand session state, seating, dealer rotation, and events."""

    def __init__(
        self,
        seats=None,
        dealer_idx=0,
        small_blind=10,
        event_bus=None,
        persist=True,
        debug=False,
        show_cards=False,
        clear_screen=True,
        paced_runout=False,
        rake_pct=0.0,
        rake_cap=0,
        should_run_it_twice=None,
    ):
        self.seats = (
            list(seats)
            if seats is not None
            else [Player(*args, **kwargs) for args, kwargs in PLAYERS()]
        )
        self.dealer_idx = dealer_idx % len(self.seats) if self.seats else 0
        self.small_blind = small_blind
        self.event_bus = event_bus if event_bus is not None else EventBus()
        self.persist = persist
        self.debug = debug
        self.show_cards = show_cards
        self.clear_screen = clear_screen
        self.paced_runout = bool(paced_runout)
        self.rake_pct = max(0.0, float(rake_pct or 0.0))
        self.rake_cap = max(0, int(rake_cap or 0))
        self.should_run_it_twice = should_run_it_twice

        self.hand_number = 0
        self.session_results = []
        self.current_hand = None
        self.status = "idle"  # "idle" | "in_hand" | "between_hands" | "session_over"
        self.session_over_reason = None

    def _human_player(self):
        return next((p for p in self.seats if not p.is_bot), None)

    def start_next_hand(self):
        if self.status == "session_over":
            raise InvalidActionError(
                f"Session is over ({self.session_over_reason})"
            )
        if self.current_hand is not None and self.current_hand.phase != "HAND_OVER":
            raise InvalidActionError("Current hand is still in progress")
        if len(self.seats) < 2:
            self.status = "session_over"
            self.session_over_reason = "not_enough_players"
            raise InvalidActionError("At least 2 players are required to start a hand")

        self.hand_number += 1
        self.status = "in_hand"
        self.current_hand = Hand(
            debug=self.debug,
            show_cards=self.show_cards,
            clear_screen=self.clear_screen,
            players=self.seats,
            dealer_idx=self.dealer_idx,
            session_results=self.session_results,
            small_blind=self.small_blind,
            persist=self.persist,
            event_bus=self.event_bus,
            hand_number=self.hand_number,
            paced_runout=self.paced_runout,
            rake_pct=self.rake_pct,
            rake_cap=self.rake_cap,
            should_run_it_twice=self.should_run_it_twice,
        )
        events = self.current_hand.start()
        if self.current_hand.phase == "HAND_OVER":
            events.extend(self._finalize_hand())
        return events

    def submit_action(self, player_name, action, amount=None):
        if self.current_hand is None:
            raise InvalidActionError("No active hand")
        events = self.current_hand.apply_action(player_name, action, amount=amount)
        if self.current_hand.phase == "HAND_OVER":
            events.extend(self._finalize_hand())
        return events

    def step_runout(self):
        if self.current_hand is None or self.current_hand.phase != "RUNOUT":
            return []
        events = self.current_hand.step_runout()
        if self.current_hand.phase == "HAND_OVER":
            events.extend(self._finalize_hand())
        return events

    def _finalize_hand(self):
        me = self._human_player()
        if me is not None:
            self.session_results.append(
                {
                    "hand": self.hand_number,
                    "won": me.hand_winnings,
                    "net": me.stack.value - me.starting_stack,
                    "stack": me.stack.value,
                }
            )

        # Pick next surviving dealer clockwise BEFORE removing busted players
        next_dealer = next(
            (
                self.seats[(self.dealer_idx + offset) % len(self.seats)]
                for offset in range(1, len(self.seats) + 1)
                if self.seats[(self.dealer_idx + offset) % len(self.seats)].stack.value > 0
            ),
            None,
        )

        self.seats = [p for p in self.seats if p.stack.value > 0]

        if me is not None and me.stack.value <= 0:
            self.status = "session_over"
            self.session_over_reason = "busted"
        elif len(self.seats) < 2:
            self.status = "session_over"
            self.session_over_reason = "won_table"
        else:
            self.status = "between_hands"
            self.dealer_idx = self.seats.index(next_dealer)

        evt = make_event(
            "SESSION_UPDATED",
            hand_id=self.current_hand.id if self.current_hand else None,
            hand_number=self.hand_number,
            session_results=list(self.session_results),
            status=self.status,
            reason=self.session_over_reason,
            remaining_players=[p.name for p in self.seats],
        )
        self.event_bus.emit(evt)
        return [evt]

    def get_state(self, viewer=None, reveal_all=False):
        return {
            "status": self.status,
            "session_over_reason": self.session_over_reason,
            "hand_number": self.hand_number,
            "dealer_idx": self.dealer_idx,
            "small_blind": self.small_blind,
            "session_results": list(self.session_results),
            "seats": [
                p.to_dict(
                    reveal_cards=(reveal_all or viewer == p.name or self.show_cards)
                )
                for p in self.seats
            ],
            "hand": (
                self.current_hand.to_dict(viewer=viewer, reveal_all=reveal_all)
                if self.current_hand is not None
                else None
            ),
        }
