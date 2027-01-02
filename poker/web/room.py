import asyncio
import logging
import random
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Set, Tuple
from uuid import uuid4

logger = logging.getLogger("poker.room")

from poker.core.bot import BOT_NAMES, BOT_SIGNATURE_STYLES, PokerBot
from poker.core.controller import AsyncTableController
from poker.core.engine import InvalidActionError, Player, Table
from poker.core.gpu_engine import is_gpu_available
from poker.core.llm_chat import bot_chat_llm
from poker.core.simulations import (
    SIMULATION_SCENARIOS,
    ScriptedSimBot,
    list_simulation_scenarios,
)
from poker.core.strategy import OpponentStatsTracker
from poker.core.utils import ValueContainer
from poker.web.auth import AuthManager, UserAccount
from poker.web.persistence import StateStore


VALID_CARD_STYLES = (
    "classic",
    "classic_jumbo",
    "vintage",
    "modern",
    "noir",
    "deco",
    "minimal",
    "tarot",
)
VALID_CARD_BACK_STYLES = (
    "classic",
    "vintage",
    "modern",
    "noir",
    "deco",
    "minimal",
    "tarot",
    "tarot_moon",
    "tarot_chalice",
    "tarot_swords",
    "tarot_wheel",
)
VALID_BG_THEMES = (
    "midnight",
    "obsidian",
    "emerald_dark",
    "burgundy",
    "navy",
    "mahogany",
    "ivory",
    "alabaster",
    "sage_light",
    "sand",
)
VALID_TABLE_THEMES = (
    "emerald",
    "royal_blue",
    "crimson",
    "amethyst",
    "charcoal",
    "teal",
    "mint",
    "sky",
    "sandstone",
    "silver",
)

VALID_WINNER_STYLES = (
    "vintage",
    "neon",
    "minimal",
)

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


VALID_GAME_TYPES = ("cash", "tournament")
VALID_PAYOUT_STRUCTURES = ("standard", "winner_take_all", "top_2", "top_3")

TOURNAMENT_BLIND_MULTIPLIERS = (
    1, 2, 3, 4, 6, 8, 12, 16, 20, 30, 40, 60, 80, 100, 150, 200, 300, 400, 600, 800
)


def build_tournament_blind_schedule(initial_sb: int) -> List[Tuple[int, int]]:
    sb0 = max(1, int(initial_sb))
    return [(sb0 * m, sb0 * m * 2) for m in TOURNAMENT_BLIND_MULTIPLIERS]


def compute_tournament_payouts(
    prize_pool: int, total_entrants: int, structure: str = "standard"
) -> List[int]:
    if prize_pool <= 0:
        return []
    n = max(1, int(total_entrants))
    if structure == "winner_take_all" or n <= 3:
        return [prize_pool]
    if structure == "top_2" or (structure == "standard" and n <= 5):
        p1 = int(round(prize_pool * 0.65))
        return [p1, max(0, prize_pool - p1)]
    # top_3 or standard with 6+ players
    p1 = int(round(prize_pool * 0.50))
    p2 = int(round(prize_pool * 0.30))
    p3 = max(0, prize_pool - p1 - p2)
    return [p1, p2, p3]


SIT_OUT_TIMEOUT_SECONDS: float = 600.0  # 10 minutes
CASH_INACTIVITY_SIT_OUT_SECONDS: float = 120.0  # 2 minutes inactive -> auto sit out (cash only)
DEFAULT_TIME_BANK_SECONDS: float = 60.0  # Per-seat reserve time bank
TIME_BANK_STEP_SECONDS: float = 15.0  # Seconds granted per click
DEFAULT_CASH_RAKE_PCT: float = 5.0  # 5% standard cash table rake
DEFAULT_CASH_RAKE_CAP_BB: int = 3  # Capped at 3 BB by default
MAX_RAKE_PCT: float = 20.0
DEFAULT_BOT_BANKROLL: int = 50000


def _shown_cards_for_history(hand, player) -> List[str]:
    """Return hole cards ONLY if the hand concluded and this player actually showed them
    (at showdown or via voluntary show). Unshown/mucked cards are never recorded."""
    if hand is None or hand.phase != "HAND_OVER" or not player.cards:
        return []
    is_showdown = not hand.over
    voluntary_show = getattr(hand, "voluntary_show_players", set())
    was_shown = (is_showdown and player.curbet != "Fold") or (player.name in voluntary_show)
    if not was_shown:
        return []
    return [f"{c.rank}{c.suit}" for c in player.cards]

TABLE_NAME_POOL = (
    "Bellagio Room",
    "Monte Carlo",
    "Bobby's Room",
    "Mayfair Club",
    "Velvet Lounge",
    "Venetian Salon",
    "Mirage Suite",
    "Aria Penthouse",
    "Wynn Terrace",
    "Crockfords",
    "Macau VIP",
    "Baden-Baden",
    "Golden Nugget",
    "Bicycle Club",
    "Commerce Salon",
    "Ritz Parlour",
    "Gilded Felt",
    "Crown Room",
    "Emerald Salon",
    "Grand Casino",
    "St. James Club",
    "Silver Fox",
    "Royal Parlour",
    "Obsidian Lounge",
)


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
        bot_delay: Optional[Tuple[float, float]] = (1.8, 6.75),
        turn_timeout: Optional[float] = 60.0,
        between_hand_delay: float = 5.0,
        sit_out_timeout: float = SIT_OUT_TIMEOUT_SECONDS,
        cash_inactivity_timeout: float = CASH_INACTIVITY_SIT_OUT_SECONDS,
        persist: bool = False,
        get_user_chips_in_play: Optional[Callable[[str], int]] = None,
        get_bot_bankroll: Optional[Callable[[str], PlayerBankroll]] = None,
        initial_bots: bool = True,
    ):
        self.id = config["id"]
        self.name = config["name"]
        self.game_type = config.get("game_type", "cash")
        if self.game_type not in VALID_GAME_TYPES:
            self.game_type = "cash"
        self.small_blind = config["small_blind"]
        self.big_blind = self.small_blind * 2
        self.default_buy_in = config["default_buy_in"]
        self.min_buy_in = config["min_buy_in"]
        self.max_buy_in = config["max_buy_in"]
        self.max_seats = config.get("max_seats", 6)
        self.card_style = config.get("card_style", "classic")
        if self.card_style not in VALID_CARD_STYLES:
            self.card_style = "classic"
        self.four_color = bool(config.get("four_color", False))
        self.human_only = bool(config.get("human_only", False))
        self.full_gpu = bool(config.get("full_gpu", False)) and is_gpu_available()
        self.created_by: Optional[str] = config.get("created_by")
        self.created_at: float = float(config.get("created_at") or time.time())
        self.is_simulation = bool(config.get("is_simulation", False))
        self.simulation_id: Optional[str] = config.get("simulation_id")
        self.simulation_finished = False

        # Cash-table rake configuration & accumulated stats (tournaments & simulations always 0)
        if self.game_type == "cash" and not self.is_simulation:
            raw_pct = config.get("rake_pct", DEFAULT_CASH_RAKE_PCT)
            self.rake_pct: float = max(0.0, min(MAX_RAKE_PCT, float(raw_pct if raw_pct is not None else DEFAULT_CASH_RAKE_PCT)))
            raw_cap = config.get("rake_cap")
            self.rake_cap: int = (
                max(0, int(raw_cap))
                if raw_cap is not None
                else int(self.big_blind * DEFAULT_CASH_RAKE_CAP_BB)
            )
        else:
            self.rake_pct = 0.0
            self.rake_cap = 0
        self.rake_total: int = 0
        self.raked_hands: int = 0
        self.rake_history: List[dict] = []

        # Tournament-specific configuration & live state
        self.tournament_buy_in = int(config.get("tournament_buy_in", self.default_buy_in))
        self.starting_chips = int(config.get("starting_chips", 5000))
        self.blind_level_minutes = max(1, int(config.get("blind_level_minutes", 5)))
        self.payout_structure = config.get("payout_structure", "standard")
        if self.payout_structure not in VALID_PAYOUT_STRUCTURES:
            self.payout_structure = "standard"
        self.allow_rebuy = bool(config.get("allow_rebuy", False))
        self.late_reg_levels = max(0, int(config.get("late_reg_levels", 2)))
        default_tourn_bots = 0 if self.human_only else self.max_seats
        raw_bot_count = config.get("bot_count", default_tourn_bots)
        self.tournament_bot_count = max(0, min(self.max_seats, int(raw_bot_count)))
        self.initial_small_blind = int(config.get("initial_small_blind", self.small_blind))
        self.blind_schedule = build_tournament_blind_schedule(self.initial_small_blind)
        self.blind_level = 1
        now_ts = time.time()
        self.level_started_at = now_ts
        self.next_level_at = now_ts + self.blind_level_minutes * 60.0
        self.prize_pool = 0
        self.total_entrants = 0
        self.eliminations: List[dict] = []
        self.tournament_winner: Optional[str] = None
        self.tournament_status = "running"
        self._tournament_finish_emitted = False

        self.get_bankroll = get_bankroll
        self._local_bot_bankrolls: Dict[str, PlayerBankroll] = {}
        self.get_bot_bankroll = get_bot_bankroll or self._default_get_bot_bankroll
        self.on_broadcast = on_broadcast
        self.bot_delay = bot_delay
        self.between_hand_delay = between_hand_delay
        self.sit_out_timeout = sit_out_timeout
        self.cash_inactivity_timeout = cash_inactivity_timeout
        self.get_user_chips_in_play = get_user_chips_in_play or (lambda _u: 0)

        self._name_pool = list(BOT_NAMES)
        random.shuffle(self._name_pool)
        self._bot_counter = 0

        # Multi-user human seat tracking
        self.human_seats: Dict[str, dict] = {}  # username -> {buy_in, pending_leave}
        self.pending_sit_ins: Dict[str, int] = {}  # username -> buy_in
        self.pending_top_ups: Dict[str, int] = {}  # username -> queued top-up for next hand
        self.bot_gpu_pending: Dict[str, bool] = {}  # bot_name -> desired use_gpu on next hand
        self.pending_bot_replacements: Dict[str, Optional[str]] = {}  # old_bot -> new_bot (or None for random) on next hand
        self._last_recorded_hand_id: Optional[str] = None
        self.hand_archive: List[dict] = []  # Full completed hand histories for this table
        self.chat_messages: List[dict] = []  # Recent per-table chat messages (capped at 100)
        self._chat_last_sent: Dict[str, float] = {}
        self._last_bot_chat_at: float = 0.0
        self._auto_loop_task: Optional[asyncio.Task] = None
        self._running = False
        self.paused = False
        self.pause_reason: Optional[str] = None
        self.admin_frozen = False
        self.pending_close = False
        self.pending_close_by: Optional[str] = None
        self._paused_level_remaining: Optional[float] = None
        self.stats_tracker = OpponentStatsTracker()

        seats = []
        if self.is_simulation and self.simulation_id in SIMULATION_SCENARIOS:
            sim_cfg = SIMULATION_SCENARIOS[self.simulation_id]
            sim_delay = sim_cfg.get("action_delay", (0.75, 0.85)) if bot_delay else (0.0, 0.0)
            for pname in sim_cfg["player_names"]:
                seats.append(
                    Player(
                        pname,
                        ValueContainer(int(sim_cfg["starting_stack"])),
                        agent=ScriptedSimBot(sim_cfg["script_fn"], delay=sim_delay),
                        is_bot=True,
                    )
                )
        elif initial_bots:
            initial_bot_target = (
                self.tournament_bot_count
                if self.game_type == "tournament"
                else (0 if self.human_only else self.max_seats)
            )
            preferred_bots = list(config.get("selected_bots") or [])
            for idx in range(initial_bot_target):
                pref = preferred_bots[idx] if idx < len(preferred_bots) else None
                already = {p.name for p in seats}
                bot = self._make_bot(preferred_name=pref, exclude_names=already)
                if bot is None and pref is not None:
                    bot = self._make_bot(exclude_names=already)
                if bot is None:
                    break
                seats.append(bot)
        if self.game_type == "tournament":
            if len(seats) >= self.max_seats:
                self.tournament_status = "running"
            else:
                self.tournament_status = "registering"
        self.table = Table(
            seats=seats,
            dealer_idx=0,
            small_blind=self.small_blind,
            persist=persist,
            clear_screen=False,
            rake_pct=self.rake_pct,
            rake_cap=self.rake_cap,
            should_run_it_twice=self._should_run_it_twice,
        )
        if self.game_type == "tournament" and self.tournament_status == "registering":
            self.table.status = "waiting_for_players"
        self.controller = AsyncTableController(
            self.table,
            turn_timeout=turn_timeout,
            runout_delay=2.8 if bot_delay else 0.0,
            is_player_absent=self.is_user_absent,
            absent_delay=0.65 if bot_delay else 0.05,
        )
        self.controller.subscribe(self._on_engine_event)

    def _default_get_bot_bankroll(self, bot_name: str) -> PlayerBankroll:
        if bot_name not in self._local_bot_bankrolls:
            self._local_bot_bankrolls[bot_name] = PlayerBankroll(
                player_name=bot_name,
                starting_balance=DEFAULT_BOT_BANKROLL,
                balance=DEFAULT_BOT_BANKROLL,
            )
        return self._local_bot_bankrolls[bot_name]

    def _cash_out_bot(self, bot: Player, refund_tournament_entry: bool = False):
        if bot is None or not bot.is_bot:
            return
        if self.game_type == "tournament":
            if refund_tournament_entry and self.tournament_buy_in > 0:
                self.prize_pool = max(0, self.prize_pool - self.tournament_buy_in)
                self.total_entrants = max(0, self.total_entrants - 1)
                self.get_bot_bankroll(bot.name).deposit_cash_out(
                    self.tournament_buy_in, self.id, f"{self.name} (Entry Refund)"
                )
            bot.stack.value = 0
            return
        if bot.stack.value > 0:
            amt = bot.stack.value
            bot.stack.value = 0
            self.get_bot_bankroll(bot.name).deposit_cash_out(amt, self.id, self.name)

    def _make_bot(
        self,
        preferred_name: Optional[str] = None,
        exclude_names: Optional[Set[str]] = None,
    ) -> Optional[Player]:
        used = (
            {p.name for p in self.table.seats}
            if hasattr(self, "table") and self.table is not None
            else set()
        )
        if exclude_names:
            used |= set(exclude_names)
        used |= set(self.human_seats.keys()) | set(self.pending_sit_ins.keys())
        min_needed = self.tournament_buy_in if self.game_type == "tournament" else self.min_buy_in
        bot_name = None
        if (
            preferred_name
            and preferred_name in BOT_NAMES
            and preferred_name not in used
            and self.get_bot_bankroll(preferred_name).balance >= min_needed
        ):
            bot_name = preferred_name
        else:
            for _ in range(len(self._name_pool)):
                candidate = self._name_pool[self._bot_counter % len(self._name_pool)]
                self._bot_counter += 1
                if candidate in used:
                    continue
                if self.get_bot_bankroll(candidate).balance >= min_needed:
                    bot_name = candidate
                    break
        if bot_name is None:
            return None
        br = self.get_bot_bankroll(bot_name)
        if self.game_type == "tournament":
            if self.tournament_buy_in > 0:
                br.withdraw_buy_in(self.tournament_buy_in, self.id, f"{self.name} (Buy-In)")
                self.prize_pool += self.tournament_buy_in
            self.total_entrants += 1
            stack_chips = self.starting_chips
        else:
            buy_in = min(self.default_buy_in, br.balance)
            br.withdraw_buy_in(buy_in, self.id, self.name)
            stack_chips = buy_in
        return Player(
            bot_name,
            ValueContainer(stack_chips),
            agent=PokerBot(
                style=BOT_SIGNATURE_STYLES.get(bot_name),
                delay=self.bot_delay,
                tracker=self.stats_tracker,
                use_gpu=self.full_gpu and is_gpu_available(),
            ),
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
        queued_top_up = self.pending_top_ups.get(username, 0)
        info = self.human_seats.get(username)
        if info and info.get("sitting_out"):
            return int(info.get("sit_out_stack", 0)) + queued_top_up
        seat = self._find_seat(username)
        if seat is not None:
            return seat.stack.value + queued_top_up
        in_hand = self._find_in_hand(username)
        if in_hand is not None:
            return in_hand.stack.value + queued_top_up
        return queued_top_up

    def is_user_turn(self, username: str) -> bool:
        hand = self.table.current_hand
        if hand is None or hand.phase != "WAITING_FOR_ACTION":
            return False
        actor = hand.current_actor
        return actor is not None and actor.name == username

    def _expire_sit_outs(self) -> bool:
        """Cash out any sitting-out human whose 10-minute timer has expired. Must hold `controller.lock`."""
        if self.game_type == "tournament":
            return False
        now = time.time()
        expired_any = False
        for uname in list(self.human_seats.keys()):
            info = self.human_seats[uname]
            if info.get("sitting_out") and not info.get("pending_return"):
                until = info.get("sit_out_until")
                if until is not None and now >= until:
                    cash_out_amt = int(info.get("sit_out_stack", 0)) + self.pending_top_ups.pop(uname, 0)
                    self.get_bankroll(uname).deposit_cash_out(
                        cash_out_amt, self.id, self.name
                    )
                    del self.human_seats[uname]
                    expired_any = True
        return expired_any

    def _apply_sit_out_locked(self, username: str, auto: bool = False) -> bool:
        """Transition a cash-table human into Sit Out (same logic as manual sit-out). Must hold `controller.lock`."""
        if self.game_type == "tournament":
            return False
        info = self.human_seats.get(username)
        if info is None or info.get("pending_leave") or info.get("sitting_out"):
            return False

        hand = self.table.current_hand
        me_in_hand = self._find_in_hand(username)
        hand_live = hand is not None and hand.phase != "HAND_OVER"
        can_sit_out_now = (
            not hand_live
            or me_in_hand is None
            or me_in_hand.curbet == "Fold"
        )
        info["pending_sit_out"] = True
        info["pending_return"] = False
        if auto:
            info["auto_sit_out"] = True
        if not hand_live:
            self._prepare_seats_for_next_hand()
        elif can_sit_out_now:
            seat = self._find_seat(username)
            held = seat.stack.value if seat is not None else 0
            if seat is not None:
                info["sit_out_seat_idx"] = self.table.seats.index(seat)
                self.table.seats.remove(seat)
            info["sitting_out"] = True
            info["pending_sit_out"] = False
            info["pending_return"] = False
            info.pop("auto_sit_out", None)
            info["sit_out_stack"] = held
            info["sit_out_until"] = time.time() + self.sit_out_timeout
        elif auto:
            # Auto-sit-out triggered mid-hand: fold/check out of current hand quickly
            self.controller._sync_turn_timer()
        return True

    def _process_cash_inactivity_timers(self) -> bool:
        """
        Cash-only inactivity check (must hold `controller.lock`):
        After `cash_inactivity_timeout` (default 2 min) without manual activity,
        automatically sit the player out using the standard sit-out logic
        (seat & chips held for `sit_out_timeout` = 10 min before removal).
        """
        if self.game_type == "tournament" or self.paused or self.cash_inactivity_timeout <= 0:
            return False
        now = time.time()
        changed = False
        for uname in list(self.human_seats.keys()):
            info = self.human_seats.get(uname)
            if (
                info is None
                or info.get("sitting_out")
                or info.get("pending_sit_out")
                or info.get("pending_leave")
            ):
                continue
            last_active = info.get("last_active_at")
            if last_active is None:
                info["last_active_at"] = now
                continue
            if now - last_active >= self.cash_inactivity_timeout:
                if self._apply_sit_out_locked(uname, auto=True):
                    changed = True
        return changed

    def _record_tournament_elimination(self, player_name: str, is_bot: bool, remaining_after: int):
        """Record an eliminated tournament player and credit any in-the-money prize payout."""
        if any(e["player"] == player_name for e in self.eliminations):
            return
        place = remaining_after + 1
        total = max(self.total_entrants, len(self.eliminations) + place)
        payouts = compute_tournament_payouts(self.prize_pool, total, self.payout_structure)
        prize = payouts[place - 1] if 1 <= place <= len(payouts) else 0
        if prize > 0:
            br = self.get_bot_bankroll(player_name) if is_bot else self.get_bankroll(player_name)
            br.deposit_cash_out(prize, self.id, f"{self.name} (#{place} Place)")
        self.eliminations.append(
            {
                "player": player_name,
                "is_bot": is_bot,
                "place": place,
                "payout": prize,
                "eliminated_at": round(time.time(), 2),
            }
        )

    def _advance_tournament_blinds_if_due(self) -> bool:
        if self.game_type != "tournament" or self.tournament_status != "running":
            return False
        now = time.time()
        if self.next_level_at is not None and now >= self.next_level_at:
            if self.blind_level < len(self.blind_schedule):
                self.blind_level += 1
                self.small_blind, self.big_blind = self.blind_schedule[self.blind_level - 1]
                self.table.small_blind = self.small_blind
            self.level_started_at = now
            self.next_level_at = now + self.blind_level_minutes * 60.0
            return True
        return False

    def _prepare_seats_for_next_hand(self):
        """
        Called between hands while holding `controller.lock`:
        - Cash out any human users who requested to leave, expired sit-out, or busted.
        - Transition pending sit-out / sit-back-in humans cleanly while holding their seat up to 10 min.
        - Replenish busted bots to keep cash tables full, or handle eliminations/blinds/payouts in tournaments.
        - Seat queued human users (replacing bots up to `max_seats`).
        """
        # 1. Process leaving humans first (refund any queued top-up)
        for uname in list(self.human_seats.keys()):
            info = self.human_seats[uname]
            seat = self._find_seat(uname)
            if info.get("pending_leave"):
                base_stack = (
                    int(info.get("sit_out_stack", 0))
                    if info.get("sitting_out")
                    else (seat.stack.value if seat is not None else 0)
                )
                cash_out_amt = base_stack + self.pending_top_ups.pop(uname, 0)
                if seat is not None:
                    self.table.seats.remove(seat)
                if self.game_type == "tournament":
                    if self.tournament_status == "registering":
                        # Leaving before tournament starts refunds the entry fee cleanly
                        entry_fee = int(info.get("buy_in", self.tournament_buy_in))
                        if entry_fee > 0:
                            self.prize_pool = max(0, self.prize_pool - entry_fee)
                            self.get_bankroll(uname).deposit_cash_out(
                                entry_fee, self.id, f"{self.name} (Entry Refund)"
                            )
                        self.total_entrants = max(0, self.total_entrants - 1)
                    else:
                        # Leaving a live tournament forfeits tournament chips (no cash-out of chips)
                        remaining = len(self.table.seats) + sum(
                            1 for u, i in self.human_seats.items() if u != uname and i.get("sitting_out")
                        )
                        self._record_tournament_elimination(uname, is_bot=False, remaining_after=remaining)
                else:
                    self.get_bankroll(uname).deposit_cash_out(
                        cash_out_amt, self.id, self.name
                    )
                del self.human_seats[uname]

        # 1a. Expire any sitting-out humans who exceeded the 10-minute sit-out limit,
        # and auto-sit-out inactive cash players after 2 minutes
        self._expire_sit_outs()
        self._process_cash_inactivity_timers()

        # 1b. Apply queued chip top-ups for seated or sitting-out humans
        for uname in list(self.pending_top_ups.keys()):
            top_up = self.pending_top_ups.pop(uname)
            seat = self._find_seat(uname)
            info = self.human_seats.get(uname)
            if info is not None and info.get("sitting_out"):
                info["sit_out_stack"] = int(info.get("sit_out_stack", 0)) + top_up
                info["buy_in"] = info.get("buy_in", 0) + top_up
            elif seat is not None and info is not None:
                seat.stack.value += top_up
                info["buy_in"] = info.get("buy_in", 0) + top_up
            else:
                self.get_bankroll(uname).deposit_cash_out(top_up, self.id, self.name)

        # 1c. Process pending sit-outs (cash games only; tournaments never allow sit-out)
        if self.game_type != "tournament":
            for uname, info in list(self.human_seats.items()):
                if info.get("pending_sit_out") and not info.get("sitting_out"):
                    seat = self._find_seat(uname)
                    info["pending_sit_out"] = False
                    info.pop("auto_sit_out", None)
                    info["sitting_out"] = True
                    info["sit_out_until"] = time.time() + self.sit_out_timeout
                    info["sit_out_stack"] = seat.stack.value if seat is not None else int(info.get("sit_out_stack", 0))
                    if seat is not None:
                        info["sit_out_seat_idx"] = self.table.seats.index(seat)
                        self.table.seats.remove(seat)

        # 1d. Process pending returns from sit-out
        for uname, info in list(self.human_seats.items()):
            if info.get("pending_return"):
                info["pending_return"] = False
                info["sitting_out"] = False
                info["sit_out_until"] = None
                stack_val = int(info.pop("sit_out_stack", 0))
                saved_idx = info.pop("sit_out_seat_idx", None)
                if stack_val > 0 and self._find_seat(uname) is None:
                    human_player = Player(
                        uname, ValueContainer(stack_val), agent=None, is_bot=False
                    )
                    if len(self.table.seats) >= self.max_seats:
                        bot_to_replace = next((p for p in self.table.seats if p.is_bot), None)
                        if bot_to_replace is not None:
                            self._cash_out_bot(bot_to_replace)
                            self.table.seats[self.table.seats.index(bot_to_replace)] = human_player
                        else:
                            self.table.seats.append(human_player)
                    elif saved_idx is not None:
                        insert_at = max(0, min(int(saved_idx), len(self.table.seats)))
                        self.table.seats.insert(insert_at, human_player)
                    else:
                        self.table.seats.append(human_player)

        # 1e. Cash out / eliminate any remaining busted active humans (skip sitting-out humans)
        for uname in list(self.human_seats.keys()):
            info = self.human_seats[uname]
            if info.get("sitting_out"):
                continue
            seat = self._find_seat(uname)
            if seat is None or seat.stack.value <= 0:
                cash_out_amt = seat.stack.value if seat is not None else 0
                if seat is not None:
                    self.table.seats.remove(seat)
                if self.game_type == "tournament":
                    remaining = len(self.table.seats) + sum(
                        1 for u, i in self.human_seats.items() if u != uname and i.get("sitting_out")
                    )
                    self._record_tournament_elimination(uname, is_bot=False, remaining_after=remaining)
                else:
                    self.get_bankroll(uname).deposit_cash_out(
                        cash_out_amt, self.id, self.name
                    )
                del self.human_seats[uname]

        # 2. Manage bots & tournament progression
        reserved_sit_outs = sum(1 for info in self.human_seats.values() if info.get("sitting_out"))
        target_active = max(0, self.max_seats - reserved_sit_outs)
        if self.game_type == "tournament":
            # Advance blind level if timer expired
            self._advance_tournament_blinds_if_due()
            if self.human_only:
                for p in list(self.table.seats):
                    if p.is_bot:
                        self._cash_out_bot(p, refund_tournament_entry=True)
                self.table.seats = [p for p in self.table.seats if not p.is_bot]
            else:
                for p in list(self.table.seats):
                    if not p.is_bot:
                        continue
                    if p.stack.value <= 0:
                        rebought = False
                        if self.allow_rebuy and self.blind_level <= self.late_reg_levels:
                            br = self.get_bot_bankroll(p.name)
                            if br.balance >= self.tournament_buy_in:
                                if self.tournament_buy_in > 0:
                                    br.withdraw_buy_in(
                                        self.tournament_buy_in, self.id, f"{self.name} (Re-entry)"
                                    )
                                    self.prize_pool += self.tournament_buy_in
                                p.stack.value = self.starting_chips
                                rebought = True
                        if not rebought:
                            self.table.seats.remove(p)
                            remaining = len(self.table.seats) + reserved_sit_outs
                            self._record_tournament_elimination(
                                p.name, is_bot=True, remaining_after=remaining
                            )
        elif self.human_only:
            for p in list(self.table.seats):
                if p.is_bot:
                    self._cash_out_bot(p)
            self.table.seats = [p for p in self.table.seats if not p.is_bot]
        else:
            reload_threshold = min(self.default_buy_in // 2, self.big_blind * 25)
            for p in list(self.table.seats):
                if not p.is_bot:
                    continue
                if p.stack.value < reload_threshold:
                    br = self.get_bot_bankroll(p.name)
                    needed = max(0, self.default_buy_in - p.stack.value)
                    reload_amt = min(needed, br.balance)
                    if reload_amt > 0:
                        br.withdraw_buy_in(reload_amt, self.id, self.name)
                        p.stack.value += reload_amt
                if p.stack.value <= 0:
                    self.table.seats.remove(p)

            while len(self.table.seats) < target_active:
                new_bot = self._make_bot()
                if new_bot is None:
                    break
                self.table.seats.append(new_bot)

        # 2b. Apply queued per-bot replacements (outgoing bot cashes out; replacement takes its seat)
        if getattr(self, "pending_bot_replacements", None):
            for old_name, target_name in list(self.pending_bot_replacements.items()):
                seat_idx = next(
                    (i for i, p in enumerate(self.table.seats) if p.is_bot and p.name == old_name),
                    None,
                )
                if seat_idx is None:
                    continue
                old_bot = self.table.seats[seat_idx]
                self._cash_out_bot(
                    old_bot, refund_tournament_entry=(self.game_type == "tournament")
                )
                self.bot_gpu_pending.pop(old_name, None)
                new_bot = self._make_bot(
                    preferred_name=target_name, exclude_names={old_name}
                )
                if new_bot is None and target_name is not None:
                    new_bot = self._make_bot(exclude_names={old_name})
                if new_bot is not None:
                    self.table.seats[seat_idx] = new_bot
                else:
                    self.table.seats.pop(seat_idx)
            self.pending_bot_replacements.clear()

        # 2c. Apply queued per-bot GPU toggles for the following hand
        if self.bot_gpu_pending:
            for p in self.table.seats:
                if p.is_bot and p.name in self.bot_gpu_pending and p.agent is not None:
                    p.agent.use_gpu = bool(self.bot_gpu_pending.pop(p.name))
            # Drop any stale pending entries for bots no longer seated
            active_bots = {p.name for p in self.table.seats if p.is_bot}
            for bname in list(self.bot_gpu_pending.keys()):
                if bname not in active_bots:
                    self.bot_gpu_pending.pop(bname, None)

        # 3. Seat queued human players (cash replaces a bot if full; tournament takes open human seats)
        for uname in list(self.pending_sit_ins.keys()):
            if uname in self.human_seats:
                continue
            bot_to_replace = (
                next((p for p in self.table.seats if p.is_bot), None)
                if self.game_type == "cash"
                else None
            )
            if bot_to_replace is None and len(self.table.seats) >= self.max_seats:
                # Table is completely full; refund queued buy-in
                refund = self.pending_sit_ins.pop(uname)
                self.get_bankroll(uname).deposit_cash_out(refund, self.id, self.name)
                continue

            buy_in = self.pending_sit_ins.pop(uname)
            seat_stack = self.starting_chips if self.game_type == "tournament" else buy_in
            human_player = Player(
                uname, ValueContainer(seat_stack), agent=None, is_bot=False
            )
            if bot_to_replace is not None:
                self._cash_out_bot(bot_to_replace)
                idx = self.table.seats.index(bot_to_replace)
                self.table.seats[idx] = human_player
            else:
                self.table.seats.append(human_player)
            if self.game_type == "tournament":
                self.prize_pool += buy_in
                self.total_entrants += 1
            self.human_seats[uname] = {
                "buy_in": buy_in,
                "pending_leave": False,
                "last_active_at": time.time(),
                "time_bank": DEFAULT_TIME_BANK_SECONDS,
            }

        # 4. Keep table playable (or start/finish tournament based on exact player count)
        if self.game_type == "tournament":
            if self.tournament_status == "registering" and len(self.table.seats) >= self.max_seats:
                self.tournament_status = "running"
                now_ts = time.time()
                self.level_started_at = now_ts
                self.next_level_at = now_ts + self.blind_level_minutes * 60.0
            if (
                self.tournament_status == "running"
                and self.table.hand_number > 0
                and len(self.table.seats) == 1
                and reserved_sit_outs == 0
            ):
                champ = self.table.seats[0]
                self._record_tournament_elimination(champ.name, is_bot=champ.is_bot, remaining_after=0)
                self.tournament_status = "finished"
                self.tournament_winner = champ.name
                self.table.status = "session_over"
                self.table.session_over_reason = f"Tournament Complete — {champ.name} wins!"
                self.paused = True
                self.pause_reason = f"Tournament Complete — {champ.name} wins!"
                self.controller._paused = True
                # Eject winning player from the table before closing & archiving
                self.table.seats.clear()
                self.human_seats.clear()
                return
            if self.tournament_status == "registering":
                self.table.status = "waiting_for_players"
                return

        if self.table.seats:
            self.table.dealer_idx = self.table.dealer_idx % len(self.table.seats)
        else:
            self.table.dealer_idx = 0
        if len(self.table.seats) < 2:
            self.table.status = "waiting_for_players"
        elif self.table.status in ("session_over", "waiting_for_players"):
            self.table.status = "between_hands"
            self.table.session_over_reason = None

    async def _on_engine_event(self, event: dict):
        etype = event.get("type")
        if etype == "HAND_STARTED":
            self.stats_tracker.on_hand_started(
                event.get("hand_id", ""), event.get("players", [])
            )
        elif etype == "PLAYER_ACTED":
            hand = self.table.current_hand
            faced_bet = False
            if hand is not None:
                prev_highest = max(
                    (p.curbet for p in hand.players if isinstance(p.curbet, int)),
                    default=0,
                )
                faced_bet = prev_highest > 0 and event.get("action") in ("Fold", "Call", "Raise", "MinRaise", "AllIn")
            self.stats_tracker.on_player_acted(
                hand_id=event.get("hand_id", ""),
                street=event.get("street", "PreFlop"),
                player_name=event.get("player", ""),
                action=event.get("action", ""),
                faced_bet=faced_bet,
            )
            if bot_chat_llm.is_ready() and not self.is_simulation and not self.paused:
                self._maybe_schedule_bot_chat_for_action(event, hand)

        if etype == "SESSION_UPDATED":
            hand = self.table.current_hand
            if hand is not None and hand.id != self._last_recorded_hand_id:
                self._last_recorded_hand_id = hand.id
                all_p = list(hand.players) + list(hand.folded_players)
                hand_dict = hand.to_dict(viewer=None)
                rake_amt = int(getattr(hand, "rake_taken", 0) or 0)
                payout_sum = sum(p.hand_winnings for p in all_p)
                gross_pot = (payout_sum + rake_amt) if payout_sum > 0 else hand_dict["pot_total"]
                if rake_amt > 0 and self.game_type == "cash" and not self.is_simulation:
                    self.rake_total += rake_amt
                    self.raked_hands += 1
                    self.rake_history.append(
                        {
                            "ts": round(time.time(), 2),
                            "hand_number": self.table.hand_number,
                            "pot": gross_pot,
                            "rake": rake_amt,
                            "rake_pct": self.rake_pct,
                            "rake_cap": self.rake_cap,
                        }
                    )
                    if len(self.rake_history) > 5000:
                        self.rake_history = self.rake_history[-5000:]
                # Archive full hand history on the table for admin review
                self.hand_archive.append(
                    {
                        "hand_number": self.table.hand_number,
                        "hand_id": hand.id,
                        "started_at": getattr(hand, "started_at", None),
                        "timestamp": round(time.time(), 3),
                        "board": hand_dict["board"],
                        "pot_total": gross_pot,
                        "rake": rake_amt,
                        "showdown": hand_dict["showdown"],
                        "players": [
                            {
                                "name": p.name,
                                "is_bot": p.is_bot,
                                "position": (p.position or "").strip(),
                                "starting_stack": p.starting_stack,
                                "ending_stack": p.stack.value,
                                "won": p.hand_winnings,
                                "net": p.stack.value - p.starting_stack,
                                "cards": _shown_cards_for_history(hand, p),
                                "folded": p.curbet == "Fold",
                            }
                            for p in all_p
                        ],
                        "history": [list(entry) for entry in hand.history],
                        "history_timestamps": list(getattr(hand, "history_timestamps", [])),
                    }
                )
                self.hand_archive = self.hand_archive[-500:]

                needs_cleanup = False
                for p in all_p:
                    if not p.is_bot:
                        if self.game_type != "tournament":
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
                        if (info and info["pending_leave"]) or (
                            self.game_type != "tournament" and p.stack.value <= 0
                        ):
                            needs_cleanup = True
                if needs_cleanup:
                    async with self.controller.lock:
                        self._prepare_seats_for_next_hand()

                if bot_chat_llm.is_ready() and not self.is_simulation and not self.paused:
                    self._maybe_schedule_bot_chat_for_hand(hand, all_p, gross_pot)

        await self.on_broadcast(self.id, event)

    async def _maybe_emit_tournament_finished(self) -> bool:
        if (
            self.game_type == "tournament"
            and self.tournament_status == "finished"
            and not self._tournament_finish_emitted
        ):
            self._tournament_finish_emitted = True
            await self.on_broadcast(
                self.id,
                {
                    "type": "TOURNAMENT_FINISHED",
                    "table_id": self.id,
                    "table_name": self.name,
                    "winner": self.tournament_winner,
                },
            )
            return True
        return False

    def start_autonomous_loop(self):
        if not self._running:
            self._running = True
            self._auto_loop_task = asyncio.create_task(self._run_loop())

    async def pause(self, reason: str = "Waiting for player to return"):
        now_ts = time.time()
        if not self.paused:
            if self.game_type == "tournament" and self.tournament_status == "running":
                self._paused_level_remaining = max(0.0, self.next_level_at - now_ts)
            for info in self.human_seats.values():
                if info.get("sitting_out") and info.get("sit_out_until"):
                    info["sit_out_remaining"] = max(0.0, info["sit_out_until"] - now_ts)
                elif info.get("last_active_at") is not None:
                    info["idle_elapsed"] = max(0.0, now_ts - info["last_active_at"])
        self.paused = True
        self.pause_reason = reason
        await self.controller.pause()
        await self.on_broadcast(
            self.id,
            {"type": "TABLE_PAUSED", "table_id": self.id, "reason": reason},
        )

    async def resume(self):
        if not self.paused or self.admin_frozen:
            return
        now_ts = time.time()
        if self._paused_level_remaining is not None:
            self.next_level_at = now_ts + self._paused_level_remaining
            self._paused_level_remaining = None
        for info in self.human_seats.values():
            rem = info.pop("sit_out_remaining", None)
            if rem is not None and info.get("sitting_out"):
                info["sit_out_until"] = now_ts + rem
            idle_elapsed = info.pop("idle_elapsed", None)
            if idle_elapsed is not None and not info.get("sitting_out"):
                info["last_active_at"] = now_ts - idle_elapsed
        self.paused = False
        self.pause_reason = None
        await self.controller.resume()
        await self.on_broadcast(
            self.id, {"type": "TABLE_RESUMED", "table_id": self.id}
        )

    async def _wait_between_hands(self):
        """Wait `self.between_hand_delay` seconds of unpaused time after any hand ends."""
        if self.between_hand_delay <= 0:
            return
        waited = 0.0
        last_tick = time.monotonic()
        while self._running and waited < self.between_hand_delay:
            remaining = self.between_hand_delay - waited
            await asyncio.sleep(min(0.15, remaining))
            now = time.monotonic()
            if not self.paused:
                waited += max(0.0, now - last_tick)
                changed = False
                async with self.controller.lock:
                    if self._expire_sit_outs():
                        changed = True
                    if self._process_cash_inactivity_timers():
                        changed = True
                if changed:
                    await self.on_broadcast(
                        self.id, {"type": "SEAT_UPDATED", "table_id": self.id}
                    )
            last_tick = now

    async def _run_loop(self):
        if self.is_simulation:
            # Give the admin's UI a brief beat to open & focus the table before dealing
            if self.between_hand_delay > 0:
                await asyncio.sleep(0.85)
        try:
            if not self.paused:
                hand = self.table.current_hand
                if hand is not None and hand.phase in ("WAITING_FOR_ACTION", "RUNOUT"):
                    await self.controller.resume()

            while self._running:
                try:
                    if self.paused:
                        await asyncio.sleep(0.15)
                        continue

                    hand_in_progress = False
                    should_deal = False
                    cleared_to_wait = False
                    async with self.controller.lock:
                        if not self.paused:
                            hand = self.table.current_hand
                            if hand is not None and hand.phase != "HAND_OVER":
                                hand_in_progress = True
                            else:
                                if not self.is_simulation:
                                    self._prepare_seats_for_next_hand()
                                if len(self.table.seats) >= 2 and (
                                    self.game_type != "tournament"
                                    or self.tournament_status == "running"
                                ):
                                    should_deal = True
                                elif hand is not None and hand.phase == "HAND_OVER":
                                    self.table.current_hand = None
                                    cleared_to_wait = True

                    if await self._maybe_emit_tournament_finished():
                        break

                    if cleared_to_wait:
                        await self.on_broadcast(
                            self.id,
                            {"type": "SEAT_UPDATED", "table_id": self.id},
                        )

                    if not hand_in_progress:
                        if self.pending_close:
                            await self.on_broadcast(
                                self.id,
                                {
                                    "type": "TABLE_CLOSE_READY",
                                    "table_id": self.id,
                                    "table_name": self.name,
                                    "closed_by": self.pending_close_by,
                                },
                            )
                            break
                        if not should_deal:
                            changed = False
                            async with self.controller.lock:
                                if self._expire_sit_outs():
                                    changed = True
                                if self._process_cash_inactivity_timers():
                                    changed = True
                            if changed:
                                await self.on_broadcast(
                                    self.id,
                                    {"type": "SEAT_UPDATED", "table_id": self.id},
                                )
                            await asyncio.sleep(0.2)
                            continue
                        await self.controller.start_next_hand()

                    while self._running:
                        if self.paused:
                            await asyncio.sleep(0.15)
                            continue
                        expired_now = False
                        async with self.controller.lock:
                            expired_now = self._expire_sit_outs()
                            if self._process_cash_inactivity_timers():
                                expired_now = True
                        if expired_now:
                            await self.on_broadcast(
                                self.id, {"type": "SEAT_UPDATED", "table_id": self.id}
                            )
                        hand = self.table.current_hand
                        if hand is None or hand.phase == "HAND_OVER":
                            break
                        await asyncio.sleep(0.15)

                    if not self._running:
                        break

                    await self._wait_between_hands()

                    if self.pending_close:
                        await self.on_broadcast(
                            self.id,
                            {
                                "type": "TABLE_CLOSE_READY",
                                "table_id": self.id,
                                "table_name": self.name,
                                "closed_by": self.pending_close_by,
                            },
                        )
                        break

                    if self.is_simulation:
                        async with self.controller.lock:
                            self.simulation_finished = True
                            self.paused = True
                            self.pause_reason = "Simulation complete"
                            self.controller._paused = True
                        await self.on_broadcast(
                            self.id,
                            {"type": "SEAT_UPDATED", "table_id": self.id},
                        )
                        continue
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.exception("Error in LiveTable._run_loop for table %s", self.id)
                    await asyncio.sleep(0.5)
        except asyncio.CancelledError:
            return

    async def replay_simulation(self):
        """Reset fake players and replay the simulation script from the start."""
        if not self.is_simulation or self.simulation_id not in SIMULATION_SCENARIOS:
            raise InvalidActionError("Not a simulation table")
        sim_cfg = SIMULATION_SCENARIOS[self.simulation_id]
        sim_delay = sim_cfg.get("action_delay", (0.75, 0.85)) if self.bot_delay else (0.0, 0.0)
        async with self.controller.lock:
            seats = [
                Player(
                    pname,
                    ValueContainer(int(sim_cfg["starting_stack"])),
                    agent=ScriptedSimBot(sim_cfg["script_fn"], delay=sim_delay),
                    is_bot=True,
                )
                for pname in sim_cfg["player_names"]
            ]
            self.table.seats = seats
            self.table.dealer_idx = 0
            self.table.current_hand = None
            self.table.status = "between_hands"
            self.table.session_over_reason = None
            self.simulation_finished = False
            self.paused = False
            self.pause_reason = None
            self.controller._paused = False
        await self.on_broadcast(
            self.id, {"type": "SEAT_UPDATED", "table_id": self.id}
        )

    async def sit_in(self, username: str, buy_in: Optional[int] = None):
        if self.is_simulation:
            raise InvalidActionError("Cannot sit in at an animation simulation table")
        if self.pending_close:
            raise InvalidActionError(f"{self.name} is closing after this hand")
        if self.game_type == "tournament":
            if self.tournament_status == "finished":
                raise InvalidActionError("This tournament has already finished")
            if self.tournament_status != "registering":
                raise InvalidActionError("Tournament is full and already running")
            amount = self.tournament_buy_in
        else:
            amount = self.default_buy_in if buy_in is None else int(buy_in)
            if amount < self.min_buy_in or amount > self.max_buy_in:
                raise InvalidActionError(
                    f"Buy-in for {self.name} must be between ${self.min_buy_in} and ${self.max_buy_in}"
                )

        async with self.controller.lock:
            if username in self.human_seats or username in self.pending_sit_ins:
                raise InvalidActionError(f"Already seated at {self.name}")
            occupied = (
                len(self.table.seats) + len(self.pending_sit_ins)
                if self.game_type == "tournament"
                else len(self.human_seats) + len(self.pending_sit_ins)
            )
            if occupied >= self.max_seats:
                raise InvalidActionError(f"{self.name} is full")
            if amount > 0:
                self.get_bankroll(username).withdraw_buy_in(amount, self.id, self.name)
            self.pending_sit_ins[username] = amount

            hand = self.table.current_hand
            if hand is None or hand.phase == "HAND_OVER":
                self._prepare_seats_for_next_hand()

        await self.on_broadcast(
            self.id, {"type": "SEAT_UPDATED", "table_id": self.id, "player": username}
        )

    async def add_chips(self, username: str, amount: int):
        """Queue additional chips from the player's bankroll to be added before the next hand."""
        if self.game_type == "tournament":
            raise InvalidActionError("Chip top-ups are not allowed in tournament tables")
        if self.pending_close:
            raise InvalidActionError(f"{self.name} is closing after this hand")
        if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
            raise InvalidActionError("Top-up amount must be a positive integer")

        async with self.controller.lock:
            info = self.human_seats.get(username)
            if info is None:
                raise InvalidActionError(f"You must be seated at {self.name} to add chips")
            if info.get("pending_leave"):
                raise InvalidActionError("Cannot add chips while leaving the table")

            seat = self._find_seat(username)
            in_hand = self._find_in_hand(username)
            if info.get("sitting_out"):
                cur_stack = int(info.get("sit_out_stack", 0))
            elif seat is not None:
                cur_stack = seat.stack.value
            elif in_hand is not None:
                cur_stack = in_hand.stack.value
            else:
                cur_stack = 0
            already_queued = self.pending_top_ups.get(username, 0)
            if cur_stack + already_queued + amount > self.max_buy_in:
                allowed = max(0, self.max_buy_in - cur_stack - already_queued)
                raise InvalidActionError(
                    f"Cannot exceed table max buy-in of ${self.max_buy_in} (max add: ${allowed})"
                )

            self.get_bankroll(username).withdraw_buy_in(amount, self.id, self.name)
            self.pending_top_ups[username] = already_queued + amount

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

            if self.game_type == "tournament" and self.tournament_status != "registering":
                raise InvalidActionError(
                    "You cannot leave a running tournament — mark yourself Absent to passively Check/Fold while blinds are posted."
                )

            hand = self.table.current_hand
            me_in_hand = self._find_in_hand(username)
            hand_live = hand is not None and hand.phase != "HAND_OVER"
            can_leave_now = (
                not hand_live
                or me_in_hand is None
                or me_in_hand.curbet == "Fold"
            )

            self.human_seats[username]["pending_leave"] = True
            if not hand_live:
                self._prepare_seats_for_next_hand()
            elif can_leave_now or self.human_seats[username].get("sitting_out"):
                # Mid-hand leave for a folded or sitting-out player: cash out ONLY this player
                # so active/all-in players in the live hand are never touched.
                info = self.human_seats.pop(username)
                seat = self._find_seat(username)
                if info.get("sitting_out"):
                    cash_out = int(info.get("sit_out_stack", 0))
                else:
                    cash_out = seat.stack.value if seat is not None else 0
                if seat is not None:
                    self.table.seats.remove(seat)
                refund_top = self.pending_top_ups.pop(username, 0)
                if self.game_type == "tournament":
                    if self.tournament_status == "registering":
                        entry_fee = int(info.get("buy_in", self.tournament_buy_in))
                        if entry_fee > 0:
                            self.get_bankroll(username).deposit_cash_out(
                                entry_fee, self.id, f"{self.name} (Entry Refund)"
                            )
                        self.prize_pool = max(0, self.prize_pool - entry_fee)
                        self.total_entrants = max(0, self.total_entrants - 1)
                else:
                    total_out = cash_out + refund_top
                    if total_out > 0:
                        self.get_bankroll(username).deposit_cash_out(
                            total_out, self.id, self.name
                        )

        if await self._maybe_emit_tournament_finished():
            return

        await self.on_broadcast(
            self.id, {"type": "SEAT_UPDATED", "table_id": self.id, "player": username}
        )

    def is_user_absent(self, username: str) -> bool:
        info = self.human_seats.get(username)
        if not info:
            return False
        if self.game_type == "tournament":
            return bool(info.get("absent"))
        return bool(info.get("pending_sit_out") and info.get("auto_sit_out"))

    async def set_absent(self, username: str, absent: bool, auto: bool = False):
        """Toggle passive Absent mode in a tournament (always posts blinds, passively checks/folds turns)."""
        if self.game_type != "tournament":
            raise InvalidActionError("Absent mode is only used in tournaments")
        async with self.controller.lock:
            info = self.human_seats.get(username)
            if info is None:
                raise InvalidActionError(f"Not seated at {self.name}")
            desired = bool(absent)
            info["absent"] = desired
            info["auto_absent"] = bool(auto) if desired else False
            self.controller._sync_turn_timer()

        await self.on_broadcast(
            self.id, {"type": "SEAT_UPDATED", "table_id": self.id, "player": username}
        )

    async def sit_out(self, username: str, auto: bool = False):
        """Sit out while holding the player's seat & chips at the table for 10 minutes."""
        if self.game_type == "tournament":
            raise InvalidActionError(
                "You cannot sit out in a tournament — blinds are always posted and timed-out turns auto-fold."
            )
        async with self.controller.lock:
            info = self.human_seats.get(username)
            if info is None:
                raise InvalidActionError(f"Not seated at {self.name}")
            if info.get("pending_leave"):
                raise InvalidActionError("Already leaving the table")
            if info.get("sitting_out"):
                return
            self._apply_sit_out_locked(username, auto=auto)

        await self.on_broadcast(
            self.id, {"type": "SEAT_UPDATED", "table_id": self.id, "player": username}
        )

    async def sit_back_in(self, username: str):
        """Return to active play from sit-out (or cancel a pending sit-out)."""
        async with self.controller.lock:
            info = self.human_seats.get(username)
            if info is None:
                raise InvalidActionError(f"Not seated at {self.name}")
            if info.get("pending_sit_out") and not info.get("sitting_out"):
                info["pending_sit_out"] = False
                info.pop("auto_sit_out", None)
                info["last_active_at"] = time.time()
                self.controller._sync_turn_timer()
            elif info.get("sitting_out"):
                info["pending_return"] = True
                info["last_active_at"] = time.time()
                hand = self.table.current_hand
                if hand is None or hand.phase == "HAND_OVER":
                    self._prepare_seats_for_next_hand()
            else:
                return

        await self.on_broadcast(
            self.id, {"type": "SEAT_UPDATED", "table_id": self.id, "player": username}
        )

    async def set_show_cards(self, username: str, show: bool):
        """Allow an active player / aggressor to opt in to revealing hole cards at hand end (even on fold-out)."""
        async with self.controller.lock:
            hand = self.table.current_hand
            if hand is None:
                return
            me_in_hand = self._find_in_hand(username)
            if me_in_hand is None:
                raise InvalidActionError("Not in the current hand")
            if not hasattr(hand, "voluntary_show_players"):
                hand.voluntary_show_players = set()
            if show:
                hand.voluntary_show_players.add(username)
                # If the hand already finished & archived, record the newly shown cards
                if hand.phase == "HAND_OVER" and me_in_hand.cards:
                    shown = [f"{c.rank}{c.suit}" for c in me_in_hand.cards]
                    for arch in reversed(self.hand_archive):
                        if arch.get("hand_id") == hand.id:
                            for ap in arch.get("players", []):
                                if ap.get("name") == username:
                                    ap["cards"] = shown
                                    break
                            break
            else:
                hand.voluntary_show_players.discard(username)

        await self.on_broadcast(
            self.id, {"type": "SEAT_UPDATED", "table_id": self.id, "player": username}
        )

    async def replace_bot(
        self, old_bot_name: str, new_bot_name: Optional[str] = None
    ) -> dict:
        """Replace a seated bot with another bot (or random) on the next hand, or immediately between hands."""
        if self.is_simulation:
            raise InvalidActionError("Cannot replace bots in a scripted simulation")
        if self.game_type == "tournament" and self.tournament_status != "registering":
            raise InvalidActionError("Cannot replace bots in a running tournament")
        clean_old = (old_bot_name or "").strip()
        clean_new = (new_bot_name or "").strip() or None
        if clean_new is not None and clean_new not in BOT_NAMES:
            raise InvalidActionError(f"Unknown bot: {clean_new!r}")
        if clean_new == clean_old:
            raise InvalidActionError("Replacement bot must be different from the current bot")

        async with self.controller.lock:
            seat_idx = next(
                (i for i, p in enumerate(self.table.seats) if p.is_bot and p.name == clean_old),
                None,
            )
            if seat_idx is None:
                raise InvalidActionError(f"Bot '{clean_old}' is not seated at this table")

            if clean_new is not None:
                seated_names = {p.name for p in self.table.seats}
                if clean_new in seated_names:
                    raise InvalidActionError(f"Bot '{clean_new}' is already seated at this table")
                queued_targets = {
                    v for k, v in getattr(self, "pending_bot_replacements", {}).items()
                    if k != clean_old and v is not None
                }
                if clean_new in queued_targets:
                    raise InvalidActionError(f"Bot '{clean_new}' is already queued for another seat")
                min_needed = self.tournament_buy_in if self.game_type == "tournament" else self.min_buy_in
                if self.get_bot_bankroll(clean_new).balance < min_needed:
                    raise InvalidActionError(f"Bot '{clean_new}' does not have enough bankroll for this table")

            hand = self.table.current_hand
            in_active_hand = hand is not None and hand.phase != "HAND_OVER"
            if not in_active_hand:
                old_bot = self.table.seats[seat_idx]
                self._cash_out_bot(
                    old_bot, refund_tournament_entry=(self.game_type == "tournament")
                )
                self.bot_gpu_pending.pop(clean_old, None)
                self.pending_bot_replacements.pop(clean_old, None)
                new_bot = self._make_bot(
                    preferred_name=clean_new, exclude_names={clean_old}
                )
                if new_bot is None:
                    self.table.seats.pop(seat_idx)
                    raise InvalidActionError("No eligible replacement bot available")
                self.table.seats[seat_idx] = new_bot
                await self.on_broadcast(
                    self.id, {"type": "SEAT_UPDATED", "table_id": self.id, "player": new_bot.name}
                )
                return {
                    "pending": False,
                    "old_bot": clean_old,
                    "new_bot": new_bot.name,
                }

            self.pending_bot_replacements[clean_old] = clean_new
            await self.on_broadcast(
                self.id, {"type": "SEAT_UPDATED", "table_id": self.id, "player": clean_old}
            )
            return {
                "pending": True,
                "old_bot": clean_old,
                "new_bot": clean_new or "a random bot",
            }

    async def kick_bots(self) -> dict:
        """Convert this table to human-only so all bots are kicked out on the next hand (or immediately if between hands)."""
        if self.game_type == "tournament" and self.tournament_status != "registering":
            raise InvalidActionError("Cannot kick bots from a running tournament")
        async with self.controller.lock:
            self.human_only = True
            hand = self.table.current_hand
            in_active_hand = hand is not None and hand.phase != "HAND_OVER"
            if in_active_hand:
                pending_bots = sum(1 for p in self.table.seats if p.is_bot)
                result = {"removed_now": 0, "pending": pending_bots, "human_only": True}
            else:
                removed = sum(1 for p in self.table.seats if p.is_bot)
                self._prepare_seats_for_next_hand()
                result = {"removed_now": removed, "pending": 0, "human_only": True}

        await self.on_broadcast(
            self.id, {"type": "BOTS_KICKED", "table_id": self.id, **result}
        )
        return result

    async def set_bot_gpu(self, bot_name: str, enabled: bool) -> dict:
        """Queue GPU optimization toggle for a specific bot to take effect on the following hand."""
        desired = bool(enabled)
        if desired and not is_gpu_available():
            raise InvalidActionError(
                "GPU acceleration is unavailable on this server (CUDA/PyTorch not detected)"
            )
        async with self.controller.lock:
            seat = self._find_seat(bot_name)
            if seat is None or not seat.is_bot or seat.agent is None:
                raise InvalidActionError(f"Bot '{bot_name}' is not seated at {self.name}")
            cur_gpu = bool(getattr(seat.agent, "use_gpu", False))
            if desired == cur_gpu:
                self.bot_gpu_pending.pop(bot_name, None)
                pending = None
            else:
                self.bot_gpu_pending[bot_name] = desired
                pending = desired
            result = {
                "bot_name": bot_name,
                "gpu_enabled": cur_gpu,
                "gpu_pending": pending,
            }

        await self.on_broadcast(
            self.id, {"type": "BOT_GPU_UPDATED", "table_id": self.id, **result}
        )
        return result

    async def set_full_gpu(self, enabled: bool) -> dict:
        """Toggle full-GPU mode for all bots at this table (takes effect on the following hand)."""
        desired = bool(enabled)
        if desired and not is_gpu_available():
            raise InvalidActionError(
                "GPU acceleration is unavailable on this server (CUDA/PyTorch not detected)"
            )
        async with self.controller.lock:
            self.full_gpu = desired
            affected = 0
            for p in self.table.seats:
                if p.is_bot and p.agent is not None:
                    cur_gpu = bool(getattr(p.agent, "use_gpu", False))
                    if desired == cur_gpu:
                        self.bot_gpu_pending.pop(p.name, None)
                    else:
                        self.bot_gpu_pending[p.name] = desired
                        affected += 1
            result = {
                "full_gpu": self.full_gpu,
                "affected_bots": affected,
            }

        await self.on_broadcast(
            self.id, {"type": "TABLE_GPU_UPDATED", "table_id": self.id, **result}
        )
        return result

    async def set_rake(self, rake_pct: float, rake_cap: int) -> dict:
        """Admin: update rake percentage and dollar cap for a cash table (takes effect next hand)."""
        if self.game_type != "cash" or self.is_simulation:
            raise InvalidActionError("Rake can only be configured on cash tables")
        if isinstance(rake_pct, bool) or not isinstance(rake_pct, (int, float)):
            raise InvalidActionError("Rake percentage must be a number")
        if isinstance(rake_cap, bool) or not isinstance(rake_cap, int):
            raise InvalidActionError("Rake cap must be an integer")
        pct = round(float(rake_pct), 2)
        if pct < 0.0 or pct > MAX_RAKE_PCT:
            raise InvalidActionError(f"Rake percentage must be between 0% and {MAX_RAKE_PCT:g}%")
        if rake_cap < 0 or rake_cap > 1000000:
            raise InvalidActionError("Rake cap must be between $0 (no cap) and $1,000,000")

        async with self.controller.lock:
            self.rake_pct = pct
            self.rake_cap = int(rake_cap)
            self.table.rake_pct = self.rake_pct
            self.table.rake_cap = self.rake_cap
            result = {
                "rake_pct": self.rake_pct,
                "rake_cap": self.rake_cap,
            }

        await self.on_broadcast(
            self.id, {"type": "TABLE_RAKE_UPDATED", "table_id": self.id, **result}
        )
        return result

    def add_chat_message(
        self,
        username: str,
        text: str,
        display_name: Optional[str] = None,
        is_admin: bool = False,
    ) -> dict:
        """Append a sanitized per-table chat message with lightweight anti-spam throttling."""
        clean = " ".join(str(text or "").split()).strip()
        if not clean:
            raise InvalidActionError("Chat message cannot be empty")
        if len(clean) > 240:
            clean = clean[:240]
        now = time.time()
        last_ts = self._chat_last_sent.get(username, 0.0)
        if now - last_ts < 0.5:
            raise InvalidActionError("Please wait a moment before sending another message")
        self._chat_last_sent[username] = now

        msg = {
            "id": f"{int(now * 1000)}-{len(self.chat_messages)}",
            "ts": round(now, 2),
            "user": username,
            "display_name": (display_name or username).strip() or username,
            "is_admin": bool(is_admin),
            "seated": username in self.human_seats,
            "text": clean,
        }
        self.chat_messages.append(msg)
        if len(self.chat_messages) > 100:
            self.chat_messages = self.chat_messages[-100:]
        return msg

    def clear_chat(self):
        self.chat_messages.clear()

    def add_bot_chat_message(self, bot_name: str, text: str) -> dict:
        clean = " ".join(str(text or "").split()).strip()[:200]
        now = time.time()
        msg = {
            "id": f"bot-{int(now * 1000)}-{len(self.chat_messages)}",
            "ts": round(now, 2),
            "user": bot_name,
            "display_name": bot_name,
            "is_admin": False,
            "is_bot": True,
            "seated": True,
            "text": clean,
        }
        self.chat_messages.append(msg)
        if len(self.chat_messages) > 100:
            self.chat_messages = self.chat_messages[-100:]
        return msg

    async def _emit_bot_chat(
        self,
        bot_name: str,
        context_prompt: str,
        delay: float = 1.8,
        allow_followup: bool = False,
    ):
        try:
            if delay > 0:
                await asyncio.sleep(delay)
            if not self._running or self.paused or not bot_chat_llm.is_ready():
                return
            line = await bot_chat_llm.generate_chat_line(bot_name, context_prompt)
            if not line or not self._running or self.paused:
                return
            msg = self.add_bot_chat_message(bot_name, line)
            await self.on_broadcast(
                self.id,
                {"type": "TABLE_CHAT", "table_id": self.id, "message": msg},
            )
            if allow_followup and random.random() < 0.52:
                other_bots = [p.name for p in self.table.seats if p.is_bot and p.name != bot_name]
                if other_bots:
                    responder = random.choice(other_bots)
                    followup_prompt = (
                        f"Table: {self.name} ({self._blinds_label()} {self.game_type}).\n"
                        f"{bot_name} just said in table chat: \"{line}\"\n"
                        f"Chirp back at {bot_name} in character — needle, roast, or react bluntly in one short line."
                    )
                    asyncio.create_task(
                        self._emit_bot_chat(
                            responder,
                            followup_prompt,
                            delay=random.uniform(3.0, 5.8),
                            allow_followup=False,
                        )
                    )
        except asyncio.CancelledError:
            return
        except Exception:
            logger.exception("Failed emitting bot chat for %s on %s", bot_name, self.id)

    def _maybe_schedule_bot_chat_for_action(self, event: dict, hand):
        """Mid-hand bot reactions to All-In shoves or big raises."""
        if hand is None:
            return
        action = event.get("action")
        amount = int(event.get("amount") or 0)
        actor_name = event.get("player", "")
        is_allin = action == "AllIn"
        is_huge_raise = action in ("Raise", "Bet") and amount >= self.big_blind * 8
        if not (is_allin or is_huge_raise):
            return
        now = time.time()
        if now - self._last_bot_chat_at < 10.0:
            return
        prob = 0.58 if is_allin else 0.28
        if random.random() > prob:
            return
        # Pick another bot still in the hand (or any other seated bot) to react
        candidates = [
            p.name
            for p in hand.players
            if p.is_bot and p.name != actor_name and p.curbet != "Fold"
        ]
        if not candidates:
            candidates = [p.name for p in self.table.seats if p.is_bot and p.name != actor_name]
        if not candidates:
            return
        chosen = random.choice(candidates)
        self._last_bot_chat_at = now
        street = event.get("street", "PreFlop")
        pot_total = int(event.get("pot_total") or 0)
        board_str = " ".join(str(c) for c in hand.comcards) if hand.comcards else "preflop"
        act_desc = f"went ALL-IN for {amount}" if is_allin else f"fired a huge {action.lower()} of {amount}"
        prompt = (
            f"Table: {self.name} ({self._blinds_label()} {self.game_type}). "
            f"Mid-hand on {street} (board: {board_str}, pot: {pot_total}), "
            f"{actor_name} just {act_desc}!\n"
            f"React in character with one sharp, unfiltered poker table remark."
        )
        asyncio.create_task(
            self._emit_bot_chat(chosen, prompt, delay=random.uniform(1.8, 3.8), allow_followup=is_allin)
        )

    def _maybe_schedule_bot_chat_for_hand(self, hand, all_p, gross_pot: int):
        now = time.time()
        if now - self._last_bot_chat_at < 10.0:
            return
        bots_in_hand = [p for p in all_p if p.is_bot]
        if not bots_in_hand:
            return
        is_showdown = not hand.over and bool(hand.showdown_entries)
        voluntary_show = set(getattr(hand, "voluntary_show_players", set()) or set())
        big_pot = gross_pot >= self.big_blind * 10
        prob = 0.65 if voluntary_show else (0.58 if (is_showdown or big_pot) else 0.24)
        if random.random() > prob:
            return

        winners = [p for p in all_p if p.hand_winnings > 0]
        winner_bots = [p for p in winners if p.is_bot]
        chosen = random.choice(winner_bots) if (winner_bots and random.random() < 0.65) else random.choice(bots_in_hand)
        self._last_bot_chat_at = now

        board_str = " ".join(str(c) for c in hand.comcards) if hand.comcards else "preflop (no board)"
        winner_names = ", ".join(p.name for p in winners) or "none"
        outcome = "showdown" if is_showdown else "everyone else folded"
        bot_role = "You won the pot" if chosen.hand_winnings > 0 else ("You folded" if chosen.curbet == "Fold" else "You lost at showdown")

        # Include strictly public showdown hand ranks and voluntarily shown cards
        shown_details = []
        if is_showdown:
            for p_obj, rank_name, _best_five in hand.showdown_entries:
                cards_txt = " ".join(str(c) for c in p_obj.cards)
                shown_details.append(f"{p_obj.name} showed {cards_txt} ({rank_name})")
        elif voluntary_show:
            for p_obj in all_p:
                if p_obj.name in voluntary_show and p_obj.cards:
                    cards_txt = " ".join(str(c) for c in p_obj.cards)
                    shown_details.append(f"{p_obj.name} voluntarily flashed {cards_txt} after everyone folded")

        recent_chat = "\n".join(
            f"{m.get('display_name', m.get('user'))}: {m.get('text')}"
            for m in self.chat_messages[-3:]
        )
        prompt = (
            f"Table: {self.name} ({self._blinds_label()} {self.game_type}). "
            f"Hand #{self.table.hand_number} just ended ({outcome}). "
            f"Board: {board_str}. Pot: {gross_pot}. Winner(s): {winner_names}. "
            f"{bot_role}."
            + (f"\nPublicly shown hands: {'; '.join(shown_details)}." if shown_details else "")
            + (f"\nRecent chat:\n{recent_chat}" if recent_chat else "")
            + "\nWrite one brief, in-character table chat remark reacting specifically to the hand."
        )
        asyncio.create_task(
            self._emit_bot_chat(
                chosen.name,
                prompt,
                delay=random.uniform(2.5, 5.5),
                allow_followup=bool(is_showdown or big_pot or voluntary_show),
            )
        )

    def maybe_schedule_bot_reply_to_chat(self, sender_name: str, text: str):
        if not bot_chat_llm.is_ready() or self.is_simulation or self.paused:
            return
        seated_bots = [p for p in self.table.seats if p.is_bot]
        if not seated_bots:
            return
        now = time.time()
        lower = text.lower()
        mentioned = [b for b in seated_bots if b.name.lower() in lower]
        if mentioned:
            # Always respond when directly addressed by name (short 3s cooldown for back-and-forth)
            if now - self._last_bot_chat_at < 3.0:
                return
            chosen = random.choice(mentioned)
            direct_instruction = (
                f"{sender_name} just addressed you directly in table chat: \"{text}\"\n"
                f"Fire back at {sender_name} in character — banter, needle, or clap back bluntly."
            )
        else:
            if now - self._last_bot_chat_at < 4.5:
                return
            if random.random() > 0.80:
                return
            chosen = random.choice(seated_bots)
            direct_instruction = (
                f"{sender_name} just said in table chat: \"{text}\"\n"
                f"Chirp back at {sender_name} in character with one sharp poker table chat line."
            )
        self._last_bot_chat_at = now
        recent_chat = "\n".join(
            f"{m.get('display_name', m.get('user'))}: {m.get('text')}"
            for m in self.chat_messages[-4:]
        )
        prompt = (
            f"Table: {self.name} ({self._blinds_label()} {self.game_type}).\n"
            + (f"Recent chat:\n{recent_chat}\n" if recent_chat else "")
            + direct_instruction
        )
        asyncio.create_task(
            self._emit_bot_chat(
                chosen.name,
                prompt,
                delay=random.uniform(3.0, 6.8),
                allow_followup=True,
            )
        )

    def get_rake_stats(self) -> dict:
        """Compute comprehensive rake & uptime analytics for admin inspection."""
        from datetime import datetime, timezone

        now = time.time()
        uptime_seconds = max(0.0, now - self.created_at)
        eff_hours = max(uptime_seconds / 3600.0, 1.0 / 60.0)
        total_hands = self.table.hand_number
        avg_per_hand = round(self.rake_total / total_hands, 2) if total_hands > 0 else 0.0
        avg_per_raked_hand = round(self.rake_total / self.raked_hands, 2) if self.raked_hands > 0 else 0.0
        avg_hourly = round(self.rake_total / eff_hours, 2) if self.rake_total > 0 else 0.0
        avg_daily = round(avg_hourly * 24.0, 2) if self.rake_total > 0 else 0.0

        last_1h_rake = 0
        last_24h_rake = 0
        last_7d_rake = 0
        by_day: Dict[str, dict] = {}
        for entry in self.rake_history:
            ts = float(entry.get("ts", 0))
            amt = int(entry.get("rake", 0))
            age = now - ts
            if age <= 3600:
                last_1h_rake += amt
            if age <= 86400:
                last_24h_rake += amt
            if age <= 7 * 86400:
                last_7d_rake += amt
            day_key = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
            bucket = by_day.get(day_key)
            if bucket is None:
                bucket = {"date": day_key, "rake": 0, "hands": 0}
                by_day[day_key] = bucket
            bucket["rake"] += amt
            bucket["hands"] += 1

        daily_breakdown = sorted(by_day.values(), key=lambda x: x["date"], reverse=True)[:14]
        recent_rakes = list(reversed(self.rake_history[-20:]))

        return {
            "table_id": self.id,
            "table_name": self.name,
            "game_type": self.game_type,
            "blinds": self._blinds_label(),
            "rake_pct": self.rake_pct,
            "rake_cap": self.rake_cap,
            "created_at": self.created_at,
            "uptime_seconds": round(uptime_seconds, 1),
            "total_rake": self.rake_total,
            "total_hands": total_hands,
            "raked_hands": self.raked_hands,
            "avg_per_hand": avg_per_hand,
            "avg_per_raked_hand": avg_per_raked_hand,
            "avg_hourly": avg_hourly,
            "avg_daily": avg_daily,
            "last_1h_rake": last_1h_rake,
            "last_24h_rake": last_24h_rake,
            "last_7d_rake": last_7d_rake,
            "daily_breakdown": daily_breakdown,
            "recent_rakes": recent_rakes,
        }

    def _should_run_it_twice(self, active_players) -> bool:
        """Cash-only Run It Twice: triggers when all active humans opted in (bots agree automatically)."""
        if self.game_type != "cash" or self.is_simulation:
            return False
        active_humans = [p for p in active_players if not p.is_bot]
        if not active_humans:
            return False
        return all(
            bool((self.human_seats.get(p.name) or {}).get("run_it_twice"))
            for p in active_humans
        )

    async def set_run_it_twice(self, username: str, enabled: bool):
        """Toggle Run It Twice preference for a seated human on a cash table."""
        if self.game_type != "cash":
            raise InvalidActionError("Run It Twice is only available on cash tables")
        async with self.controller.lock:
            info = self.human_seats.get(username)
            if info is None:
                raise InvalidActionError(f"Not seated at {self.name}")
            info["run_it_twice"] = bool(enabled)
        await self.on_broadcast(
            self.id, {"type": "SEAT_UPDATED", "table_id": self.id, "player": username}
        )

    async def use_time_bank(self, username: str, seconds: float = TIME_BANK_STEP_SECONDS) -> dict:
        """Spend up to `seconds` from the player's reserve time bank to extend their active turn."""
        if self.paused:
            raise InvalidActionError("Table is currently paused")
        info = self.human_seats.get(username)
        if info is None:
            raise InvalidActionError(f"Not seated at {self.name}")
        avail = float(info.get("time_bank", DEFAULT_TIME_BANK_SECONDS))
        if avail <= 0.0:
            raise InvalidActionError("Your time bank is empty")
        grant = min(float(seconds), avail)
        new_rem = await self.controller.extend_turn_timer(username, grant)
        async with self.controller.lock:
            info["time_bank"] = round(max(0.0, avail - grant), 1)
            info["last_active_at"] = time.time()
            remaining_bank = info["time_bank"]
        payload = {
            "type": "TIME_BANK_USED",
            "table_id": self.id,
            "player": username,
            "added_seconds": round(grant, 1),
            "time_bank_remaining": remaining_bank,
            "turn_remaining": new_rem,
        }
        await self.on_broadcast(self.id, payload)
        return payload

    async def submit_action(self, username: str, action: str, amount=None):
        if self.paused:
            raise InvalidActionError("Table is currently paused")
        canceled_auto = False
        if self.game_type != "tournament":
            async with self.controller.lock:
                info = self.human_seats.get(username)
                if info is not None:
                    info["last_active_at"] = time.time()
                    if info.get("auto_sit_out") and info.get("pending_sit_out"):
                        info["pending_sit_out"] = False
                        info.pop("auto_sit_out", None)
                        canceled_auto = True
        events = await self.controller.submit_action(username, action, amount=amount)
        if canceled_auto:
            await self.on_broadcast(
                self.id, {"type": "SEAT_UPDATED", "table_id": self.id, "player": username}
            )
        return events

    def _blinds_label(self) -> str:
        if self.game_type == "tournament":
            return f"{self.small_blind:,} / {self.big_blind:,}"
        return f"${self.small_blind}/${self.big_blind}"

    def _tournament_info(self) -> Optional[dict]:
        if self.game_type != "tournament":
            return None
        next_sb, next_bb = (
            self.blind_schedule[self.blind_level]
            if self.blind_level < len(self.blind_schedule)
            else self.blind_schedule[-1]
        )
        total = max(self.total_entrants, len(self.table.seats) + len(self.eliminations))
        payouts = compute_tournament_payouts(self.prize_pool, total, self.payout_structure)
        players_remaining = len(self.table.seats) + sum(
            1 for info in self.human_seats.values() if info.get("sitting_out")
        )
        effective_next_level = (
            time.time() + self._paused_level_remaining
            if self.paused and self._paused_level_remaining is not None
            else self.next_level_at
        )
        return {
            "status": self.tournament_status,
            "buy_in": self.tournament_buy_in,
            "starting_chips": self.starting_chips,
            "blind_level": self.blind_level,
            "blind_level_minutes": self.blind_level_minutes,
            "level_started_at": self.level_started_at,
            "next_level_at": effective_next_level,
            "next_small_blind": next_sb,
            "next_big_blind": next_bb,
            "payout_structure": self.payout_structure,
            "allow_rebuy": self.allow_rebuy,
            "late_reg_levels": self.late_reg_levels,
            "bot_count": self.tournament_bot_count,
            "required_players": self.max_seats,
            "prize_pool": self.prize_pool,
            "payouts": payouts,
            "total_entrants": total,
            "players_remaining": players_remaining,
            "eliminations": list(self.eliminations),
            "winner": self.tournament_winner,
        }

    def get_state(self, viewer: str, reveal_all: bool = False) -> dict:
        state = self.controller.get_state(viewer=viewer, reveal_all=reveal_all)
        seat_info = self.human_seats.get(viewer)
        state["table_id"] = self.id
        state["table_name"] = self.name
        state["blinds"] = f"${self.small_blind}/${self.big_blind}"
        state["max_seats"] = self.max_seats
        state["default_buy_in"] = self.default_buy_in
        state["min_buy_in"] = self.min_buy_in
        state["game_type"] = self.game_type
        state["is_simulation"] = self.is_simulation
        state["simulation_finished"] = bool(self.simulation_finished)
        state["blinds"] = self._blinds_label()
        state["tournament"] = self._tournament_info()
        state["max_buy_in"] = self.max_buy_in
        state["human_seated"] = seat_info is not None
        state["pending_sit_in"] = self.pending_sit_ins.get(viewer)
        state["pending_top_up"] = self.pending_top_ups.get(viewer, 0)
        state["pending_leave"] = seat_info["pending_leave"] if seat_info else False
        state["time_bank"] = (
            round(float(seat_info.get("time_bank", DEFAULT_TIME_BANK_SECONDS)), 1)
            if seat_info is not None
            else 0.0
        )
        state["run_it_twice_pref"] = (
            bool(seat_info.get("run_it_twice"))
            if (seat_info is not None and self.game_type == "cash")
            else False
        )
        state["human_absent"] = bool(seat_info.get("absent")) if seat_info else False
        state["absent_players"] = sorted(
            u for u, info in self.human_seats.items() if info.get("absent")
        )
        state["sitting_out"] = bool(seat_info.get("sitting_out")) if seat_info else False
        state["pending_sit_out"] = bool(seat_info.get("pending_sit_out")) if seat_info else False
        state["pending_return"] = bool(seat_info.get("pending_return")) if seat_info else False
        state["sit_out_until"] = (
            seat_info.get("sit_out_until")
            if (seat_info and seat_info.get("sitting_out"))
            else None
        )
        state["sit_out_stack"] = (
            int(seat_info.get("sit_out_stack", 0))
            if (seat_info and seat_info.get("sitting_out"))
            else 0
        )
        # Keep sitting-out humans visible on the table at their reserved seat (grayed out)
        sitting_out_names = []
        seats_list = list(state.get("seats", []))
        existing_seat_names = {s.get("name") for s in seats_list}
        sit_out_entries = [
            (int(info.get("sit_out_seat_idx", len(seats_list))), uname, info)
            for uname, info in self.human_seats.items()
            if info.get("sitting_out")
        ]
        sit_out_entries.sort(key=lambda item: item[0])
        for idx, uname, info in sit_out_entries:
            sitting_out_names.append(uname)
            if uname not in existing_seat_names:
                seat_obj = {
                    "name": uname,
                    "stack": int(info.get("sit_out_stack", 0)),
                    "is_bot": False,
                    "is_dealer": False,
                    "position": "",
                    "sitting_out": True,
                    "sit_out_until": (
                        time.time() + info["sit_out_remaining"]
                        if (self.paused and info.get("sit_out_remaining") is not None)
                        else info.get("sit_out_until")
                    ),
                    "cards": [],
                    "folded": False,
                    "all_in": False,
                    "curbet": 0,
                    "last_action": None,
                    "is_current": False,
                    "hand_winnings": 0,
                }
                insert_at = max(0, min(idx, len(seats_list)))
                seats_list.insert(insert_at, seat_obj)
                existing_seat_names.add(uname)
        state["seats"] = seats_list
        state["sitting_out_players"] = sitting_out_names
        state["human_buy_in"] = seat_info["buy_in"] if seat_info else 0
        state["paused"] = self.paused
        state["pause_reason"] = self.pause_reason
        state["admin_frozen"] = self.admin_frozen
        state["pending_close"] = self.pending_close
        state["pending_close_by"] = self.pending_close_by
        state["rake_pct"] = self.rake_pct
        state["rake_cap"] = self.rake_cap
        state["rake_total"] = self.rake_total
        state["created_at"] = self.created_at
        state["chat_messages"] = list(self.chat_messages)
        state["card_style"] = self.card_style
        state["four_color"] = self.four_color
        state["human_only"] = self.human_only
        state["full_gpu"] = self.full_gpu
        state["bot_count"] = sum(1 for p in self.table.seats if p.is_bot)
        state["gpu_available"] = is_gpu_available()
        state["bot_gpu"] = {
            p.name: {
                "enabled": bool(getattr(p.agent, "use_gpu", False)) if p.agent is not None else False,
                "pending": self.bot_gpu_pending.get(p.name),
            }
            for p in self.table.seats
            if p.is_bot
        }
        state["bot_bankrolls"] = (
            {}
            if self.is_simulation
            else {
                p.name: self.get_bot_bankroll(p.name).balance
                for p in self.table.seats
                if p.is_bot
            }
        )
        player_stats = {}
        for pname, st in self.stats_tracker.stats.items():
            if st.hands > 0:
                total_pf = st.postflop_bets_raises + st.postflop_calls
                player_stats[pname] = {
                    "hands": st.hands,
                    "vpip": round((st.vpip_hands / st.hands) * 100),
                    "pfr": round((st.pfr_hands / st.hands) * 100),
                    "af": round(st.postflop_bets_raises / max(1, st.postflop_calls), 1)
                    if total_pf > 0
                    else None,
                }
        state["player_stats"] = player_stats
        state["recent_hands"] = self.get_recent_hands_for_viewer(viewer, limit=20)
        return state

    def _sanitize_archived_hand(self, h: dict, viewer: str, is_admin: bool = False) -> dict:
        """Return a concluded archived hand with all players' hole cards revealed."""
        players = []
        for p in h.get("players", []):
            players.append(
                {
                    "name": p["name"],
                    "is_bot": p["is_bot"],
                    "position": p["position"],
                    "starting_stack": p["starting_stack"],
                    "ending_stack": p["ending_stack"],
                    "won": p["won"],
                    "net": p["net"],
                    "cards": list(p.get("cards") or []),
                    "folded": p["folded"],
                }
            )
        return {
            "hand_number": h["hand_number"],
            "hand_id": h["hand_id"],
            "started_at": h.get("started_at"),
            "timestamp": h["timestamp"],
            "board": h["board"],
            "pot_total": h["pot_total"],
            "showdown": h.get("showdown", []),
            "players": players,
            "history": h["history"],
            "history_timestamps": list(h.get("history_timestamps") or []),
        }

    def get_recent_hands_for_viewer(
        self, viewer: str, limit: int = 20, is_admin: bool = False
    ) -> List[dict]:
        slice_hands = self.hand_archive[-limit:] if limit else self.hand_archive
        return [self._sanitize_archived_hand(h, viewer, is_admin=is_admin) for h in slice_hands]

    def get_full_history_for_viewer(
        self, viewer: str, is_admin: bool = False
    ) -> dict:
        hands = self.get_recent_hands_for_viewer(viewer, limit=0, is_admin=is_admin)
        cur = self.table.current_hand
        if cur is not None and not any(h["hand_id"] == cur.id for h in hands):
            all_p = list(cur.players) + list(cur.folded_players)
            hand_dict = cur.to_dict(viewer=viewer)
            hands.append(
                {
                    "hand_number": self.table.hand_number,
                    "hand_id": cur.id,
                    "started_at": getattr(cur, "started_at", None),
                    "timestamp": round(time.time(), 3),
                    "in_progress": cur.phase != "HAND_OVER",
                    "board": hand_dict["board"],
                    "pot_total": hand_dict["pot_total"],
                    "showdown": hand_dict["showdown"],
                    "players": [
                        {
                            "name": p.name,
                            "is_bot": p.is_bot,
                            "position": (p.position or "").strip(),
                            "starting_stack": p.starting_stack,
                            "ending_stack": p.stack.value,
                            "won": p.hand_winnings,
                            "net": p.stack.value - p.starting_stack,
                            "cards": _shown_cards_for_history(cur, p),
                            "folded": p.curbet == "Fold",
                        }
                        for p in all_p
                    ],
                    "history": [list(row) for row in cur.history],
                    "history_timestamps": list(getattr(cur, "history_timestamps", [])),
                }
            )
        return {
            "id": self.id,
            "name": self.name,
            "game_type": self.game_type,
            "blinds": self._blinds_label(),
            "small_blind": self.small_blind,
            "max_seats": self.max_seats,
            "hand_number": self.table.hand_number,
            "card_style": self.card_style,
            "four_color": self.four_color,
            "live": True,
            "hands": hands,
        }

    def get_summary(self, viewer: str) -> dict:
        hand = self.table.current_hand
        is_seated = viewer in self.human_seats
        is_pending = viewer in self.pending_sit_ins
        return {
            "id": self.id,
            "name": self.name,
            "game_type": self.game_type,
            "tournament": self._tournament_info(),
            "small_blind": self.small_blind,
            "big_blind": self.big_blind,
            "blinds": self._blinds_label(),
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
            "admin_frozen": self.admin_frozen,
            "pending_close": self.pending_close,
            "pending_close_by": self.pending_close_by,
            "pending_bot_replacements": dict(getattr(self, "pending_bot_replacements", {})),
            "rake_pct": self.rake_pct,
            "rake_cap": self.rake_cap,
            "rake_total": self.rake_total,
            "created_at": self.created_at,
            "card_style": self.card_style,
            "four_color": self.four_color,
            "human_only": self.human_only,
            "full_gpu": self.full_gpu,
            "gpu_available": is_gpu_available(),
            "bot_count": sum(1 for p in self.table.seats if p.is_bot),
            "seat_count": len(self.table.seats),
            "default_buy_in": self.default_buy_in,
            "min_buy_in": self.min_buy_in,
            "max_buy_in": self.max_buy_in,
            "created_by": self.created_by,
            "is_simulation": self.is_simulation,
        }

    def to_snapshot(self) -> dict:
        return {
            "config": {
                "id": self.id,
                "name": self.name,
                "game_type": self.game_type,
                "created_by": self.created_by,
                "created_at": self.created_at,
                "small_blind": self.small_blind,
                "rake_pct": self.rake_pct,
                "rake_cap": self.rake_cap,
                "initial_small_blind": self.initial_small_blind,
                "default_buy_in": self.default_buy_in,
                "min_buy_in": self.min_buy_in,
                "max_buy_in": self.max_buy_in,
                "max_seats": self.max_seats,
                "card_style": self.card_style,
                "four_color": self.four_color,
                "human_only": self.human_only,
                "full_gpu": self.full_gpu,
                "tournament_buy_in": self.tournament_buy_in,
                "starting_chips": self.starting_chips,
                "blind_level_minutes": self.blind_level_minutes,
                "payout_structure": self.payout_structure,
                "allow_rebuy": self.allow_rebuy,
                "late_reg_levels": self.late_reg_levels,
                "bot_count": self.tournament_bot_count,
            },
            "tournament_state": {
                "status": self.tournament_status,
                "blind_level": self.blind_level,
                "level_started_at": self.level_started_at,
                "next_level_at": self.next_level_at,
                "prize_pool": self.prize_pool,
                "total_entrants": self.total_entrants,
                "eliminations": list(self.eliminations),
                "winner": self.tournament_winner,
            },
            "bot_counter": self._bot_counter,
            "name_pool": list(self._name_pool),
            "human_seats": {k: dict(v) for k, v in self.human_seats.items()},
            "pending_sit_ins": dict(self.pending_sit_ins),
            "pending_top_ups": dict(self.pending_top_ups),
            "bot_gpu_pending": dict(self.bot_gpu_pending),
            "pending_bot_replacements": dict(getattr(self, "pending_bot_replacements", {})),
            "last_recorded_hand_id": self._last_recorded_hand_id,
            "hand_archive": list(self.hand_archive),
            "chat_messages": list(self.chat_messages[-100:]),
            "admin_frozen": self.admin_frozen,
            "pending_close": self.pending_close,
            "pending_close_by": self.pending_close_by,
            "pending_bot_replacements": dict(getattr(self, "pending_bot_replacements", {})),
            "rake_total": self.rake_total,
            "raked_hands": self.raked_hands,
            "rake_history": list(self.rake_history[-5000:]),
            "paused_level_remaining": self._paused_level_remaining,
            "paused_turn": (
                {
                    "remaining": self.controller._paused_remaining,
                    "duration": self.controller._paused_duration,
                    "player": self.controller._paused_player,
                    "hand_id": self.controller._paused_hand_id,
                }
                if self.controller._paused_remaining is not None
                else None
            ),
            "stats_tracker": self.stats_tracker,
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
        bot_delay: Optional[Tuple[float, float]] = (1.8, 6.75),
        turn_timeout: Optional[float] = 60.0,
        between_hand_delay: float = 5.0,
        sit_out_timeout: float = SIT_OUT_TIMEOUT_SECONDS,
        cash_inactivity_timeout: float = CASH_INACTIVITY_SIT_OUT_SECONDS,
        get_user_chips_in_play: Optional[Callable[[str], int]] = None,
        get_bot_bankroll: Optional[Callable[[str], PlayerBankroll]] = None,
    ) -> "LiveTable":
        lt = cls(
            config=snap["config"],
            get_bankroll=get_bankroll,
            on_broadcast=on_broadcast,
            bot_delay=bot_delay,
            turn_timeout=turn_timeout,
            between_hand_delay=between_hand_delay,
            sit_out_timeout=sit_out_timeout,
            cash_inactivity_timeout=cash_inactivity_timeout,
            persist=False,
            get_user_chips_in_play=get_user_chips_in_play,
            get_bot_bankroll=get_bot_bankroll,
            initial_bots=False,
        )
        lt._bot_counter = snap["bot_counter"]
        lt._name_pool = list(snap["name_pool"])
        lt.human_seats = {k: dict(v) for k, v in snap.get("human_seats", {}).items()}
        lt.pending_sit_ins = dict(snap.get("pending_sit_ins", {}))
        lt.pending_top_ups = dict(snap.get("pending_top_ups", {}))
        lt.bot_gpu_pending = dict(snap.get("bot_gpu_pending", {}))
        lt.pending_bot_replacements = dict(snap.get("pending_bot_replacements", {}))
        lt._last_recorded_hand_id = snap["last_recorded_hand_id"]
        lt.hand_archive = list(snap.get("hand_archive", []))
        lt.chat_messages = [dict(m) for m in snap.get("chat_messages", [])][-100:]
        lt.pending_close = bool(snap.get("pending_close", False))
        lt.pending_close_by = snap.get("pending_close_by")
        lt.rake_total = int(snap.get("rake_total", 0))
        lt.raked_hands = int(snap.get("raked_hands", 0))
        lt.rake_history = [dict(x) for x in snap.get("rake_history", [])]
        tourn_st = snap.get("tournament_state")
        if tourn_st:
            lt.tournament_status = tourn_st.get("status", lt.tournament_status)
            lt.blind_level = int(tourn_st.get("blind_level", 1))
            lt.level_started_at = tourn_st.get("level_started_at", lt.level_started_at)
            lt.next_level_at = tourn_st.get("next_level_at", lt.next_level_at)
            lt.prize_pool = int(tourn_st.get("prize_pool", 0))
            lt.total_entrants = int(tourn_st.get("total_entrants", 0))
            lt.eliminations = list(tourn_st.get("eliminations", []))
            lt.tournament_winner = tourn_st.get("winner")
        if snap.get("stats_tracker") is not None:
            lt.stats_tracker = snap["stats_tracker"]

        t_snap = snap["table"]
        lt.table.seats = t_snap["seats"]
        gpu_ok = is_gpu_available()
        for seat in lt.table.seats:
            if seat.is_bot and seat.agent is not None:
                if not hasattr(seat.agent, "use_solver"):
                    seat.agent.use_solver = seat.agent.delay is not None
                if not hasattr(seat.agent, "use_gpu") or not gpu_ok:
                    seat.agent.use_gpu = False
        lt.table.dealer_idx = t_snap["dealer_idx"]
        lt.table.small_blind = t_snap["small_blind"]
        lt.table.hand_number = t_snap["hand_number"]
        lt.table.session_results = t_snap["session_results"]
        lt.table.status = t_snap["status"]
        lt.table.session_over_reason = t_snap["session_over_reason"]
        lt.table.current_hand = t_snap["current_hand"]
        lt.table.should_run_it_twice = lt._should_run_it_twice
        if lt.table.current_hand is not None:
            lt.table.current_hand.should_run_it_twice = lt._should_run_it_twice
        if lt.table.current_hand is not None:
            lt.table.current_hand.event_bus = lt.table.event_bus

        for p in lt.table.seats:
            if p.agent is not None:
                p.agent.delay = bot_delay
                p.agent.tracker = lt.stats_tracker
                if not hasattr(p.agent, "trap_freq"):
                    p.agent.trap_freq = 0.16
        if lt.table.current_hand is not None:
            for p in list(lt.table.current_hand.players) + list(
                lt.table.current_hand.folded_players
            ):
                if p.agent is not None:
                    p.agent.delay = bot_delay
                    p.agent.tracker = lt.stats_tracker
                    if not hasattr(p.agent, "trap_freq"):
                        p.agent.trap_freq = 0.16

        if snap.get("admin_frozen"):
            lt.admin_frozen = True
            lt.paused = True
            lt.pause_reason = "Table frozen by admin"
            lt.controller._paused = True
            lt._paused_level_remaining = snap.get("paused_level_remaining")
            pt = snap.get("paused_turn")
            if isinstance(pt, dict) and pt.get("remaining") is not None:
                lt.controller._paused_remaining = pt["remaining"]
                lt.controller._paused_duration = pt.get("duration")
                lt.controller._paused_player = pt.get("player")
                lt.controller._paused_hand_id = pt.get("hand_id")

        return lt

    async def close(self):
        self._running = False
        cur_task = asyncio.current_task()
        if (
            self._auto_loop_task is not None
            and not self._auto_loop_task.done()
            and self._auto_loop_task is not cur_task
        ):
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
        bot_delay: Optional[Tuple[float, float]] = (1.8, 6.75),
        turn_timeout: Optional[float] = 60.0,
        between_hand_delay: float = 5.0,
        sit_out_timeout: float = SIT_OUT_TIMEOUT_SECONDS,
        cash_inactivity_timeout: float = CASH_INACTIVITY_SIT_OUT_SECONDS,
        starting_balance: int = 15000,
        state_store: Optional[StateStore] = None,
    ):
        self.state_store = state_store
        self.bot_delay = bot_delay
        self.turn_timeout = turn_timeout
        self.between_hand_delay = between_hand_delay
        self.sit_out_timeout = sit_out_timeout
        self.cash_inactivity_timeout = cash_inactivity_timeout
        self.starting_balance = starting_balance
        self._external_broadcast = on_broadcast or self._noop_broadcast
        self._running = False
        self._table_counter = 0
        self.tables: Dict[str, LiveTable] = {}
        self.archived_tables: Dict[str, dict] = {}
        self.bankrolls: Dict[str, PlayerBankroll] = {}
        self.bot_bankrolls: Dict[str, PlayerBankroll] = {}
        # Per-user, per-table display preferences: username -> { table_id -> {card_style, four_color} }
        self.user_table_prefs: Dict[str, Dict[str, dict]] = {}
        # Per-user profile & default options (decoupled table display_name + defaults)
        self.user_settings: Dict[str, dict] = {}
        self.llm_chat_prefs: dict = {
            "model_id": bot_chat_llm.model_id,
            "device": bot_chat_llm.device,
        }
        self.connected_users: Set[str] = set()

        restored = self.state_store.load() if self.state_store is not None else None
        if restored is not None and restored.get("version", 1) >= 2:
            self.auth = AuthManager(
                users=restored.get("users"),
                sessions=restored.get("sessions"),
            )
            self.bankrolls = restored.get("bankrolls", {})
            had_saved_bot_bankrolls = "bot_bankrolls" in restored and bool(restored.get("bot_bankrolls"))
            self.bot_bankrolls = restored.get("bot_bankrolls", {})
            self._table_counter = restored.get("table_counter", 0)
            self.archived_tables = dict(restored.get("archived_tables", {}))
            self.user_table_prefs = dict(restored.get("user_table_prefs", {}))
            self.user_settings = dict(restored.get("user_settings", {}))
            saved_llm = restored.get("llm_chat_prefs")
            if isinstance(saved_llm, dict):
                if saved_llm.get("model_id"):
                    bot_chat_llm.model_id = str(saved_llm["model_id"])
                if saved_llm.get("device"):
                    bot_chat_llm.device = str(saved_llm["device"])
                self.llm_chat_prefs = {
                    "model_id": bot_chat_llm.model_id,
                    "device": bot_chat_llm.device,
                }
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
                    sit_out_timeout=sit_out_timeout,
                    cash_inactivity_timeout=cash_inactivity_timeout,
                    get_user_chips_in_play=self.user_chips_in_play,
                    get_bot_bankroll=self.get_bot_bankroll,
                )
                self.tables[lt.id] = lt
            # On server restart, never pause tables for absent humans:
            # - Tournaments mark seated humans auto-absent until they reconnect
            # - Cash tables start the 2-min inactivity timer from restore time
            now_restore = time.time()
            for lt in self.tables.values():
                if lt.game_type == "tournament" and lt.tournament_status == "running":
                    for uname, info in lt.human_seats.items():
                        if not info.get("absent"):
                            info["absent"] = True
                            info["auto_absent"] = True
                elif lt.game_type != "tournament":
                    for uname, info in lt.human_seats.items():
                        if not info.get("sitting_out") and not info.get("pending_leave"):
                            info["last_active_at"] = now_restore
            # Migrate legacy snapshots that predate bot_bankrolls: deduct bots' in-play table stacks
            if not had_saved_bot_bankrolls:
                for lt in self.tables.values():
                    for p in lt.table.seats:
                        if p.is_bot and p.stack.value > 0:
                            br = self.get_bot_bankroll(p.name)
                            deduct = min(br.balance, p.stack.value)
                            if deduct > 0:
                                br.withdraw_buy_in(deduct, lt.id, lt.name)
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
                    sit_out_timeout=sit_out_timeout,
                    cash_inactivity_timeout=cash_inactivity_timeout,
                    persist=False,
                    get_user_chips_in_play=self.user_chips_in_play,
                    get_bot_bankroll=self.get_bot_bankroll,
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

    def get_bot_bankroll(self, bot_name: str) -> PlayerBankroll:
        if bot_name not in self.bot_bankrolls:
            self.bot_bankrolls[bot_name] = PlayerBankroll(
                player_name=bot_name,
                starting_balance=DEFAULT_BOT_BANKROLL,
                balance=DEFAULT_BOT_BANKROLL,
            )
        return self.bot_bankrolls[bot_name]

    def save_state(self):
        if self.state_store is None:
            return
        snapshot = {
            "version": 2,
            "users": dict(self.auth.users),
            "sessions": self.auth.export_sessions(),
            "bankrolls": dict(self.bankrolls),
            "bot_bankrolls": dict(self.bot_bankrolls),
            "table_counter": self._table_counter,
            "tables": [lt.to_snapshot() for lt in self.tables.values() if not lt.is_simulation],
            "archived_tables": dict(self.archived_tables),
            "user_table_prefs": dict(self.user_table_prefs),
            "user_settings": dict(self.user_settings),
            "llm_chat_prefs": {
                "model_id": bot_chat_llm.model_id,
                "device": bot_chat_llm.device,
            },
        }
        self.state_store.save_atomic(snapshot)

    async def _handle_table_event(self, table_id: str, event: dict):
        lt = self.tables.get(table_id)
        if event.get("type") == "SIMULATION_FINISHED" and table_id in self.tables:
            sim_lt = self.tables.pop(table_id)
            await sim_lt.close()
            await self._external_broadcast(table_id, event)
            return
        if lt is not None and lt.is_simulation:
            await self._external_broadcast(table_id, event)
            return
        self._log("TABLE_EVENT", table_id=table_id, event=event)
        if event.get("type") == "TOURNAMENT_FINISHED" and table_id in self.tables:
            await self._finalize_close_table(table_id, closed_by="Tournament Complete")
            await self._external_broadcast(table_id, event)
            return
        if event.get("type") == "TABLE_CLOSE_READY" and table_id in self.tables:
            await self._finalize_close_table(table_id, closed_by=event.get("closed_by"))
            await self._external_broadcast(
                table_id,
                {
                    "type": "TABLE_CLOSED",
                    "table_id": table_id,
                    "table_name": event.get("table_name", ""),
                    "closed_by": event.get("closed_by"),
                },
            )
            return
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
        """Mark user connected, resume restart-paused tables (unless admin-frozen), and notify tables."""
        self.connected_users = set(connected_users)
        resumed = []
        affected = []
        for lt in self.tables.values():
            if username in lt.all_human_usernames():
                affected.append(lt.id)
                if lt.game_type == "tournament":
                    info = lt.human_seats.get(username)
                    if info and info.get("auto_absent"):
                        await lt.set_absent(username, False, auto=False)
                else:
                    info = lt.human_seats.get(username)
                    if info is not None:
                        info["last_active_at"] = time.time()
                        if info.get("auto_sit_out") and info.get("pending_sit_out") and not info.get("sitting_out"):
                            await lt.sit_back_in(username)
                if lt.paused and not lt.admin_frozen:
                    if (
                        (lt.game_type == "tournament" and lt.tournament_status == "running")
                        or lt.all_human_usernames().issubset(self.connected_users)
                    ):
                        await lt.resume()
                        resumed.append(lt.id)
        self._log("USER_CONNECTED", username=username, resumed_tables=resumed)
        if resumed:
            self.save_state()
        for tid in affected:
            await self._external_broadcast(
                tid,
                {
                    "type": "PLAYER_RECONNECTED",
                    "table_id": tid,
                    "player": username,
                },
            )

    async def set_table_frozen(
        self,
        table_id: str,
        frozen: bool,
        acting_user: str,
        connected_users: Optional[Set[str]] = None,
    ) -> LiveTable:
        acct = self.auth.users.get(acting_user)
        if not (acct and acct.is_admin):
            raise InvalidActionError("Only admins can freeze or unfreeze tables")
        lt = self.get_table(table_id)
        lt.admin_frozen = bool(frozen)
        if lt.admin_frozen:
            await lt.pause(f"Frozen by admin ({acting_user})")
        else:
            await lt.resume()
        self._log(
            "TABLE_FREEZE_UPDATED",
            table_id=table_id,
            frozen=lt.admin_frozen,
            by=acting_user,
        )
        self.save_state()
        return lt

    async def on_user_disconnected(
        self,
        username: str,
        connected_users: Set[str],
        logged_out: bool = False,
    ):
        """
        Mark user disconnected without pausing live tables.
        - On tournaments: mark auto-absent so turns passively check/fold.
        - On cash tables: if explicitly logged out, immediately put into Away state
          (auto-check/fold for 5 min, then removed from table). Otherwise, the 5-min
          unresponsive timer handles inactivity.
        """
        self.connected_users = set(connected_users)
        if username in self.connected_users:
            return
        affected = [
            lt.id
            for lt in self.tables.values()
            if username in lt.all_human_usernames()
        ]
        for tid in affected:
            lt = self.tables.get(tid)
            if lt is None or username not in lt.human_seats:
                continue
            if lt.game_type == "tournament":
                if not lt.human_seats[username].get("absent"):
                    await lt.set_absent(username, True, auto=True)
            elif logged_out:
                info = lt.human_seats[username]
                if not info.get("sitting_out") and not info.get("pending_leave") and not info.get("pending_sit_out"):
                    await lt.sit_out(username, auto=True)
        self._log("USER_DISCONNECTED", username=username, affected_tables=affected)
        for tid in affected:
            await self._external_broadcast(
                tid,
                {
                    "type": "PLAYER_DISCONNECTED",
                    "table_id": tid,
                    "player": username,
                },
            )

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
        for lt in self.tables.values():
            if (
                lt.game_type == "tournament"
                and lt.tournament_status != "registering"
                and username in lt.human_seats
            ):
                raise InvalidActionError(
                    f"Cannot delete {username!r} while seated in a running tournament ({lt.name})"
                )
        # Remove user from any tables first
        for lt in self.tables.values():
            if username in lt.pending_sit_ins or username in lt.human_seats:
                await lt.leave(username)
                # If still marked pending_leave mid-hand, detach cleanly so bankroll isn't resurrected
                async with lt.controller.lock:
                    if username in lt.human_seats:
                        lt.human_seats.pop(username, None)
                        lt.pending_top_ups.pop(username, None)
                        seat = lt._find_seat(username)
                        if seat is not None:
                            lt.table.seats.remove(seat)
        self.auth.delete_user(username)
        self.bankrolls.pop(username, None)
        self._log("USER_DELETED", username=username, by=acting_admin)
        self.save_state()

    def list_users_admin(self) -> List[dict]:
        rows = []
        for uname, acct in self.auth.users.items():
            br = self.get_bankroll(uname)
            seats = self.user_active_seats_info(uname)
            chips_in_play = self.user_chips_in_play(uname)
            rows.append(
                {
                    "username": uname,
                    "display_name": self.get_display_name(uname),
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

    def _generate_table_name(self) -> str:
        used = {lt.name.lower() for lt in self.tables.values()}
        available = [n for n in TABLE_NAME_POOL if n.lower() not in used]
        if available:
            return random.choice(available)
        roman = ("II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X")
        for suffix in roman:
            candidates = [f"{n} {suffix}" for n in TABLE_NAME_POOL if f"{n} {suffix}".lower() not in used]
            if candidates:
                return random.choice(candidates)
        return f"Salon {len(self.tables) + 1}"

    def create_table(
        self,
        name: str = "",
        small_blind: int = 10,
        max_seats: int = 6,
        default_buy_in: Optional[int] = None,
        min_buy_in: Optional[int] = None,
        max_buy_in: Optional[int] = None,
        card_style: str = "classic",
        four_color: bool = False,
        human_only: bool = False,
        game_type: str = "cash",
        starting_chips: Optional[int] = None,
        blind_level_minutes: Optional[int] = None,
        payout_structure: str = "standard",
        allow_rebuy: bool = False,
        late_reg_levels: int = 2,
        bot_count: Optional[int] = None,
        selected_bots: Optional[List[str]] = None,
        full_gpu: bool = False,
        rake_pct: Optional[float] = None,
        rake_cap: Optional[int] = None,
        created_by: Optional[str] = None,
    ) -> LiveTable:
        if created_by:
            acct = self.auth.users.get(created_by)
            if not (acct and acct.is_admin):
                owned = sum(1 for lt in self.tables.values() if lt.created_by == created_by)
                if owned >= 2:
                    raise InvalidActionError(
                        "Standard users can create at most 2 active tables at a time."
                    )
        clean_name = (name or "").strip() or self._generate_table_name()
        if len(clean_name) > 32:
            raise InvalidActionError("Table title must be 32 characters or fewer")
        if game_type not in VALID_GAME_TYPES:
            raise InvalidActionError(f"Unknown game type: {game_type!r}")
        if (
            isinstance(small_blind, bool)
            or not isinstance(small_blind, int)
            or small_blind < 1
            or small_blind > 10000
        ):
            raise InvalidActionError("Small blind must be an integer between 1 and 10,000")
        if (
            isinstance(max_seats, bool)
            or not isinstance(max_seats, int)
            or max_seats < 2
            or max_seats > 9
        ):
            raise InvalidActionError("Number of players must be between 2 and 9")
        if card_style not in VALID_CARD_STYLES:
            raise InvalidActionError(f"Unknown card style: {card_style!r}")
        if payout_structure not in VALID_PAYOUT_STRUCTURES:
            raise InvalidActionError(f"Unknown payout structure: {payout_structure!r}")

        bb = small_blind * 2
        if game_type == "tournament":
            tourn_buy_in = int(default_buy_in) if default_buy_in is not None else 100
            if tourn_buy_in < 0 or tourn_buy_in > 1000000:
                raise InvalidActionError("Tournament buy-in must be between $0 and $1,000,000")
            tourn_chips = int(starting_chips) if starting_chips is not None else 5000
            if tourn_chips < bb * 10 or tourn_chips > 10000000:
                raise InvalidActionError(
                    f"Starting chips must be at least {bb * 10:,} (10 BB)"
                )
            lvl_mins = int(blind_level_minutes) if blind_level_minutes is not None else 5
            if lvl_mins < 1 or lvl_mins > 120:
                raise InvalidActionError("Blind level duration must be between 1 and 120 minutes")
            if bot_count is None:
                resolved_bots = 0 if human_only else max_seats
            else:
                if isinstance(bot_count, bool) or not isinstance(bot_count, int):
                    raise InvalidActionError("Number of bots must be an integer")
                if bot_count < 0 or bot_count > max_seats:
                    raise InvalidActionError(
                        f"Number of bots must be between 0 and {max_seats}"
                    )
                resolved_bots = bot_count
            resolved_min = tourn_buy_in
            resolved_default = tourn_buy_in
            resolved_max = tourn_buy_in
        else:
            tourn_buy_in = 0
            tourn_chips = 5000
            lvl_mins = 5
            resolved_bots = 0 if human_only else max_seats
            resolved_min = int(min_buy_in) if min_buy_in is not None else bb * 20
            resolved_default = int(default_buy_in) if default_buy_in is not None else bb * 100
            resolved_max = (
                int(max_buy_in) if max_buy_in is not None else max(bb * 300, resolved_default)
            )
            if resolved_min <= 0 or resolved_default < resolved_min or resolved_max < resolved_default:
                raise InvalidActionError("Invalid buy-in limits")

        self._table_counter += 1
        table_id = f"tbl-{uuid4().hex[:8]}"
        while table_id in self.tables or table_id in self.archived_tables:
            table_id = f"tbl-{uuid4().hex[:8]}"

        cfg = {
            "id": table_id,
            "name": clean_name,
            "game_type": game_type,
            "small_blind": small_blind,
            "initial_small_blind": small_blind,
            "default_buy_in": resolved_default,
            "min_buy_in": resolved_min,
            "max_buy_in": resolved_max,
            "max_seats": max_seats,
            "card_style": card_style,
            "four_color": bool(four_color),
            "human_only": bool(human_only) if game_type == "cash" else (resolved_bots == 0),
            "full_gpu": bool(full_gpu) and not (
                bool(human_only) if game_type == "cash" else (resolved_bots == 0)
            ),
            "tournament_buy_in": tourn_buy_in,
            "starting_chips": tourn_chips,
            "blind_level_minutes": lvl_mins,
            "payout_structure": payout_structure,
            "allow_rebuy": bool(allow_rebuy),
            "late_reg_levels": max(0, int(late_reg_levels)),
            "bot_count": resolved_bots,
            "selected_bots": [
                b for b in dict.fromkeys(selected_bots or [])
                if isinstance(b, str) and b in BOT_NAMES
            ][:resolved_bots],
            "rake_pct": (
                max(0.0, min(MAX_RAKE_PCT, round(float(rake_pct), 2)))
                if (game_type == "cash" and rake_pct is not None)
                else (DEFAULT_CASH_RAKE_PCT if game_type == "cash" else 0.0)
            ),
            "rake_cap": (
                max(0, int(rake_cap))
                if (game_type == "cash" and rake_cap is not None)
                else (bb * DEFAULT_CASH_RAKE_CAP_BB if game_type == "cash" else 0)
            ),
            "created_by": created_by,
            "created_at": time.time(),
        }
        lt = LiveTable(
            config=cfg,
            get_bankroll=self.get_bankroll,
            on_broadcast=self._handle_table_event,
            bot_delay=self.bot_delay,
            turn_timeout=self.turn_timeout,
            between_hand_delay=self.between_hand_delay,
            sit_out_timeout=self.sit_out_timeout,
            cash_inactivity_timeout=self.cash_inactivity_timeout,
            persist=False,
            get_user_chips_in_play=self.user_chips_in_play,
            get_bot_bankroll=self.get_bot_bankroll,
        )
        self.tables[lt.id] = lt
        self._log("TABLE_CREATED", table_id=lt.id, config=cfg)
        self.save_state()
        if self._running:
            lt.start_autonomous_loop()
        return lt

    async def update_table_appearance(
        self,
        table_id: str,
        card_style: Optional[str] = None,
        four_color: Optional[bool] = None,
    ) -> LiveTable:
        lt = self.get_table(table_id)
        if card_style is not None:
            if card_style not in VALID_CARD_STYLES:
                raise InvalidActionError(f"Unknown card style: {card_style!r}")
            lt.card_style = card_style
        if four_color is not None:
            lt.four_color = bool(four_color)
        self._log(
            "TABLE_STYLE_UPDATED",
            table_id=table_id,
            card_style=lt.card_style,
            four_color=lt.four_color,
        )
        self.save_state()
        await lt.on_broadcast(
            table_id,
            {
                "type": "TABLE_STYLE_UPDATED",
                "table_id": table_id,
                "card_style": lt.card_style,
                "four_color": lt.four_color,
            },
        )
        return lt

    def rename_table(
        self, table_id: str, new_name: str, acting_admin: Optional[str] = None
    ) -> dict:
        clean_name = (new_name or "").strip()
        if not clean_name:
            raise InvalidActionError("Table title cannot be empty")
        if len(clean_name) > 32:
            raise InvalidActionError("Table title must be 32 characters or fewer")

        if table_id in self.tables:
            lt = self.tables[table_id]
            old_name = lt.name
            lt.name = clean_name
            self._log(
                "TABLE_RENAMED",
                table_id=table_id,
                old_name=old_name,
                new_name=clean_name,
                by=acting_admin,
            )
            self.save_state()
            return {"id": lt.id, "name": lt.name, "archived": False}

        if table_id in self.archived_tables:
            entry = self.archived_tables[table_id]
            old_name = entry["name"]
            entry["name"] = clean_name
            if "snapshot" in entry and "config" in entry["snapshot"]:
                entry["snapshot"]["config"]["name"] = clean_name
            self._log(
                "TABLE_RENAMED",
                table_id=table_id,
                old_name=old_name,
                new_name=clean_name,
                archived=True,
                by=acting_admin,
            )
            self.save_state()
            return {"id": table_id, "name": clean_name, "archived": True}

        raise InvalidActionError(f"Unknown table: {table_id!r}")

    def spawn_simulation(
        self, sim_id: str, acting_admin: Optional[str] = None
    ) -> LiveTable:
        if sim_id not in SIMULATION_SCENARIOS:
            raise InvalidActionError(f"Unknown simulation scenario: {sim_id!r}")
        sim = SIMULATION_SCENARIOS[sim_id]
        table_id = f"sim-{uuid4().hex[:8]}"
        while table_id in self.tables:
            table_id = f"sim-{uuid4().hex[:8]}"
        sb = int(sim["small_blind"])
        stack = int(sim["starting_stack"])
        cfg = {
            "id": table_id,
            "name": sim["name"],
            "game_type": "cash",
            "small_blind": sb,
            "initial_small_blind": sb,
            "default_buy_in": stack,
            "min_buy_in": stack,
            "max_buy_in": stack,
            "max_seats": int(sim["max_seats"]),
            "card_style": "classic",
            "four_color": False,
            "human_only": False,
            "is_simulation": True,
            "simulation_id": sim_id,
            "created_by": acting_admin,
        }
        lt = LiveTable(
            config=cfg,
            get_bankroll=self.get_bankroll,
            on_broadcast=self._handle_table_event,
            bot_delay=self.bot_delay,
            turn_timeout=None,
            between_hand_delay=self.between_hand_delay,
            sit_out_timeout=self.sit_out_timeout,
            cash_inactivity_timeout=self.cash_inactivity_timeout,
            persist=False,
            get_user_chips_in_play=self.user_chips_in_play,
            get_bot_bankroll=self.get_bot_bankroll,
        )
        self.tables[lt.id] = lt
        if self._running:
            lt.start_autonomous_loop()
        return lt

    async def close_table(
        self,
        table_id: str,
        closed_by: Optional[str] = None,
        force: bool = False,
    ) -> dict:
        """
        Gracefully close a table:
        - If a hand is in progress (and not forced/simulation), mark the table `pending_close`
          so it finishes the current hand, warns players, refunds chips, and then closes.
        - Otherwise close, refund, and archive immediately.
        """
        if table_id not in self.tables:
            raise InvalidActionError(f"Unknown table: {table_id!r}")

        lt = self.tables[table_id]
        if lt.is_simulation or force:
            await self._finalize_close_table(table_id, closed_by=closed_by)
            return {"status": "closed", "table_id": table_id, "table_name": lt.name}

        hand = lt.table.current_hand
        hand_live = hand is not None and hand.phase != "HAND_OVER"
        if hand_live and not lt.paused:
            async with lt.controller.lock:
                lt.pending_close = True
                lt.pending_close_by = closed_by
            self._log("TABLE_CLOSE_PENDING", table_id=table_id, name=lt.name, by=closed_by)
            self.save_state()
            return {"status": "pending_close", "table_id": table_id, "table_name": lt.name}

        await self._finalize_close_table(table_id, closed_by=closed_by)
        return {"status": "closed", "table_id": table_id, "table_name": lt.name}

    async def delete_table(self, table_id: str, deleted_by: Optional[str] = None):
        """Alias for close_table (immediate when no live hand, pending-close when mid-hand)."""
        return await self.close_table(table_id, closed_by=deleted_by, force=False)

    async def _finalize_close_table(self, table_id: str, closed_by: Optional[str] = None):
        if table_id not in self.tables:
            return

        lt = self.tables[table_id]
        await lt.close()

        # Ephemeral simulation tables are discarded without archiving or touching bankrolls
        if lt.is_simulation:
            del self.tables[table_id]
            return

        # Collect all participants before clearing seats so standard users can access history of games they played
        participants: Set[str] = set()
        for uname in lt.human_seats.keys():
            participants.add(uname)
        for p in lt.table.seats:
            if not p.is_bot:
                participants.add(p.name)
        for h in lt.hand_archive:
            for hp in h.get("players", []):
                if not hp.get("is_bot") and hp.get("name"):
                    participants.add(hp["name"])
        for e in lt.eliminations:
            if not e.get("is_bot") and e.get("player"):
                participants.add(e["player"])
        if lt.tournament_winner:
            participants.add(lt.tournament_winner)

        if lt.game_type == "tournament":
            # In a registering tournament, refund entry fees; in running/finished tournaments,
            # tournament chips are NOT cash dollars (prizes are already paid on elimination/win).
            if lt.tournament_status == "registering":
                for p in list(lt.table.seats):
                    if p.is_bot and lt.tournament_buy_in > 0:
                        lt.get_bot_bankroll(p.name).deposit_cash_out(
                            lt.tournament_buy_in, lt.id, f"{lt.name} (Entry Refund)"
                        )
                for uname, info in list(lt.human_seats.items()):
                    entry_fee = int(info.get("buy_in", lt.tournament_buy_in))
                    if entry_fee > 0:
                        self.get_bankroll(uname).deposit_cash_out(
                            entry_fee, lt.id, f"{lt.name} (Entry Refund)"
                        )
                for uname, refund in list(lt.pending_sit_ins.items()):
                    self.get_bankroll(uname).deposit_cash_out(
                        refund, lt.id, f"{lt.name} (Entry Refund)"
                    )
                lt.prize_pool = 0
                lt.total_entrants = 0
            lt.table.current_hand = None
            lt.table.seats.clear()
            lt.human_seats.clear()
            lt.pending_sit_ins.clear()
            lt.pending_top_ups.clear()
        else:
            # If closed while a hand was interrupted (e.g. frozen mid-hand), archive & refund in-pot chips
            cur_hand = lt.table.current_hand
            if cur_hand is not None and cur_hand.phase != "HAND_OVER":
                all_p = list(cur_hand.players) + list(cur_hand.folded_players)
                if not any(h.get("hand_id") == cur_hand.id for h in lt.hand_archive):
                    hand_dict = cur_hand.to_dict(viewer=None)
                    lt.hand_archive.append(
                        {
                            "hand_number": lt.table.hand_number,
                            "hand_id": cur_hand.id,
                            "started_at": getattr(cur_hand, "started_at", None),
                            "timestamp": round(time.time(), 3),
                            "in_progress": True,
                            "board": hand_dict["board"],
                            "pot_total": hand_dict["pot_total"],
                            "showdown": hand_dict["showdown"],
                            "players": [
                                {
                                    "name": p.name,
                                    "is_bot": p.is_bot,
                                    "position": (p.position or "").strip(),
                                    "starting_stack": p.starting_stack,
                                    "ending_stack": p.stack.value,
                                    "won": p.hand_winnings,
                                    "net": p.stack.value - p.starting_stack,
                                    "cards": [],
                                    "folded": p.curbet == "Fold",
                                }
                                for p in all_p
                            ],
                            "history": [list(row) for row in cur_hand.history],
                            "history_timestamps": list(getattr(cur_hand, "history_timestamps", [])),
                        }
                    )
                for pot in getattr(cur_hand, "pots", []):
                    for pname, stake in list(getattr(pot, "player_stakes", {}).items()):
                        if stake <= 0:
                            continue
                        pobj = next((x for x in all_p if x.name == pname), None)
                        if pobj is not None:
                            pobj.stack.value += stake
                    if hasattr(pot, "player_stakes"):
                        pot.player_stakes.clear()
                    if hasattr(pot, "_value"):
                        pot._value = 0
            lt.table.current_hand = None

            # Cash out seated bots back to their bankrolls before archiving
            for p in list(lt.table.seats):
                if p.is_bot:
                    lt._cash_out_bot(p)

            # Refund queued / cash out seated humans back to their wallets before archiving
            for uname, refund in list(lt.pending_sit_ins.items()):
                self.get_bankroll(uname).deposit_cash_out(refund, lt.id, lt.name)
            lt.pending_sit_ins.clear()
            for uname, refund in list(lt.pending_top_ups.items()):
                self.get_bankroll(uname).deposit_cash_out(refund, lt.id, lt.name)
            lt.pending_top_ups.clear()
            for uname in list(lt.human_seats.keys()):
                cash_out_amt = lt.get_user_stack(uname)
                seat = lt._find_seat(uname)
                if seat is not None:
                    lt.table.seats.remove(seat)
                self.get_bankroll(uname).deposit_cash_out(cash_out_amt, lt.id, lt.name)
            lt.human_seats.clear()

        # Archive full resumable snapshot under its unique table_id
        snap = lt.to_snapshot()
        blinds_label = (
            f"{lt.small_blind}/{lt.big_blind}"
            if lt.game_type == "tournament"
            else f"${lt.small_blind}/${lt.big_blind}"
        )
        self.archived_tables[table_id] = {
            "id": lt.id,
            "name": lt.name,
            "game_type": lt.game_type,
            "tournament_winner": lt.tournament_winner,
            "participants": sorted(participants),
            "blinds": blinds_label,
            "small_blind": lt.small_blind,
            "max_seats": lt.max_seats,
            "hand_number": lt.table.hand_number,
            "card_style": lt.card_style,
            "four_color": lt.four_color,
            "archived_at": round(time.time(), 2),
            "deleted_by": closed_by,
            "closed_by": closed_by,
            "snapshot": snap,
        }

        del self.tables[table_id]
        self._log("TABLE_ARCHIVED", table_id=table_id, name=lt.name, by=closed_by)
        self.save_state()

    async def close_all_tables(self, closed_by: Optional[str] = None) -> dict:
        """Gracefully close all active tables (pending-close if mid-hand, immediate otherwise)."""
        closed_ids: List[str] = []
        pending_ids: List[str] = []
        for tid in list(self.tables.keys()):
            res = await self.close_table(tid, closed_by=closed_by)
            if res["status"] == "pending_close":
                pending_ids.append(tid)
            else:
                closed_ids.append(tid)
        return {"closed_ids": closed_ids, "pending_ids": pending_ids}

    async def delete_all_tables(self, deleted_by: Optional[str] = None) -> List[str]:
        """Archive and close all currently active tables (returns closed + pending IDs)."""
        res = await self.close_all_tables(closed_by=deleted_by)
        return res["closed_ids"] + res["pending_ids"]

    async def kick_table_bots(
        self, table_id: str, acting_admin: Optional[str] = None
    ) -> dict:
        lt = self.get_table(table_id)
        result = await lt.kick_bots()
        self._log("TABLE_BOTS_KICKED", table_id=table_id, by=acting_admin, **result)
        self.save_state()
        return result

    async def replace_table_bot(
        self,
        table_id: str,
        old_bot_name: str,
        new_bot_name: Optional[str] = None,
        acting_admin: Optional[str] = None,
    ) -> dict:
        lt = self.get_table(table_id)
        result = await lt.replace_bot(old_bot_name=old_bot_name, new_bot_name=new_bot_name)
        self._log("TABLE_BOT_REPLACED", table_id=table_id, by=acting_admin, **result)
        self.save_state()
        return result

    async def set_bot_gpu(
        self,
        table_id: str,
        bot_name: str,
        enabled: bool,
        acting_admin: Optional[str] = None,
    ) -> dict:
        lt = self.get_table(table_id)
        result = await lt.set_bot_gpu(bot_name, enabled)
        self._log("BOT_GPU_TOGGLED", table_id=table_id, by=acting_admin, **result)
        self.save_state()
        return result

    async def set_table_rake(
        self,
        table_id: str,
        rake_pct: float,
        rake_cap: int,
        acting_admin: Optional[str] = None,
    ) -> dict:
        lt = self.get_table(table_id)
        result = await lt.set_rake(rake_pct, rake_cap)
        self._log(
            "TABLE_RAKE_UPDATED",
            table_id=table_id,
            rake_pct=result["rake_pct"],
            rake_cap=result["rake_cap"],
            by=acting_admin,
        )
        self.save_state()
        return result

    def get_table_rake_stats(self, table_id: str) -> dict:
        lt = self.get_table(table_id)
        return lt.get_rake_stats()

    def get_room_rake_overview(self) -> dict:
        """Aggregate rake metrics across all active and archived cash tables for the Admin Console."""
        from datetime import datetime, timezone

        now = time.time()
        total_rake = 0
        active_rake = 0
        archived_rake = 0
        total_raked_hands = 0
        total_hands = 0
        total_uptime_seconds = 0.0
        last_1h_rake = 0
        last_24h_rake = 0
        last_7d_rake = 0
        by_day: Dict[str, dict] = {}
        table_rows: List[dict] = []
        active_cash_count = 0
        archived_cash_count = 0

        def _ingest_history(history_entries):
            nonlocal last_1h_rake, last_24h_rake, last_7d_rake
            for entry in history_entries or []:
                ts = float(entry.get("ts", 0))
                amt = int(entry.get("rake", 0))
                age = now - ts
                if age <= 3600:
                    last_1h_rake += amt
                if age <= 86400:
                    last_24h_rake += amt
                if age <= 7 * 86400:
                    last_7d_rake += amt
                day_key = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
                bucket = by_day.get(day_key)
                if bucket is None:
                    bucket = {"date": day_key, "rake": 0, "hands": 0}
                    by_day[day_key] = bucket
                bucket["rake"] += amt
                bucket["hands"] += 1

        for lt in self.tables.values():
            if lt.game_type != "cash" or lt.is_simulation:
                continue
            active_cash_count += 1
            st = lt.get_rake_stats()
            total_rake += st["total_rake"]
            active_rake += st["total_rake"]
            total_raked_hands += st["raked_hands"]
            total_hands += st["total_hands"]
            total_uptime_seconds += st["uptime_seconds"]
            _ingest_history(lt.rake_history)
            table_rows.append(
                {
                    "table_id": lt.id,
                    "table_name": lt.name,
                    "blinds": st["blinds"],
                    "status": "active",
                    "rake_pct": st["rake_pct"],
                    "rake_cap": st["rake_cap"],
                    "uptime_seconds": st["uptime_seconds"],
                    "total_rake": st["total_rake"],
                    "raked_hands": st["raked_hands"],
                    "total_hands": st["total_hands"],
                    "avg_hourly": st["avg_hourly"],
                }
            )

        for tid, arch in self.archived_tables.items():
            if arch.get("game_type", "cash") != "cash":
                continue
            archived_cash_count += 1
            snap = arch.get("snapshot") or {}
            cfg = snap.get("config") or {}
            a_rake = int(snap.get("rake_total", 0))
            a_raked_hands = int(snap.get("raked_hands", 0))
            a_hands = int(arch.get("hand_number", 0))
            created_at = float(cfg.get("created_at") or arch.get("archived_at") or now)
            archived_at = float(arch.get("archived_at") or now)
            a_uptime = max(0.0, archived_at - created_at)
            a_eff_hours = max(a_uptime / 3600.0, 1.0 / 60.0)
            a_hourly = round(a_rake / a_eff_hours, 2) if a_rake > 0 else 0.0

            total_rake += a_rake
            archived_rake += a_rake
            total_raked_hands += a_raked_hands
            total_hands += a_hands
            total_uptime_seconds += a_uptime
            _ingest_history(snap.get("rake_history", []))
            if a_rake > 0:
                table_rows.append(
                    {
                        "table_id": tid,
                        "table_name": arch.get("name", tid),
                        "blinds": arch.get("blinds", ""),
                        "status": "archived",
                        "rake_pct": float(cfg.get("rake_pct", 0.0)),
                        "rake_cap": int(cfg.get("rake_cap", 0)),
                        "uptime_seconds": round(a_uptime, 1),
                        "total_rake": a_rake,
                        "raked_hands": a_raked_hands,
                        "total_hands": a_hands,
                        "avg_hourly": a_hourly,
                    }
                )

        eff_hours = max(total_uptime_seconds / 3600.0, 1.0 / 60.0)
        avg_hourly = round(total_rake / eff_hours, 2) if total_rake > 0 else 0.0
        avg_daily = round(avg_hourly * 24.0, 2) if total_rake > 0 else 0.0
        avg_per_hand = round(total_rake / total_hands, 2) if total_hands > 0 else 0.0
        avg_per_raked_hand = round(total_rake / total_raked_hands, 2) if total_raked_hands > 0 else 0.0
        daily_breakdown = sorted(by_day.values(), key=lambda x: x["date"], reverse=True)[:14]

        return {
            "total_rake": total_rake,
            "active_rake": active_rake,
            "archived_rake": archived_rake,
            "active_cash_tables": active_cash_count,
            "archived_cash_tables": archived_cash_count,
            "total_raked_hands": total_raked_hands,
            "total_hands": total_hands,
            "total_uptime_seconds": round(total_uptime_seconds, 1),
            "avg_hourly": avg_hourly,
            "avg_daily": avg_daily,
            "avg_per_hand": avg_per_hand,
            "avg_per_raked_hand": avg_per_raked_hand,
            "last_1h_rake": last_1h_rake,
            "last_24h_rake": last_24h_rake,
            "last_7d_rake": last_7d_rake,
            "daily_breakdown": daily_breakdown,
            "tables": table_rows,
        }

    async def set_table_full_gpu(
        self,
        table_id: str,
        enabled: bool,
        acting_admin: Optional[str] = None,
    ) -> dict:
        lt = self.get_table(table_id)
        result = await lt.set_full_gpu(enabled)
        self._log("TABLE_GPU_TOGGLED", table_id=table_id, by=acting_admin, **result)
        self.save_state()
        return result

    def user_participated_in_archived_table(
        self, table_id: str, username: str
    ) -> bool:
        entry = self.archived_tables.get(table_id)
        if not entry or not username:
            return False
        if username in (entry.get("participants") or []):
            return True
        if entry.get("tournament_winner") == username:
            return True
        snap = entry.get("snapshot") or {}
        if username in (snap.get("human_seats") or {}):
            return True
        for e in (snap.get("eliminations") or []) + (
            (snap.get("tournament_state") or {}).get("eliminations") or []
        ):
            if e.get("player") == username:
                return True
        for h in snap.get("hand_archive") or []:
            for hp in h.get("players") or []:
                if hp.get("name") == username:
                    return True
        cur_hand = (snap.get("table") or {}).get("current_hand")
        if cur_hand is not None and hasattr(cur_hand, "players"):
            for p in list(cur_hand.players) + list(getattr(cur_hand, "folded_players", [])):
                if getattr(p, "name", None) == username:
                    return True
        return False

    def list_user_archived_tables(self, username: str) -> List[dict]:
        items = []
        for tid, entry in self.archived_tables.items():
            if not self.user_participated_in_archived_table(tid, username):
                continue
            items.append(
                {
                    "id": entry["id"],
                    "name": entry["name"],
                    "game_type": entry.get("game_type", "cash"),
                    "tournament_winner": entry.get("tournament_winner"),
                    "blinds": entry["blinds"],
                    "small_blind": entry["small_blind"],
                    "max_seats": entry["max_seats"],
                    "hand_number": entry["hand_number"],
                    "card_style": entry.get("card_style", "classic"),
                    "four_color": entry.get("four_color", False),
                    "archived_at": entry["archived_at"],
                    "deleted_by": entry.get("deleted_by"),
                }
            )
        items.sort(key=lambda x: x["archived_at"], reverse=True)
        return items

    def list_archived_tables(self) -> List[dict]:
        items = []
        for entry in self.archived_tables.values():
            items.append(
                {
                    "id": entry["id"],
                    "name": entry["name"],
                    "game_type": entry.get("game_type", "cash"),
                    "tournament_winner": entry.get("tournament_winner"),
                    "blinds": entry["blinds"],
                    "small_blind": entry["small_blind"],
                    "max_seats": entry["max_seats"],
                    "hand_number": entry["hand_number"],
                    "card_style": entry.get("card_style", "classic"),
                    "four_color": entry.get("four_color", False),
                    "archived_at": entry["archived_at"],
                    "deleted_by": entry.get("deleted_by"),
                }
            )
        items.sort(key=lambda x: x["archived_at"], reverse=True)
        return items

    def get_archived_table_history(self, table_id: str) -> dict:
        if table_id not in self.archived_tables:
            raise InvalidActionError(f"Unknown archived table: {table_id!r}")
        entry = self.archived_tables[table_id]
        snap = entry["snapshot"]
        hands = list(snap.get("hand_archive", []))

        # Include in-progress hand if it wasn't already recorded in hand_archive
        cur_hand = snap.get("table", {}).get("current_hand")
        if cur_hand is not None and not any(h["hand_id"] == cur_hand.id for h in hands):
            all_p = list(cur_hand.players) + list(cur_hand.folded_players)
            hand_dict = cur_hand.to_dict(viewer=None)
            hands.append(
                {
                    "hand_number": snap["table"].get("hand_number", 0),
                    "hand_id": cur_hand.id,
                    "timestamp": entry["archived_at"],
                    "in_progress": cur_hand.phase != "HAND_OVER",
                    "board": hand_dict["board"],
                    "pot_total": hand_dict["pot_total"],
                    "showdown": hand_dict["showdown"],
                    "players": [
                        {
                            "name": p.name,
                            "is_bot": p.is_bot,
                            "position": (p.position or "").strip(),
                            "starting_stack": p.starting_stack,
                            "ending_stack": p.stack.value,
                            "won": p.hand_winnings,
                            "net": p.stack.value - p.starting_stack,
                            "cards": _shown_cards_for_history(cur_hand, p),
                            "folded": p.curbet == "Fold",
                        }
                        for p in all_p
                    ],
                    "history": [list(row) for row in cur_hand.history],
                }
            )

        return {
            "id": entry["id"],
            "name": entry["name"],
            "blinds": entry["blinds"],
            "small_blind": entry["small_blind"],
            "max_seats": entry["max_seats"],
            "hand_number": entry["hand_number"],
            "card_style": entry.get("card_style", "classic"),
            "four_color": entry.get("four_color", False),
            "archived_at": entry["archived_at"],
            "deleted_by": entry.get("deleted_by"),
            "hands": hands,
        }

    def resume_archived_table(
        self, table_id: str, acting_admin: Optional[str] = None
    ) -> LiveTable:
        if table_id not in self.archived_tables:
            raise InvalidActionError(f"Unknown archived table: {table_id!r}")
        if table_id in self.tables:
            raise InvalidActionError(f"Table {table_id!r} is already active")
        peek = self.archived_tables[table_id]
        if peek.get("tournament_winner") or (
            (peek.get("snapshot") or {}).get("tournament_state", {}).get("status") == "finished"
        ):
            raise InvalidActionError("Completed tournaments cannot be resumed")

        entry = self.archived_tables.pop(table_id)
        lt = LiveTable.from_snapshot(
            entry["snapshot"],
            get_bankroll=self.get_bankroll,
            on_broadcast=self._handle_table_event,
            bot_delay=self.bot_delay,
            turn_timeout=self.turn_timeout,
            between_hand_delay=self.between_hand_delay,
            get_user_chips_in_play=self.user_chips_in_play,
            get_bot_bankroll=self.get_bot_bankroll,
        )
        # Ensure restored archived table is unpaused (humans were already cashed out on archive)
        lt.paused = False
        lt.pause_reason = None
        lt.controller._paused = False
        self.tables[lt.id] = lt
        self._log("TABLE_RESUMED_FROM_HISTORY", table_id=lt.id, name=lt.name, by=acting_admin)
        self.save_state()
        if self._running:
            lt.start_autonomous_loop()
        return lt

    def purge_archived_table(
        self, table_id: str, acting_admin: Optional[str] = None
    ) -> None:
        if table_id not in self.archived_tables:
            raise InvalidActionError(f"Unknown archived table: {table_id!r}")
        del self.archived_tables[table_id]
        self._log("TABLE_PURGED", table_id=table_id, by=acting_admin)
        self.save_state()

    def purge_all_archived_tables(self, acting_admin: Optional[str] = None) -> int:
        count = len(self.archived_tables)
        if count == 0:
            return 0
        purged_ids = list(self.archived_tables.keys())
        self.archived_tables.clear()
        self._log("ALL_TABLES_PURGED", count=count, table_ids=purged_ids, by=acting_admin)
        self.save_state()
        return count

    # --- Admin Bot Bankroll Management ---

    def bot_seated_tables(self, bot_name: str) -> List[dict]:
        seated = []
        for lt in self.tables.values():
            seat = lt._find_seat(bot_name)
            if seat is not None and seat.is_bot:
                seated.append(
                    {
                        "table_id": lt.id,
                        "table_name": lt.name,
                        "game_type": lt.game_type,
                        "stack": seat.stack.value,
                    }
                )
        return seated

    def bot_chips_in_play(self, bot_name: str) -> int:
        return sum(
            s["stack"]
            for s in self.bot_seated_tables(bot_name)
            if s.get("game_type") != "tournament"
        )

    def list_bots_admin(self) -> List[dict]:
        names = list(dict.fromkeys(list(BOT_NAMES) + list(self.bot_bankrolls.keys())))
        out = []
        for bname in names:
            br = self.get_bot_bankroll(bname)
            seated = self.bot_seated_tables(bname)
            in_play = sum(s["stack"] for s in seated)
            total_equity = br.balance + in_play
            out.append(
                {
                    "name": bname,
                    "balance": br.balance,
                    "starting_balance": br.starting_balance,
                    "chips_in_play": in_play,
                    "total_equity": total_equity,
                    "net": total_equity - br.starting_balance,
                    "seated_tables": seated,
                }
            )
        out.sort(key=lambda b: (-len(b["seated_tables"]), b["name"].lower()))
        return out

    def admin_set_bot_bankroll(
        self, bot_name: str, new_balance: int, acting_admin: Optional[str] = None
    ) -> dict:
        if isinstance(new_balance, bool) or not isinstance(new_balance, int) or new_balance < 0:
            raise InvalidActionError("Bankroll must be a non-negative integer")
        br = self.get_bot_bankroll(bot_name)
        old = br.balance
        br.set_balance_admin(new_balance, chips_in_play_total=self.bot_chips_in_play(bot_name))
        self._log(
            "ADMIN_SET_BOT_BANKROLL",
            bot_name=bot_name,
            old_balance=old,
            new_balance=new_balance,
            by=acting_admin,
        )
        self.save_state()
        return {"name": bot_name, "balance": br.balance}

    def admin_reset_bot_bankrolls(
        self, balance: Optional[int] = None, acting_admin: Optional[str] = None
    ) -> int:
        target = DEFAULT_BOT_BANKROLL if balance is None else int(balance)
        if isinstance(balance, bool) or target < 0:
            raise InvalidActionError("Bankroll must be a non-negative integer")
        names = list(dict.fromkeys(list(BOT_NAMES) + list(self.bot_bankrolls.keys())))
        for bname in names:
            br = self.get_bot_bankroll(bname)
            in_play = self.bot_chips_in_play(bname)
            br.starting_balance = target
            wallet_target = max(0, target - in_play)
            br.set_balance_admin(wallet_target, chips_in_play_total=in_play)
        self._log(
            "ADMIN_RESET_BOT_BANKROLLS",
            count=len(names),
            balance=target,
            by=acting_admin,
        )
        self.save_state()
        return len(names)

    # --- Per-User Queries ---

    def user_chips_in_play(self, username: str) -> int:
        total = 0
        for lt in self.tables.values():
            if lt.game_type == "tournament":
                continue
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

    def get_user_settings(self, username: str) -> dict:
        raw = self.user_settings.get(username, {})
        display_name = (raw.get("display_name") or "").strip() or username
        card_style = raw.get("default_card_style", "classic")
        if card_style not in VALID_CARD_STYLES:
            card_style = "classic"
        back_style = raw.get("default_card_back_style", card_style)
        if back_style not in VALID_CARD_BACK_STYLES:
            back_style = card_style
        bg_theme = raw.get("default_bg_theme", "midnight")
        if bg_theme not in VALID_BG_THEMES:
            bg_theme = "midnight"
        table_theme = raw.get("default_table_theme", "emerald")
        if table_theme not in VALID_TABLE_THEMES:
            table_theme = "emerald"
        buyin_bb = raw.get("default_buyin_bb", 100)
        if buyin_bb not in (0, 50, 100, 150, 200):
            buyin_bb = 100
        winner_style = raw.get("winner_highlight_style", "vintage")
        if winner_style not in VALID_WINNER_STYLES:
            winner_style = "vintage"
        return {
            "display_name": display_name,
            "default_card_style": card_style,
            "default_card_back_style": back_style,
            "default_four_color": bool(raw.get("default_four_color", False)),
            "default_bg_theme": bg_theme,
            "default_table_theme": table_theme,
            "winner_highlight_style": winner_style,
            "auto_focus_bet": bool(raw.get("auto_focus_bet", True)),
            "squared_ui": bool(raw.get("squared_ui", False)),
            "sound_enabled": bool(raw.get("sound_enabled", True)),
            "default_buyin_bb": buyin_bb,
        }

    def get_display_name(self, username: str) -> str:
        return self.get_user_settings(username)["display_name"]

    def get_display_names_map(self) -> Dict[str, str]:
        return {u: self.get_display_name(u) for u in self.auth.users}

    def update_user_settings(
        self,
        username: str,
        display_name: Optional[str] = None,
        default_card_style: Optional[str] = None,
        default_card_back_style: Optional[str] = None,
        default_four_color: Optional[bool] = None,
        default_bg_theme: Optional[str] = None,
        default_table_theme: Optional[str] = None,
        winner_highlight_style: Optional[str] = None,
        auto_focus_bet: Optional[bool] = None,
        squared_ui: Optional[bool] = None,
        sound_enabled: Optional[bool] = None,
        default_buyin_bb: Optional[int] = None,
        apply_to_all_tables: bool = False,
    ) -> dict:
        if username not in self.auth.users:
            raise InvalidActionError(f"Unknown user: {username!r}")
        cur = self.get_user_settings(username)

        if display_name is not None:
            clean = display_name.strip()
            if not clean or len(clean) > 20:
                raise InvalidActionError(
                    "Table display name must be between 1 and 20 characters"
                )
            lower = clean.lower()
            for other in self.auth.users:
                if other == username:
                    continue
                if other.lower() == lower or self.get_display_name(other).lower() == lower:
                    raise InvalidActionError(
                        f"Table name '{clean}' is already in use by another player"
                    )
            cur["display_name"] = clean

        if default_card_style is not None:
            if default_card_style not in VALID_CARD_STYLES:
                raise InvalidActionError(f"Unknown card style: {default_card_style!r}")
            cur["default_card_style"] = default_card_style
        if default_card_back_style is not None:
            if default_card_back_style not in VALID_CARD_BACK_STYLES:
                raise InvalidActionError(
                    f"Unknown card back style: {default_card_back_style!r}"
                )
            cur["default_card_back_style"] = default_card_back_style
        if default_four_color is not None:
            cur["default_four_color"] = bool(default_four_color)
        if default_bg_theme is not None:
            if default_bg_theme not in VALID_BG_THEMES:
                raise InvalidActionError(f"Unknown background theme: {default_bg_theme!r}")
            cur["default_bg_theme"] = default_bg_theme
        if default_table_theme is not None:
            if default_table_theme not in VALID_TABLE_THEMES:
                raise InvalidActionError(f"Unknown table theme: {default_table_theme!r}")
            cur["default_table_theme"] = default_table_theme
        if winner_highlight_style is not None:
            if winner_highlight_style not in VALID_WINNER_STYLES:
                raise InvalidActionError(f"Unknown winning hand style: {winner_highlight_style!r}")
            cur["winner_highlight_style"] = winner_highlight_style
        if auto_focus_bet is not None:
            cur["auto_focus_bet"] = bool(auto_focus_bet)
        if squared_ui is not None:
            cur["squared_ui"] = bool(squared_ui)
        if sound_enabled is not None:
            cur["sound_enabled"] = bool(sound_enabled)
        if default_buyin_bb is not None:
            if isinstance(default_buyin_bb, bool) or default_buyin_bb not in (0, 50, 100, 150, 200):
                raise InvalidActionError("Default buy-in must be 50, 100, 150, 200 BB, or Max (0)")
            cur["default_buyin_bb"] = int(default_buyin_bb)

        self.user_settings[username] = cur

        if apply_to_all_tables:
            user_tables = self.user_table_prefs.get(username, {})
            for tid, pref in list(user_tables.items()):
                keep_reveal = bool(pref.get("reveal_cards", False))
                user_tables[tid] = {
                    "card_style": cur["default_card_style"],
                    "card_back_style": cur["default_card_back_style"],
                    "four_color": cur["default_four_color"],
                    "bg_theme": cur["default_bg_theme"],
                    "table_theme": cur["default_table_theme"],
                    "winner_highlight_style": cur["winner_highlight_style"],
                    "reveal_cards": keep_reveal,
                }

        self._log("USER_SETTINGS_UPDATED", username=username, settings=cur)
        self.save_state()
        return cur

    def get_user_table_pref(self, username: str, table_id: str) -> dict:
        acct = self.auth.users.get(username)
        is_admin = bool(acct and acct.is_admin)
        defaults = self.get_user_settings(username)
        prefs = self.user_table_prefs.get(username, {}).get(table_id, {})
        style = prefs.get("card_style", defaults["default_card_style"])
        if style not in VALID_CARD_STYLES:
            style = defaults["default_card_style"]
        back_style = prefs.get("card_back_style", defaults["default_card_back_style"])
        if back_style not in VALID_CARD_BACK_STYLES:
            back_style = defaults["default_card_back_style"]
        bg_theme = prefs.get("bg_theme", defaults["default_bg_theme"])
        if bg_theme not in VALID_BG_THEMES:
            bg_theme = defaults["default_bg_theme"]
        table_theme = prefs.get("table_theme", defaults["default_table_theme"])
        if table_theme not in VALID_TABLE_THEMES:
            table_theme = defaults["default_table_theme"]
        winner_style = prefs.get("winner_highlight_style", defaults["winner_highlight_style"])
        if winner_style not in VALID_WINNER_STYLES:
            winner_style = defaults["winner_highlight_style"]
        four_color = prefs.get("four_color", defaults["default_four_color"])
        return {
            "card_style": style,
            "card_back_style": back_style,
            "four_color": bool(four_color),
            "bg_theme": bg_theme,
            "table_theme": table_theme,
            "winner_highlight_style": winner_style,
            "reveal_cards": bool(prefs.get("reveal_cards", False)) if is_admin else False,
        }

    def set_user_table_pref(
        self,
        username: str,
        table_id: str,
        card_style: Optional[str] = None,
        card_back_style: Optional[str] = None,
        four_color: Optional[bool] = None,
        bg_theme: Optional[str] = None,
        table_theme: Optional[str] = None,
        winner_highlight_style: Optional[str] = None,
        reveal_cards: Optional[bool] = None,
    ) -> dict:
        self.get_table(table_id)
        acct = self.auth.users.get(username)
        is_admin = bool(acct and acct.is_admin)
        current = self.get_user_table_pref(username, table_id)
        if card_style is not None:
            if card_style not in VALID_CARD_STYLES:
                raise InvalidActionError(f"Unknown card style: {card_style!r}")
            current["card_style"] = card_style
        if card_back_style is not None:
            if card_back_style not in VALID_CARD_BACK_STYLES:
                raise InvalidActionError(f"Unknown card back style: {card_back_style!r}")
            current["card_back_style"] = card_back_style
        if four_color is not None:
            current["four_color"] = bool(four_color)
        if bg_theme is not None:
            if bg_theme not in VALID_BG_THEMES:
                raise InvalidActionError(f"Unknown background theme: {bg_theme!r}")
            current["bg_theme"] = bg_theme
        if table_theme is not None:
            if table_theme not in VALID_TABLE_THEMES:
                raise InvalidActionError(f"Unknown table theme: {table_theme!r}")
            current["table_theme"] = table_theme
        if winner_highlight_style is not None:
            if winner_highlight_style not in VALID_WINNER_STYLES:
                raise InvalidActionError(f"Unknown winning hand style: {winner_highlight_style!r}")
            current["winner_highlight_style"] = winner_highlight_style
        if reveal_cards is not None:
            if not is_admin:
                raise InvalidActionError("Only admins can reveal all cards")
            current["reveal_cards"] = bool(reveal_cards)
        self.user_table_prefs.setdefault(username, {})[table_id] = current
        self._log(
            "USER_TABLE_PREF_UPDATED",
            username=username,
            table_id=table_id,
            card_style=current["card_style"],
            card_back_style=current["card_back_style"],
            four_color=current["four_color"],
            bg_theme=current["bg_theme"],
            table_theme=current["table_theme"],
            winner_highlight_style=current["winner_highlight_style"],
            reveal_cards=current["reveal_cards"],
        )
        self.save_state()
        return current

    def admins_revealing_table(self, table_id: str) -> List[str]:
        """Return sorted list of admin usernames who currently have reveal_cards enabled on `table_id`."""
        revealing = []
        for uname, acct in self.auth.users.items():
            if not acct.is_admin:
                continue
            prefs = self.user_table_prefs.get(uname, {}).get(table_id, {})
            if prefs.get("reveal_cards"):
                revealing.append(uname)
        revealing.sort()
        return revealing

    def get_table_state_for_user(self, table_id: str, viewer: str) -> dict:
        lt = self.get_table(table_id)
        pref = self.get_user_table_pref(viewer, table_id)
        state = lt.get_state(viewer=viewer, reveal_all=pref["reveal_cards"])
        state["card_style"] = pref["card_style"]
        state["card_back_style"] = pref["card_back_style"]
        state["four_color"] = pref["four_color"]
        state["bg_theme"] = pref["bg_theme"]
        state["table_theme"] = pref["table_theme"]
        state["winner_highlight_style"] = pref["winner_highlight_style"]
        state["reveal_cards"] = pref["reveal_cards"]
        state["admin_revealing"] = self.admins_revealing_table(table_id)
        state["disconnected_players"] = sorted(
            lt.all_human_usernames() - self.connected_users
        )
        return state

    def get_room_summary(self, viewer: str) -> dict:
        acct = self.auth.users.get(viewer)
        is_admin = bool(acct and acct.is_admin)
        tables_summary = []
        for lt in self.tables.values():
            if lt.is_simulation and not is_admin:
                continue
            s = lt.get_summary(viewer)
            pref = self.get_user_table_pref(viewer, lt.id)
            s["card_style"] = pref["card_style"]
            s["card_back_style"] = pref["card_back_style"]
            s["four_color"] = pref["four_color"]
            s["bg_theme"] = pref["bg_theme"]
            s["table_theme"] = pref["table_theme"]
            s["winner_highlight_style"] = pref["winner_highlight_style"]
            tables_summary.append(s)

        summary = {
            "viewer": viewer,
            "display_name": self.get_display_name(viewer),
            "display_names": self.get_display_names_map(),
            "settings": self.get_user_settings(viewer),
            "bot_roster": list(BOT_NAMES),
            "is_admin": is_admin,
            "tables": tables_summary,
            "my_archived_tables": self.list_user_archived_tables(viewer),
            "bankroll": self.get_bankroll(viewer).to_dict(
                self.user_active_seats_info(viewer)
            ),
        }
        if is_admin:
            summary["admin_users"] = self.list_users_admin()
            summary["admin_bots"] = self.list_bots_admin()
            summary["archived_tables"] = self.list_archived_tables()
            summary["simulations"] = list_simulation_scenarios()
            summary["admin_rake_overview"] = self.get_room_rake_overview()
            summary["admin_llm_chat"] = bot_chat_llm.get_status()
        return summary

    def get_all_table_states(self, viewer: str) -> Dict[str, dict]:
        acct = self.auth.users.get(viewer)
        is_admin = bool(acct and acct.is_admin)
        return {
            tid: self.get_table_state_for_user(tid, viewer=viewer)
            for tid, lt in self.tables.items()
            if not lt.is_simulation or is_admin
        }
