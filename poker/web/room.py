import asyncio
import random
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from poker.core.bot import BOT_NAMES, PokerBot
from poker.core.controller import AsyncTableController
from poker.core.engine import InvalidActionError, Player, Table
from poker.core.utils import ValueContainer


DEFAULT_TABLES = [
    {
        "id": "main",
        "name": "Main Table",
        "small_blind": 10,
        "default_buy_in": 2000,
        "min_buy_in": 400,
        "max_buy_in": 6000,
        "max_seats": 6,
    },
    {
        "id": "turbo",
        "name": "Micro Stakes",
        "small_blind": 5,
        "default_buy_in": 1000,
        "min_buy_in": 200,
        "max_buy_in": 3000,
        "max_seats": 6,
    },
    {
        "id": "high",
        "name": "High Roller",
        "small_blind": 25,
        "default_buy_in": 5000,
        "min_buy_in": 1000,
        "max_buy_in": 15000,
        "max_seats": 6,
    },
]


@dataclass
class PlayerBankroll:
    """Tracks the human player's independent bankroll, stats, and ledger."""

    player_name: str = "Player0"
    starting_balance: int = 15000
    balance: int = 15000
    hands_played: int = 0
    hands_won: int = 0
    total_net: int = 0
    total_buy_ins: int = 0
    total_cash_outs: int = 0
    ledger: List[dict] = field(default_factory=list)
    equity_curve: List[dict] = field(default_factory=list)

    def __post_init__(self):
        if not self.equity_curve:
            self.equity_curve.append({"hand": 0, "net": 0, "equity": self.balance})

    def reset(self):
        self.balance = self.starting_balance
        self.hands_played = 0
        self.hands_won = 0
        self.total_net = 0
        self.total_buy_ins = 0
        self.total_cash_outs = 0
        self.ledger = []
        self.equity_curve = [{"hand": 0, "net": 0, "equity": self.balance}]

    def withdraw_buy_in(self, amount: int, table_id: str, table_name: str):
        if amount <= 0:
            raise InvalidActionError("Buy-in must be positive")
        if amount > self.balance:
            raise InvalidActionError(
                f"Insufficient bankroll (${self.balance} available, need ${amount})"
            )
        self.balance -= amount
        self.total_buy_ins += amount
        self.ledger.append(
            {
                "ts": round(time.time(), 2),
                "type": "buy_in",
                "table_id": table_id,
                "table_name": table_name,
                "amount": -amount,
                "balance": self.balance,
            }
        )
        self.ledger = self.ledger[-100:]

    def deposit_cash_out(self, amount: int, table_id: str, table_name: str):
        amount = max(0, int(amount))
        self.balance += amount
        self.total_cash_outs += amount
        self.ledger.append(
            {
                "ts": round(time.time(), 2),
                "type": "cash_out",
                "table_id": table_id,
                "table_name": table_name,
                "amount": amount,
                "balance": self.balance,
            }
        )
        self.ledger = self.ledger[-100:]

    def record_hand_result(
        self,
        table_id: str,
        table_name: str,
        hand_number: int,
        net: int,
        won: int,
        stack_after: int,
        chips_in_play_total: int,
    ):
        self.hands_played += 1
        if won > 0:
            self.hands_won += 1
        self.total_net += net
        self.ledger.append(
            {
                "ts": round(time.time(), 2),
                "type": "hand",
                "table_id": table_id,
                "table_name": table_name,
                "hand": hand_number,
                "net": net,
                "won": won,
                "stack": stack_after,
            }
        )
        self.ledger = self.ledger[-100:]
        self.equity_curve.append(
            {
                "hand": self.hands_played,
                "net": self.total_net,
                "equity": self.balance + chips_in_play_total,
            }
        )
        self.equity_curve = self.equity_curve[-200:]

    def to_dict(self, active_seats: List[dict]) -> dict:
        chips_in_play = sum(s["stack"] for s in active_seats)
        win_rate = (
            round((self.hands_won / self.hands_played) * 100, 1)
            if self.hands_played > 0
            else 0.0
        )
        return {
            "player_name": self.player_name,
            "balance": self.balance,
            "chips_in_play": chips_in_play,
            "total_equity": self.balance + chips_in_play,
            "hands_played": self.hands_played,
            "hands_won": self.hands_won,
            "win_rate": win_rate,
            "total_net": self.total_net,
            "total_buy_ins": self.total_buy_ins,
            "total_cash_outs": self.total_cash_outs,
            "active_seats": active_seats,
            "ledger": list(self.ledger),
            "equity_curve": list(self.equity_curve),
        }


class LiveTable:
    """
    An autonomous poker table populated with bots that runs continuously on its own.
    A human player can sit in (from their independent bankroll) and leave (cashing out
    back to their bankroll) at any time.
    """

    def __init__(
        self,
        config: dict,
        bankroll: PlayerBankroll,
        on_broadcast: Callable,
        bot_delay: Optional[Tuple[float, float]] = (1.2, 4.5),
        turn_timeout: Optional[float] = 60.0,
        between_hand_delay: float = 3.0,
        persist: bool = False,
        get_chips_in_play: Optional[Callable[[], int]] = None,
    ):
        self.id = config["id"]
        self.name = config["name"]
        self.small_blind = config["small_blind"]
        self.big_blind = self.small_blind * 2
        self.default_buy_in = config["default_buy_in"]
        self.min_buy_in = config["min_buy_in"]
        self.max_buy_in = config["max_buy_in"]
        self.max_seats = config.get("max_seats", 6)

        self.bankroll = bankroll
        self.on_broadcast = on_broadcast
        self.bot_delay = bot_delay
        self.between_hand_delay = between_hand_delay
        self.get_chips_in_play = get_chips_in_play or (lambda: 0)

        self._name_pool = list(BOT_NAMES)
        random.shuffle(self._name_pool)
        self._bot_counter = 0
        self.human_seated = False
        self.human_buy_in = 0
        self.pending_sit_in: Optional[int] = None  # queued buy_in for next hand
        self.pending_leave = False
        self._last_recorded_hand_id: Optional[str] = None
        self._auto_loop_task: Optional[asyncio.Task] = None
        self._running = False

        seats = [self._make_bot() for _ in range(self.max_seats)]
        self.table = Table(
            seats=seats,
            dealer_idx=0,
            small_blind=self.small_blind,
            persist=persist,
            clear_screen=False,
        )
        self.controller = AsyncTableController(self.table, turn_timeout=turn_timeout)
        self.controller.subscribe(self._on_engine_event)

    def _make_bot(self) -> Player:
        used = {p.name for p in getattr(self, "table", None).seats} if hasattr(self, "table") else set()
        bot_name = None
        for _ in range(len(self._name_pool)):
            candidate = self._name_pool[self._bot_counter % len(self._name_pool)]
            self._bot_counter += 1
            if candidate not in used:
                bot_name = candidate
                break
        if bot_name is None:
            self._bot_counter += 1
            bot_name = f"Guest{self._bot_counter}"
        stack = self.default_buy_in
        return Player(
            bot_name,
            ValueContainer(stack),
            agent=PokerBot(delay=self.bot_delay),
            is_bot=True,
        )

    def _find_human_seat(self) -> Optional[Player]:
        return next((p for p in self.table.seats if p.name == self.bankroll.player_name), None)

    def _find_human_in_hand(self) -> Optional[Player]:
        hand = self.table.current_hand
        if hand is None:
            return None
        all_p = list(hand.players) + list(hand.folded_players)
        return next((p for p in all_p if p.name == self.bankroll.player_name), None)

    def get_human_stack(self) -> int:
        if self.pending_sit_in is not None:
            return self.pending_sit_in
        seat = self._find_human_seat()
        if seat is not None:
            return seat.stack.value
        in_hand = self._find_human_in_hand()
        if in_hand is not None:
            return in_hand.stack.value
        return 0

    def is_human_turn(self) -> bool:
        hand = self.table.current_hand
        if hand is None or hand.phase != "WAITING_FOR_ACTION":
            return False
        actor = hand.current_actor
        return actor is not None and actor.name == self.bankroll.player_name

    def _prepare_seats_for_next_hand(self):
        """
        Called between hands while holding `controller.lock`:
        - Cash out human if they requested to leave or busted.
        - Rebuy busted bots / keep table full at `max_seats`.
        - Seat human if they have a pending buy-in.
        """
        # 1. Handle human leaving or busting
        human_seat = self._find_human_seat()
        if self.human_seated and (self.pending_leave or human_seat is None or human_seat.stack.value <= 0):
            cash_out_amt = human_seat.stack.value if human_seat is not None else 0
            if human_seat is not None:
                self.table.seats.remove(human_seat)
            self.bankroll.deposit_cash_out(cash_out_amt, self.id, self.name)
            self.human_seated = False
            self.human_buy_in = 0
            self.pending_leave = False

        # 2. Replenish busted or missing bots so the table always stays full
        for p in self.table.seats:
            if p.is_bot and p.stack.value < self.big_blind * 5:
                p.stack.value = self.default_buy_in

        while len(self.table.seats) < self.max_seats:
            self.table.seats.append(self._make_bot())

        # 3. Seat queued human player (replacing one bot to maintain `max_seats`)
        if self.pending_sit_in is not None and not self.human_seated:
            buy_in = self.pending_sit_in
            self.pending_sit_in = None
            bot_to_replace = next((p for p in self.table.seats if p.is_bot), None)
            human_player = Player(
                self.bankroll.player_name,
                ValueContainer(buy_in),
                agent=None,
                is_bot=False,
            )
            if bot_to_replace is not None:
                idx = self.table.seats.index(bot_to_replace)
                self.table.seats[idx] = human_player
            else:
                self.table.seats.insert(0, human_player)
            self.human_seated = True
            self.human_buy_in = buy_in

        # 4. Keep table playable forever
        self.table.dealer_idx = self.table.dealer_idx % len(self.table.seats)
        if self.table.status == "session_over":
            self.table.status = "between_hands"
            self.table.session_over_reason = None

    async def _on_engine_event(self, event: dict):
        # Record human hand stats once per completed hand
        if event.get("type") == "SESSION_UPDATED":
            hand = self.table.current_hand
            if hand is not None and hand.id != self._last_recorded_hand_id:
                me = self._find_human_in_hand()
                if me is not None:
                    self._last_recorded_hand_id = hand.id
                    net = me.stack.value - me.starting_stack
                    self.bankroll.record_hand_result(
                        table_id=self.id,
                        table_name=self.name,
                        hand_number=self.table.hand_number,
                        net=net,
                        won=me.hand_winnings,
                        stack_after=me.stack.value,
                        chips_in_play_total=self.get_chips_in_play(),
                    )
                    # If human busted or requested leave, immediately cash out now that hand is over
                    if self.pending_leave or me.stack.value <= 0:
                        async with self.controller.lock:
                            self._prepare_seats_for_next_hand()

        await self.on_broadcast(self.id, event)

    def start_autonomous_loop(self):
        if not self._running:
            self._running = True
            self._auto_loop_task = asyncio.create_task(self._run_loop())

    async def _run_loop(self):
        try:
            while self._running:
                should_deal = False
                async with self.controller.lock:
                    hand = self.table.current_hand
                    if hand is None or hand.phase == "HAND_OVER":
                        self._prepare_seats_for_next_hand()
                        should_deal = True

                if should_deal:
                    await self.controller.start_next_hand()

                # Wait until the current hand finishes
                while self._running:
                    hand = self.table.current_hand
                    if hand is None or hand.phase == "HAND_OVER":
                        break
                    await asyncio.sleep(0.15)

                if not self._running:
                    break

                # Pause briefly between hands so players/spectators can read showdown results
                if self.between_hand_delay > 0:
                    await asyncio.sleep(self.between_hand_delay)
        except asyncio.CancelledError:
            return

    async def sit_in(self, buy_in: Optional[int] = None):
        amount = self.default_buy_in if buy_in is None else int(buy_in)
        if amount < self.min_buy_in or amount > self.max_buy_in:
            raise InvalidActionError(
                f"Buy-in for {self.name} must be between ${self.min_buy_in} and ${self.max_buy_in}"
            )

        async with self.controller.lock:
            if self.human_seated or self.pending_sit_in is not None:
                raise InvalidActionError(f"Already seated at {self.name}")
            self.bankroll.withdraw_buy_in(amount, self.id, self.name)
            self.pending_sit_in = amount
            self.pending_leave = False

            hand = self.table.current_hand
            if hand is None or hand.phase == "HAND_OVER":
                self._prepare_seats_for_next_hand()

        await self.on_broadcast(self.id, {"type": "SEAT_UPDATED", "table_id": self.id})

    async def leave(self):
        async with self.controller.lock:
            # Cancel a queued sit-in before being dealt in
            if self.pending_sit_in is not None and not self.human_seated:
                refund = self.pending_sit_in
                self.pending_sit_in = None
                self.bankroll.deposit_cash_out(refund, self.id, self.name)
                await self.on_broadcast(
                    self.id, {"type": "SEAT_UPDATED", "table_id": self.id}
                )
                return

            if not self.human_seated:
                raise InvalidActionError(f"Not seated at {self.name}")

            hand = self.table.current_hand
            me_in_hand = self._find_human_in_hand()
            can_leave_now = (
                hand is None
                or hand.phase == "HAND_OVER"
                or me_in_hand is None
                or me_in_hand.curbet == "Fold"
            )

            if can_leave_now:
                self.pending_leave = True
                self._prepare_seats_for_next_hand()
            else:
                # Active in hand: mark to leave automatically once hand finishes
                self.pending_leave = True

        await self.on_broadcast(self.id, {"type": "SEAT_UPDATED", "table_id": self.id})

    async def submit_action(self, action: str, amount=None):
        return await self.controller.submit_action(
            self.bankroll.player_name, action, amount=amount
        )

    def get_state(self) -> dict:
        state = self.controller.get_state(viewer=self.bankroll.player_name)
        state["table_id"] = self.id
        state["table_name"] = self.name
        state["blinds"] = f"${self.small_blind}/${self.big_blind}"
        state["default_buy_in"] = self.default_buy_in
        state["min_buy_in"] = self.min_buy_in
        state["max_buy_in"] = self.max_buy_in
        state["human_seated"] = self.human_seated
        state["pending_sit_in"] = self.pending_sit_in
        state["pending_leave"] = self.pending_leave
        state["human_buy_in"] = self.human_buy_in
        return state

    def get_summary(self) -> dict:
        hand = self.table.current_hand
        return {
            "id": self.id,
            "name": self.name,
            "small_blind": self.small_blind,
            "big_blind": self.big_blind,
            "blinds": f"${self.small_blind}/${self.big_blind}",
            "hand_number": self.table.hand_number,
            "pot_total": hand.to_dict()["pot_total"] if hand is not None else 0,
            "human_seated": self.human_seated,
            "pending_sit_in": self.pending_sit_in is not None,
            "pending_leave": self.pending_leave,
            "human_stack": self.get_human_stack() if (self.human_seated or self.pending_sit_in is not None) else None,
            "is_human_turn": self.is_human_turn(),
            "default_buy_in": self.default_buy_in,
            "min_buy_in": self.min_buy_in,
            "max_buy_in": self.max_buy_in,
        }

    async def close(self):
        self._running = False
        if self._auto_loop_task is not None and not self._auto_loop_task.done():
            self._auto_loop_task.cancel()
            try:
                await self._auto_loop_task
            except asyncio.CancelledError:
                pass
        await self.controller.close()


class PokerRoom:
    """Manages multiple autonomous `LiveTable` instances and the player's bankroll."""

    def __init__(
        self,
        table_configs: Optional[List[dict]] = None,
        on_broadcast: Optional[Callable] = None,
        bot_delay: Optional[Tuple[float, float]] = (1.2, 4.5),
        turn_timeout: Optional[float] = 60.0,
        between_hand_delay: float = 3.0,
        starting_balance: int = 15000,
    ):
        self.bankroll = PlayerBankroll(
            player_name="Player0",
            starting_balance=starting_balance,
            balance=starting_balance,
        )
        self._on_broadcast = on_broadcast or self._noop_broadcast
        self.tables: Dict[str, LiveTable] = {}
        for cfg in table_configs or DEFAULT_TABLES:
            lt = LiveTable(
                config=cfg,
                bankroll=self.bankroll,
                on_broadcast=self._on_broadcast,
                bot_delay=bot_delay,
                turn_timeout=turn_timeout,
                between_hand_delay=between_hand_delay,
                persist=False,
                get_chips_in_play=self.total_chips_in_play,
            )
            self.tables[lt.id] = lt

    async def _noop_broadcast(self, _table_id: str, _event: dict):
        pass

    def set_broadcaster(self, callback: Callable):
        self._on_broadcast = callback
        for lt in self.tables.values():
            lt.on_broadcast = callback

    def start(self):
        for lt in self.tables.values():
            lt.start_autonomous_loop()

    async def close(self):
        for lt in self.tables.values():
            await lt.close()

    def get_table(self, table_id: str) -> LiveTable:
        if table_id not in self.tables:
            raise InvalidActionError(f"Unknown table: {table_id!r}")
        return self.tables[table_id]

    def total_chips_in_play(self) -> int:
        total = 0
        for lt in self.tables.values():
            if lt.human_seated or lt.pending_sit_in is not None:
                total += lt.get_human_stack()
        return total

    def active_seats_info(self) -> List[dict]:
        seats = []
        for lt in self.tables.values():
            if lt.human_seated or lt.pending_sit_in is not None:
                stack = lt.get_human_stack()
                buy_in = lt.human_buy_in if lt.human_seated else (lt.pending_sit_in or 0)
                seats.append(
                    {
                        "table_id": lt.id,
                        "table_name": lt.name,
                        "blinds": f"${lt.small_blind}/${lt.big_blind}",
                        "stack": stack,
                        "buy_in": buy_in,
                        "session_net": stack - buy_in,
                        "pending_sit_in": lt.pending_sit_in is not None,
                        "pending_leave": lt.pending_leave,
                        "is_human_turn": lt.is_human_turn(),
                    }
                )
        return seats

    def get_room_summary(self) -> dict:
        return {
            "viewer": self.bankroll.player_name,
            "tables": [lt.get_summary() for lt in self.tables.values()],
            "bankroll": self.bankroll.to_dict(self.active_seats_info()),
        }

    def get_all_table_states(self) -> Dict[str, dict]:
        return {tid: lt.get_state() for tid, lt in self.tables.items()}

    async def reset_bankroll(self):
        # Cash out from all tables first if seated, then reset wallet
        for lt in self.tables.values():
            async with lt.controller.lock:
                if lt.pending_sit_in is not None:
                    lt.pending_sit_in = None
                if lt.human_seated:
                    human_seat = lt._find_human_seat()
                    if human_seat is not None and (
                        lt.table.current_hand is None
                        or lt.table.current_hand.phase == "HAND_OVER"
                    ):
                        lt.table.seats.remove(human_seat)
                        lt.human_seated = False
                        lt.human_buy_in = 0
                        lt.pending_leave = False
                        lt._prepare_seats_for_next_hand()
                    else:
                        lt.pending_leave = True
        self.bankroll.reset()
