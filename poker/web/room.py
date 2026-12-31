import asyncio
import random
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Set, Tuple

from poker.core.bot import BOT_NAMES, PokerBot
from poker.core.controller import AsyncTableController
from poker.core.engine import InvalidActionError, Player, Table
from poker.core.utils import ValueContainer
from poker.web.auth import AuthManager, UserAccount
from poker.web.persistence import StateStore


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
    """Tracks a single human user's independent bankroll, stats, and ledger."""

    player_name: str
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

    def set_balance_admin(self, new_balance: int, chips_in_play_total: int = 0):
        if isinstance(new_balance, bool) or not isinstance(new_balance, int) or new_balance < 0:
            raise InvalidActionError("Bankroll must be a non-negative integer")
        delta = new_balance - self.balance
        self.balance = new_balance
        self.ledger.append(
            {
                "ts": round(time.time(), 2),
                "type": "admin_adjust",
                "table_id": None,
                "table_name": "Admin Adjustment",
                "amount": delta,
                "balance": self.balance,
            }
        )
        self.ledger = self.ledger[-100:]
        if self.equity_curve:
            self.equity_curve[-1]["equity"] = self.balance + chips_in_play_total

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
    One or more authenticated human users (including admins) can sit in from their
    independent bankrolls and cash out at any time.
    """

    def __init__(
        self,
        config: dict,
        get_bankroll: Callable[[str], PlayerBankroll],
        on_broadcast: Callable,
        bot_delay: Optional[Tuple[float, float]] = (1.2, 4.5),
        turn_timeout: Optional[float] = 60.0,
        between_hand_delay: float = 3.0,
        persist: bool = False,
        get_user_chips_in_play: Optional[Callable[[str], int]] = None,
    ):
        self.id = config["id"]
        self.name = config["name"]
        self.small_blind = config["small_blind"]
        self.big_blind = self.small_blind * 2
        self.default_buy_in = config["default_buy_in"]
        self.min_buy_in = config["min_buy_in"]
        self.max_buy_in = config["max_buy_in"]
        self.max_seats = config.get("max_seats", 6)

        self.get_bankroll = get_bankroll
        self.on_broadcast = on_broadcast
        self.bot_delay = bot_delay
        self.between_hand_delay = between_hand_delay
        self.get_user_chips_in_play = get_user_chips_in_play or (lambda _u: 0)

        self._name_pool = list(BOT_NAMES)
        random.shuffle(self._name_pool)
        self._bot_counter = 0

        # Multi-user human seat tracking
        self.human_seats: Dict[str, dict] = {}  # username -> {buy_in, pending_leave}
        self.pending_sit_ins: Dict[str, int] = {}  # username -> buy_in
        self._last_recorded_hand_id: Optional[str] = None
        self._auto_loop_task: Optional[asyncio.Task] = None
        self._running = False
        self.paused = False
        self.pause_reason: Optional[str] = None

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
        used = (
            {p.name for p in self.table.seats}
            if hasattr(self, "table") and self.table is not None
            else set()
        )
        used |= set(self.human_seats.keys()) | set(self.pending_sit_ins.keys())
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
        return Player(
            bot_name,
            ValueContainer(self.default_buy_in),
            agent=PokerBot(delay=self.bot_delay),
            is_bot=True,
        )

    def _find_seat(self, username: str) -> Optional[Player]:
        return next((p for p in self.table.seats if p.name == username), None)

    def _find_in_hand(self, username: str) -> Optional[Player]:
        hand = self.table.current_hand
        if hand is None:
            return None
        all_p = list(hand.players) + list(hand.folded_players)
        return next((p for p in all_p if p.name == username), None)

    def has_any_humans(self) -> bool:
        return bool(self.human_seats or self.pending_sit_ins)

    def all_human_usernames(self) -> Set[str]:
        return set(self.human_seats.keys()) | set(self.pending_sit_ins.keys())

    def get_user_stack(self, username: str) -> int:
        if username in self.pending_sit_ins:
            return self.pending_sit_ins[username]
        seat = self._find_seat(username)
        if seat is not None:
            return seat.stack.value
        in_hand = self._find_in_hand(username)
        if in_hand is not None:
            return in_hand.stack.value
        return 0

    def is_user_turn(self, username: str) -> bool:
        hand = self.table.current_hand
        if hand is None or hand.phase != "WAITING_FOR_ACTION":
            return False
        actor = hand.current_actor
        return actor is not None and actor.name == username

    def _prepare_seats_for_next_hand(self):
        """
        Called between hands while holding `controller.lock`:
        - Cash out any human users who requested to leave or busted.
        - Replenish busted bots to keep the table full at `max_seats`.
        - Seat queued human users (replacing bots up to `max_seats`).
        """
        # 1. Process leaving or busted humans
        for uname in list(self.human_seats.keys()):
            info = self.human_seats[uname]
            seat = self._find_seat(uname)
            if info["pending_leave"] or seat is None or seat.stack.value <= 0:
                cash_out_amt = seat.stack.value if seat is not None else 0
                if seat is not None:
                    self.table.seats.remove(seat)
                self.get_bankroll(uname).deposit_cash_out(
                    cash_out_amt, self.id, self.name
                )
                del self.human_seats[uname]

        # 2. Replenish busted or missing bots
        for p in self.table.seats:
            if p.is_bot and p.stack.value < self.big_blind * 5:
                p.stack.value = self.default_buy_in

        while len(self.table.seats) < self.max_seats:
            self.table.seats.append(self._make_bot())

        # 3. Seat queued human players (each replacing a bot seat)
        for uname in list(self.pending_sit_ins.keys()):
            if uname in self.human_seats:
                continue
            bot_to_replace = next((p for p in self.table.seats if p.is_bot), None)
            if bot_to_replace is None and len(self.table.seats) >= self.max_seats:
                # Table is completely full of humans; refund queued buy-in
                refund = self.pending_sit_ins.pop(uname)
                self.get_bankroll(uname).deposit_cash_out(refund, self.id, self.name)
                continue

            buy_in = self.pending_sit_ins.pop(uname)
            human_player = Player(
                uname, ValueContainer(buy_in), agent=None, is_bot=False
            )
            if bot_to_replace is not None:
                idx = self.table.seats.index(bot_to_replace)
                self.table.seats[idx] = human_player
            else:
                self.table.seats.append(human_player)
            self.human_seats[uname] = {"buy_in": buy_in, "pending_leave": False}

        # 4. Keep table playable forever
        self.table.dealer_idx = self.table.dealer_idx % len(self.table.seats)
        if self.table.status == "session_over":
            self.table.status = "between_hands"
            self.table.session_over_reason = None

    async def _on_engine_event(self, event: dict):
        if event.get("type") == "SESSION_UPDATED":
            hand = self.table.current_hand
            if hand is not None and hand.id != self._last_recorded_hand_id:
                self._last_recorded_hand_id = hand.id
                all_p = list(hand.players) + list(hand.folded_players)
                needs_cleanup = False
                for p in all_p:
                    if not p.is_bot:
                        net = p.stack.value - p.starting_stack
                        self.get_bankroll(p.name).record_hand_result(
                            table_id=self.id,
                            table_name=self.name,
                            hand_number=self.table.hand_number,
                            net=net,
                            won=p.hand_winnings,
                            stack_after=p.stack.value,
                            chips_in_play_total=self.get_user_chips_in_play(p.name),
                        )
                        info = self.human_seats.get(p.name)
                        if (info and info["pending_leave"]) or p.stack.value <= 0:
                            needs_cleanup = True
                if needs_cleanup:
                    async with self.controller.lock:
                        self._prepare_seats_for_next_hand()

        await self.on_broadcast(self.id, event)

    def start_autonomous_loop(self):
        if not self._running:
            self._running = True
            self._auto_loop_task = asyncio.create_task(self._run_loop())

    async def pause(self, reason: str = "Waiting for player to return"):
        self.paused = True
        self.pause_reason = reason
        await self.controller.pause()
        await self.on_broadcast(
            self.id,
            {"type": "TABLE_PAUSED", "table_id": self.id, "reason": reason},
        )

    async def resume(self):
        if not self.paused:
            return
        self.paused = False
        self.pause_reason = None
        await self.controller.resume()
        await self.on_broadcast(
            self.id, {"type": "TABLE_RESUMED", "table_id": self.id}
        )

    async def _run_loop(self):
        try:
            if not self.paused:
                hand = self.table.current_hand
                if hand is not None and hand.phase == "WAITING_FOR_ACTION":
                    await self.controller.resume()

            while self._running:
                if self.paused:
                    await asyncio.sleep(0.15)
                    continue

                should_deal = False
                async with self.controller.lock:
                    if not self.paused:
                        hand = self.table.current_hand
                        if hand is None or hand.phase == "HAND_OVER":
                            self._prepare_seats_for_next_hand()
                            should_deal = True

                if should_deal:
                    await self.controller.start_next_hand()

                while self._running:
                    if self.paused:
                        await asyncio.sleep(0.15)
                        continue
                    hand = self.table.current_hand
                    if hand is None or hand.phase == "HAND_OVER":
                        break
                    await asyncio.sleep(0.15)

                if not self._running:
                    break

                if self.between_hand_delay > 0:
                    waited = 0.0
                    while self._running and waited < self.between_hand_delay:
                        await asyncio.sleep(min(0.15, self.between_hand_delay - waited))
                        if not self.paused:
                            waited += 0.15
        except asyncio.CancelledError:
            return

    async def sit_in(self, username: str, buy_in: Optional[int] = None):
        amount = self.default_buy_in if buy_in is None else int(buy_in)
        if amount < self.min_buy_in or amount > self.max_buy_in:
            raise InvalidActionError(
                f"Buy-in for {self.name} must be between ${self.min_buy_in} and ${self.max_buy_in}"
            )

        async with self.controller.lock:
            if username in self.human_seats or username in self.pending_sit_ins:
                raise InvalidActionError(f"Already seated at {self.name}")
            if len(self.human_seats) + len(self.pending_sit_ins) >= self.max_seats:
                raise InvalidActionError(f"{self.name} is full")
            self.get_bankroll(username).withdraw_buy_in(amount, self.id, self.name)
            self.pending_sit_ins[username] = amount

            hand = self.table.current_hand
            if hand is None or hand.phase == "HAND_OVER":
                self._prepare_seats_for_next_hand()

        await self.on_broadcast(
            self.id, {"type": "SEAT_UPDATED", "table_id": self.id, "player": username}
        )

    async def leave(self, username: str):
        async with self.controller.lock:
            if username in self.pending_sit_ins and username not in self.human_seats:
                refund = self.pending_sit_ins.pop(username)
                self.get_bankroll(username).deposit_cash_out(refund, self.id, self.name)
                await self.on_broadcast(
                    self.id,
                    {"type": "SEAT_UPDATED", "table_id": self.id, "player": username},
                )
                return

            if username not in self.human_seats:
                raise InvalidActionError(f"Not seated at {self.name}")

            hand = self.table.current_hand
            me_in_hand = self._find_in_hand(username)
            can_leave_now = (
                hand is None
                or hand.phase == "HAND_OVER"
                or me_in_hand is None
                or me_in_hand.curbet == "Fold"
            )

            self.human_seats[username]["pending_leave"] = True
            if can_leave_now:
                self._prepare_seats_for_next_hand()

        await self.on_broadcast(
            self.id, {"type": "SEAT_UPDATED", "table_id": self.id, "player": username}
        )

    async def submit_action(self, username: str, action: str, amount=None):
        if self.paused:
            raise InvalidActionError("Table is currently paused")
        return await self.controller.submit_action(username, action, amount=amount)

    def get_state(self, viewer: str) -> dict:
        state = self.controller.get_state(viewer=viewer)
        seat_info = self.human_seats.get(viewer)
        state["table_id"] = self.id
        state["table_name"] = self.name
        state["blinds"] = f"${self.small_blind}/${self.big_blind}"
        state["max_seats"] = self.max_seats
        state["default_buy_in"] = self.default_buy_in
        state["min_buy_in"] = self.min_buy_in
        state["max_buy_in"] = self.max_buy_in
        state["human_seated"] = seat_info is not None
        state["pending_sit_in"] = self.pending_sit_ins.get(viewer)
        state["pending_leave"] = seat_info["pending_leave"] if seat_info else False
        state["human_buy_in"] = seat_info["buy_in"] if seat_info else 0
        state["paused"] = self.paused
        state["pause_reason"] = self.pause_reason
        return state

    def get_summary(self, viewer: str) -> dict:
        hand = self.table.current_hand
        is_seated = viewer in self.human_seats
        is_pending = viewer in self.pending_sit_ins
        return {
            "id": self.id,
            "name": self.name,
            "small_blind": self.small_blind,
            "big_blind": self.big_blind,
            "blinds": f"${self.small_blind}/${self.big_blind}",
            "max_seats": self.max_seats,
            "hand_number": self.table.hand_number,
            "pot_total": hand.to_dict()["pot_total"] if hand is not None else 0,
            "human_seated": is_seated,
            "pending_sit_in": is_pending,
            "pending_leave": (
                self.human_seats[viewer]["pending_leave"] if is_seated else False
            ),
            "human_stack": (
                self.get_user_stack(viewer) if (is_seated or is_pending) else None
            ),
            "is_human_turn": self.is_user_turn(viewer),
            "seated_humans": len(self.human_seats),
            "paused": self.paused,
            "pause_reason": self.pause_reason,
            "default_buy_in": self.default_buy_in,
            "min_buy_in": self.min_buy_in,
            "max_buy_in": self.max_buy_in,
        }

    def to_snapshot(self) -> dict:
        return {
            "config": {
                "id": self.id,
                "name": self.name,
                "small_blind": self.small_blind,
                "default_buy_in": self.default_buy_in,
                "min_buy_in": self.min_buy_in,
                "max_buy_in": self.max_buy_in,
                "max_seats": self.max_seats,
            },
            "bot_counter": self._bot_counter,
            "name_pool": list(self._name_pool),
            "human_seats": {k: dict(v) for k, v in self.human_seats.items()},
            "pending_sit_ins": dict(self.pending_sit_ins),
            "last_recorded_hand_id": self._last_recorded_hand_id,
            "table": {
                "seats": self.table.seats,
                "dealer_idx": self.table.dealer_idx,
                "small_blind": self.table.small_blind,
                "hand_number": self.table.hand_number,
                "session_results": self.table.session_results,
                "status": self.table.status,
                "session_over_reason": self.table.session_over_reason,
                "current_hand": self.table.current_hand,
            },
        }

    @classmethod
    def from_snapshot(
        cls,
        snap: dict,
        get_bankroll: Callable[[str], PlayerBankroll],
        on_broadcast: Callable,
        bot_delay: Optional[Tuple[float, float]] = (1.2, 4.5),
        turn_timeout: Optional[float] = 60.0,
        between_hand_delay: float = 3.0,
        get_user_chips_in_play: Optional[Callable[[str], int]] = None,
    ) -> "LiveTable":
        lt = cls(
            config=snap["config"],
            get_bankroll=get_bankroll,
            on_broadcast=on_broadcast,
            bot_delay=bot_delay,
            turn_timeout=turn_timeout,
            between_hand_delay=between_hand_delay,
            persist=False,
            get_user_chips_in_play=get_user_chips_in_play,
        )
        lt._bot_counter = snap["bot_counter"]
        lt._name_pool = list(snap["name_pool"])
        lt.human_seats = {k: dict(v) for k, v in snap.get("human_seats", {}).items()}
        lt.pending_sit_ins = dict(snap.get("pending_sit_ins", {}))
        lt._last_recorded_hand_id = snap["last_recorded_hand_id"]

        t_snap = snap["table"]
        lt.table.seats = t_snap["seats"]
        lt.table.dealer_idx = t_snap["dealer_idx"]
        lt.table.small_blind = t_snap["small_blind"]
        lt.table.hand_number = t_snap["hand_number"]
        lt.table.session_results = t_snap["session_results"]
        lt.table.status = t_snap["status"]
        lt.table.session_over_reason = t_snap["session_over_reason"]
        lt.table.current_hand = t_snap["current_hand"]
        if lt.table.current_hand is not None:
            lt.table.current_hand.event_bus = lt.table.event_bus

        for p in lt.table.seats:
            if p.agent is not None:
                p.agent.delay = bot_delay
        if lt.table.current_hand is not None:
            for p in list(lt.table.current_hand.players) + list(
                lt.table.current_hand.folded_players
            ):
                if p.agent is not None:
                    p.agent.delay = bot_delay

        if lt.has_any_humans():
            lt.paused = True
            lt.pause_reason = "Waiting for player to return"
            lt.controller._paused = True

        return lt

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
    """
    Manages multiple autonomous `LiveTable` instances, authenticated human user
    accounts (`AuthManager`), and independent per-user bankrolls (`PlayerBankroll`).
    """

    def __init__(
        self,
        table_configs: Optional[List[dict]] = None,
        on_broadcast: Optional[Callable] = None,
        bot_delay: Optional[Tuple[float, float]] = (1.2, 4.5),
        turn_timeout: Optional[float] = 60.0,
        between_hand_delay: float = 3.0,
        starting_balance: int = 15000,
        state_store: Optional[StateStore] = None,
    ):
        self.state_store = state_store
        self.bot_delay = bot_delay
        self.turn_timeout = turn_timeout
        self.between_hand_delay = between_hand_delay
        self.starting_balance = starting_balance
        self._external_broadcast = on_broadcast or self._noop_broadcast
        self._running = False
        self._table_counter = 0
        self.tables: Dict[str, LiveTable] = {}
        self.bankrolls: Dict[str, PlayerBankroll] = {}

        restored = self.state_store.load() if self.state_store is not None else None
        if restored is not None and restored.get("version", 1) >= 2:
            self.auth = AuthManager(users=restored.get("users"))
            self.bankrolls = restored.get("bankrolls", {})
            self._table_counter = restored.get("table_counter", 0)
            for uname in self.auth.users:
                self._ensure_bankroll(uname)
            for t_snap in restored["tables"]:
                lt = LiveTable.from_snapshot(
                    t_snap,
                    get_bankroll=self.get_bankroll,
                    on_broadcast=self._handle_table_event,
                    bot_delay=bot_delay,
                    turn_timeout=turn_timeout,
                    between_hand_delay=between_hand_delay,
                    get_user_chips_in_play=self.user_chips_in_play,
                )
                self.tables[lt.id] = lt
            self._log(
                "ROOM_RESTORED",
                tables=[
                    {"id": lt.id, "hand": lt.table.hand_number, "paused": lt.paused}
                    for lt in self.tables.values()
                ],
                users=list(self.auth.users.keys()),
            )
        else:
            self.auth = AuthManager()
            for uname in self.auth.users:
                self._ensure_bankroll(uname)
            for cfg in table_configs or DEFAULT_TABLES:
                lt = LiveTable(
                    config=cfg,
                    get_bankroll=self.get_bankroll,
                    on_broadcast=self._handle_table_event,
                    bot_delay=bot_delay,
                    turn_timeout=turn_timeout,
                    between_hand_delay=between_hand_delay,
                    persist=False,
                    get_user_chips_in_play=self.user_chips_in_play,
                )
                self.tables[lt.id] = lt
            self._log(
                "ROOM_INITIALIZED",
                tables=[lt.id for lt in self.tables.values()],
                users=list(self.auth.users.keys()),
            )
            self.save_state()

    async def _noop_broadcast(self, _table_id: str, _event: dict):
        pass

    def _log(self, category: str, **fields):
        if self.state_store is not None:
            self.state_store.log_event(category, **fields)

    def _ensure_bankroll(self, username: str) -> PlayerBankroll:
        if username not in self.bankrolls:
            self.bankrolls[username] = PlayerBankroll(
                player_name=username,
                starting_balance=self.starting_balance,
                balance=self.starting_balance,
            )
        return self.bankrolls[username]

    def get_bankroll(self, username: str) -> PlayerBankroll:
        return self._ensure_bankroll(username)

    def save_state(self):
        if self.state_store is None:
            return
        snapshot = {
            "version": 2,
            "users": dict(self.auth.users),
            "bankrolls": dict(self.bankrolls),
            "table_counter": self._table_counter,
            "tables": [lt.to_snapshot() for lt in self.tables.values()],
        }
        self.state_store.save_atomic(snapshot)

    async def _handle_table_event(self, table_id: str, event: dict):
        self._log("TABLE_EVENT", table_id=table_id, event=event)
        self.save_state()
        await self._external_broadcast(table_id, event)

    def set_broadcaster(self, callback: Callable):
        self._external_broadcast = callback

    def start(self):
        self._running = True
        for lt in self.tables.values():
            lt.start_autonomous_loop()

    async def close(self):
        self._running = False
        for lt in self.tables.values():
            await lt.close()
        self.save_state()
        self._log("ROOM_STOPPED", users=list(self.auth.users.keys()))

    async def on_user_connected(self, username: str, connected_users: Set[str]):
        """Resume any paused tables where this user is seated (and all seated humans are back)."""
        resumed = []
        for lt in self.tables.values():
            if lt.paused and username in lt.all_human_usernames():
                if lt.all_human_usernames().issubset(connected_users):
                    await lt.resume()
                    resumed.append(lt.id)
        self._log("USER_CONNECTED", username=username, resumed_tables=resumed)
        if resumed:
            self.save_state()

    async def on_user_disconnected(self, username: str, connected_users: Set[str]):
        """Pause any tables where this user is seated if they have no remaining connections."""
        if username in connected_users:
            return
        paused = []
        for lt in self.tables.values():
            if not lt.paused and username in lt.all_human_usernames():
                await lt.pause(f"Waiting for {username} to return")
                paused.append(lt.id)
        self._log("USER_DISCONNECTED", username=username, paused_tables=paused)
        if paused:
            self.save_state()

    # --- Admin User Management ---

    def create_user(
        self,
        username: str,
        password: str,
        balance: int = 15000,
        is_admin: bool = False,
        acting_admin: Optional[str] = None,
    ) -> UserAccount:
        if isinstance(balance, bool) or not isinstance(balance, int) or balance < 0:
            raise InvalidActionError("Starting bankroll must be a non-negative integer")
        try:
            acct = self.auth.create_user(username, password, is_admin=is_admin)
        except ValueError as exc:
            raise InvalidActionError(str(exc)) from exc
        self.bankrolls[acct.username] = PlayerBankroll(
            player_name=acct.username,
            starting_balance=balance,
            balance=balance,
        )
        self._log(
            "USER_CREATED",
            username=acct.username,
            is_admin=acct.is_admin,
            balance=balance,
            by=acting_admin,
        )
        self.save_state()
        return acct

    def set_user_bankroll(
        self, username: str, new_balance: int, acting_admin: Optional[str] = None
    ) -> PlayerBankroll:
        if username not in self.auth.users:
            raise InvalidActionError(f"Unknown user: {username!r}")
        br = self.get_bankroll(username)
        old_balance = br.balance
        br.set_balance_admin(
            new_balance, chips_in_play_total=self.user_chips_in_play(username)
        )
        self._log(
            "ADMIN_SET_BANKROLL",
            username=username,
            old_balance=old_balance,
            new_balance=new_balance,
            by=acting_admin,
        )
        self.save_state()
        return br

    def set_user_password(
        self, username: str, new_password: str, acting_admin: Optional[str] = None
    ) -> None:
        try:
            self.auth.set_password(username, new_password)
        except ValueError as exc:
            raise InvalidActionError(str(exc)) from exc
        self._log("ADMIN_SET_PASSWORD", username=username, by=acting_admin)
        self.save_state()

    async def delete_user(self, username: str, acting_admin: str) -> None:
        if username == acting_admin:
            raise InvalidActionError("You cannot delete your own account")
        if username not in self.auth.users:
            raise InvalidActionError(f"Unknown user: {username!r}")
        # Remove user from any tables first
        for lt in self.tables.values():
            if username in lt.pending_sit_ins or username in lt.human_seats:
                await lt.leave(username)
        self.auth.delete_user(username)
        self.bankrolls.pop(username, None)
        self._log("USER_DELETED", username=username, by=acting_admin)
        self.save_state()

    def list_users_admin(self) -> List[dict]:
        rows = []
        for uname, acct in self.auth.users.items():
            br = self.get_bankroll(uname)
            seats = self.user_active_seats_info(uname)
            chips_in_play = sum(s["stack"] for s in seats)
            rows.append(
                {
                    "username": uname,
                    "is_admin": acct.is_admin,
                    "balance": br.balance,
                    "chips_in_play": chips_in_play,
                    "total_equity": br.balance + chips_in_play,
                    "hands_played": br.hands_played,
                    "hands_won": br.hands_won,
                    "total_net": br.total_net,
                    "active_seats": seats,
                }
            )
        return rows

    # --- Table CRUD ---

    def get_table(self, table_id: str) -> LiveTable:
        if table_id not in self.tables:
            raise InvalidActionError(f"Unknown table: {table_id!r}")
        return self.tables[table_id]

    def create_table(
        self,
        name: str,
        small_blind: int = 10,
        max_seats: int = 6,
        default_buy_in: Optional[int] = None,
        min_buy_in: Optional[int] = None,
        max_buy_in: Optional[int] = None,
    ) -> LiveTable:
        clean_name = (name or "").strip()
        if not clean_name:
            raise InvalidActionError("Table title cannot be empty")
        if len(clean_name) > 32:
            raise InvalidActionError("Table title must be 32 characters or fewer")
        if (
            isinstance(small_blind, bool)
            or not isinstance(small_blind, int)
            or small_blind < 1
            or small_blind > 10000
        ):
            raise InvalidActionError("Small blind must be an integer between $1 and $10,000")
        if (
            isinstance(max_seats, bool)
            or not isinstance(max_seats, int)
            or max_seats < 2
            or max_seats > 9
        ):
            raise InvalidActionError("Number of players must be between 2 and 9")

        bb = small_blind * 2
        resolved_min = int(min_buy_in) if min_buy_in is not None else bb * 20
        resolved_default = int(default_buy_in) if default_buy_in is not None else bb * 100
        resolved_max = (
            int(max_buy_in) if max_buy_in is not None else max(bb * 300, resolved_default)
        )

        if resolved_min <= 0 or resolved_default < resolved_min or resolved_max < resolved_default:
            raise InvalidActionError("Invalid buy-in limits")

        self._table_counter += 1
        table_id = f"custom-{self._table_counter}"
        while table_id in self.tables:
            self._table_counter += 1
            table_id = f"custom-{self._table_counter}"

        cfg = {
            "id": table_id,
            "name": clean_name,
            "small_blind": small_blind,
            "default_buy_in": resolved_default,
            "min_buy_in": resolved_min,
            "max_buy_in": resolved_max,
            "max_seats": max_seats,
        }
        lt = LiveTable(
            config=cfg,
            get_bankroll=self.get_bankroll,
            on_broadcast=self._handle_table_event,
            bot_delay=self.bot_delay,
            turn_timeout=self.turn_timeout,
            between_hand_delay=self.between_hand_delay,
            persist=False,
            get_user_chips_in_play=self.user_chips_in_play,
        )
        self.tables[lt.id] = lt
        self._log("TABLE_CREATED", table_id=lt.id, config=cfg)
        self.save_state()
        if self._running:
            lt.start_autonomous_loop()
        return lt

    async def delete_table(self, table_id: str):
        if table_id not in self.tables:
            raise InvalidActionError(f"Unknown table: {table_id!r}")
        if len(self.tables) <= 1:
            raise InvalidActionError("Cannot delete the last remaining table")

        lt = self.tables[table_id]
        await lt.close()
        for uname, refund in list(lt.pending_sit_ins.items()):
            self.get_bankroll(uname).deposit_cash_out(refund, lt.id, lt.name)
        lt.pending_sit_ins.clear()
        for uname in list(lt.human_seats.keys()):
            cash_out_amt = lt.get_user_stack(uname)
            self.get_bankroll(uname).deposit_cash_out(cash_out_amt, lt.id, lt.name)
        lt.human_seats.clear()

        del self.tables[table_id]
        self._log("TABLE_DELETED", table_id=table_id)
        self.save_state()

    # --- Per-User Queries ---

    def user_chips_in_play(self, username: str) -> int:
        total = 0
        for lt in self.tables.values():
            if username in lt.human_seats or username in lt.pending_sit_ins:
                total += lt.get_user_stack(username)
        return total

    def user_active_seats_info(self, username: str) -> List[dict]:
        seats = []
        for lt in self.tables.values():
            if username in lt.human_seats or username in lt.pending_sit_ins:
                stack = lt.get_user_stack(username)
                is_seated = username in lt.human_seats
                buy_in = (
                    lt.human_seats[username]["buy_in"]
                    if is_seated
                    else lt.pending_sit_ins.get(username, 0)
                )
                seats.append(
                    {
                        "table_id": lt.id,
                        "table_name": lt.name,
                        "blinds": f"${lt.small_blind}/${lt.big_blind}",
                        "stack": stack,
                        "buy_in": buy_in,
                        "session_net": stack - buy_in,
                        "pending_sit_in": username in lt.pending_sit_ins,
                        "pending_leave": (
                            lt.human_seats[username]["pending_leave"]
                            if is_seated
                            else False
                        ),
                        "is_human_turn": lt.is_user_turn(username),
                    }
                )
        return seats

    def get_room_summary(self, viewer: str) -> dict:
        acct = self.auth.users.get(viewer)
        summary = {
            "viewer": viewer,
            "is_admin": acct.is_admin if acct else False,
            "tables": [lt.get_summary(viewer) for lt in self.tables.values()],
            "bankroll": self.get_bankroll(viewer).to_dict(
                self.user_active_seats_info(viewer)
            ),
        }
        if acct and acct.is_admin:
            summary["admin_users"] = self.list_users_admin()
        return summary

    def get_all_table_states(self, viewer: str) -> Dict[str, dict]:
        return {tid: lt.get_state(viewer) for tid, lt in self.tables.items()}
