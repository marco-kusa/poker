import asyncio
import inspect
import logging
import random
import time

from poker.core.engine import InvalidActionError

logger = logging.getLogger(__name__)


class AsyncTableController(object):
    """
    Non-blocking asyncio controller around a `Table` for web servers (WebSockets/SSE).

    - Serializes state mutations with an `asyncio.Lock`.
    - Broadcasts emitted domain events to async/sync subscribers.
    - Runs bot thinking delays (`asyncio.sleep`) and Monte Carlo decisions
      (`asyncio.to_thread`) in a background task without blocking the event loop.
    - Enforces an optional per-turn timeout (`turn_timeout` seconds) for human players,
      auto-checking if possible or auto-folding when time expires.
    """

    def __init__(self, table, turn_timeout=60.0, runout_delay=1.7, is_player_absent=None, absent_delay=0.65):
        self.table = table
        self.turn_timeout = turn_timeout
        self.runout_delay = float(runout_delay or 0.0)
        self.is_player_absent = is_player_absent
        self.absent_delay = float(absent_delay)
        if self.runout_delay > 0:
            self.table.paced_runout = True
        self.lock = asyncio.Lock()
        self._bot_task = None
        self._runout_task = None
        self._timeout_task = None
        self._turn_token = 0
        self._turn_deadline = None
        self._turn_deadline_wall = None
        self._turn_duration = None
        self._turn_player = None
        self._paused = False
        self._paused_remaining = None
        self._paused_duration = None
        self._paused_player = None
        self._paused_hand_id = None

    def subscribe(self, listener):
        return self.table.event_bus.subscribe(listener)

    def unsubscribe(self, listener):
        self.table.event_bus.unsubscribe(listener)

    async def _broadcast_async_only(self, events):
        """
        Sync listeners already fired inside `Table`/`Hand`; notify async listeners here.
        """
        for event in events:
            for listener in list(self.table.event_bus._listeners):
                if inspect.iscoroutinefunction(listener):
                    await listener(event)

    def _cancel_turn_timer(self):
        if self._timeout_task is not None and not self._timeout_task.done():
            self._timeout_task.cancel()
        self._timeout_task = None
        self._turn_deadline = None
        self._turn_deadline_wall = None
        self._turn_duration = None
        self._turn_player = None

    def _sync_turn_timer(self):
        """
        Start or clear the active turn timer based on current hand state.
        Must be called while holding `self.lock` (or before broadcasting).
        """
        self._cancel_turn_timer()
        if self._paused:
            return
        hand = self.table.current_hand
        if (
            hand is None
            or hand.phase != "WAITING_FOR_ACTION"
            or hand.current_actor is None
        ):
            return

        actor = hand.current_actor
        is_absent = (
            not actor.is_bot
            and self.is_player_absent is not None
            and bool(self.is_player_absent(actor.name))
        )
        if not is_absent and (self.turn_timeout is None or self.turn_timeout <= 0):
            return

        self._turn_token += 1
        token = self._turn_token
        self._turn_player = actor.name
        if (
            self._paused_remaining is not None
            and self._paused_hand_id == hand.id
            and self._paused_player == actor.name
        ):
            effective_timeout = max(0.1, float(self._paused_remaining))
            display_duration = float(
                self._paused_duration
                or (self.absent_delay if is_absent else self.turn_timeout)
            )
        else:
            effective_timeout = self.absent_delay if is_absent else self.turn_timeout
            display_duration = effective_timeout
        self._paused_remaining = None
        self._paused_duration = None
        self._paused_player = None
        self._paused_hand_id = None
        self._turn_duration = display_duration
        self._turn_deadline = time.monotonic() + effective_timeout
        self._turn_deadline_wall = time.time() + effective_timeout

        # Enforce timeout auto-action for human players; bots keep their own delay pacing
        if not actor.is_bot:
            self._timeout_task = asyncio.create_task(
                self._handle_turn_timeout(hand.id, actor.name, token, effective_timeout)
            )

    async def _handle_turn_timeout(self, hand_id, player_name, token, timeout_sec):
        try:
            await asyncio.sleep(timeout_sec)
        except asyncio.CancelledError:
            return

        events = None
        async with self.lock:
            cur_hand = self.table.current_hand
            if (
                self._paused
                or token != self._turn_token
                or cur_hand is None
                or cur_hand.id != hand_id
                or cur_hand.phase != "WAITING_FOR_ACTION"
                or cur_hand.current_actor is None
                or cur_hand.current_actor.name != player_name
            ):
                return

            ctx = cur_hand.get_turn_context()
            fallback_action = "Check" if "Check" in ctx["options"] else "Fold"
            events = self.table.submit_action(player_name, fallback_action)
            self._sync_turn_timer()

        if events:
            await self._broadcast_async_only(events)
            self._ensure_bot_driver()
            self._ensure_runout_driver()

    async def extend_turn_timer(self, player_name, extra_seconds):
        """Extend the active turn timer for `player_name` by `extra_seconds` (Time Bank)."""
        extra = float(extra_seconds or 0.0)
        if extra <= 0:
            raise InvalidActionError("Time bank extension must be positive")
        async with self.lock:
            if self._paused:
                raise InvalidActionError("Table is currently paused")
            hand = self.table.current_hand
            if (
                hand is None
                or hand.phase != "WAITING_FOR_ACTION"
                or hand.current_actor is None
                or hand.current_actor.name != player_name
            ):
                raise InvalidActionError("It is not your turn")
            if self._turn_deadline is None:
                raise InvalidActionError("No active turn timer to extend")

            now_mono = time.monotonic()
            now_wall = time.time()
            remaining = max(0.0, self._turn_deadline - now_mono) + extra
            self._cancel_turn_timer()
            self._turn_token += 1
            token = self._turn_token
            self._turn_player = player_name
            self._turn_duration = max(float(self._turn_duration or self.turn_timeout or 60.0), remaining)
            self._turn_deadline = now_mono + remaining
            self._turn_deadline_wall = now_wall + remaining
            self._timeout_task = asyncio.create_task(
                self._handle_turn_timeout(hand.id, player_name, token, remaining)
            )
            return round(remaining, 2)

    async def start_next_hand(self):
        async with self.lock:
            events = self.table.start_next_hand()
            self._sync_turn_timer()
        await self._broadcast_async_only(events)
        self._ensure_bot_driver()
        self._ensure_runout_driver()
        return events

    async def submit_action(self, player_name, action, amount=None):
        async with self.lock:
            events = self.table.submit_action(player_name, action, amount=amount)
            self._sync_turn_timer()
        await self._broadcast_async_only(events)
        self._ensure_bot_driver()
        self._ensure_runout_driver()
        return events

    def get_state(self, viewer=None, reveal_all=False):
        state = self.table.get_state(viewer=viewer, reveal_all=reveal_all)
        hand = self.table.current_hand
        if (
            self._paused
            and self._paused_remaining is not None
            and hand is not None
            and hand.phase == "WAITING_FOR_ACTION"
            and hand.current_actor is not None
            and hand.id == self._paused_hand_id
            and hand.current_actor.name == self._paused_player
        ):
            rem = max(0.0, float(self._paused_remaining))
            dur = float(self._paused_duration or self.turn_timeout or 60.0)
            now_wall = time.time()
            state["turn_timer"] = {
                "player": self._paused_player,
                "duration": dur,
                "remaining": round(rem, 3),
                "server_now": round(now_wall, 3),
                "deadline_at": round(now_wall + rem, 3),
                "token": self._turn_token,
                "paused": True,
            }
        elif (
            self.turn_timeout is not None
            and self.turn_timeout > 0
            and self._turn_deadline is not None
            and hand is not None
            and hand.phase == "WAITING_FOR_ACTION"
            and hand.current_actor is not None
            and hand.current_actor.name == self._turn_player
        ):
            remaining = max(0.0, self._turn_deadline - time.monotonic())
            now_wall = time.time()
            state["turn_timer"] = {
                "player": self._turn_player,
                "duration": self._turn_duration or self.turn_timeout,
                "remaining": round(remaining, 3),
                "server_now": round(now_wall, 3),
                "deadline_at": round(self._turn_deadline_wall or (now_wall + remaining), 3),
                "token": self._turn_token,
                "paused": False,
            }
        else:
            state["turn_timer"] = None
        return state

    def _ensure_bot_driver(self):
        if self._paused:
            return
        hand = self.table.current_hand
        if hand is None or hand.phase != "WAITING_FOR_ACTION":
            return
        actor = hand.current_actor
        if actor is None or not actor.is_bot:
            return
        if self._bot_task is None or self._bot_task.done():
            self._bot_task = asyncio.create_task(self._drive_bots())

    def _ensure_runout_driver(self):
        if self._paused:
            return
        hand = self.table.current_hand
        if hand is None or hand.phase != "RUNOUT":
            return
        if self._runout_task is None or self._runout_task.done():
            self._runout_task = asyncio.create_task(self._drive_runout())

    async def _drive_runout(self):
        while True:
            async with self.lock:
                if self._paused:
                    return
                hand = self.table.current_hand
                if hand is None or hand.phase != "RUNOUT":
                    return
                hand_id = hand.id

            if self.runout_delay > 0:
                await asyncio.sleep(self.runout_delay)

            async with self.lock:
                cur_hand = self.table.current_hand
                if (
                    self._paused
                    or cur_hand is None
                    or cur_hand.id != hand_id
                    or cur_hand.phase != "RUNOUT"
                ):
                    return
                events = self.table.step_runout()
                self._sync_turn_timer()

            if events:
                await self._broadcast_async_only(events)

    async def pause(self):
        """Suspend bot execution, all-in runout, and turn timers while preserving exact remaining turn time."""
        async with self.lock:
            self._paused = True
            hand = self.table.current_hand
            if (
                self._turn_deadline is not None
                and hand is not None
                and hand.phase == "WAITING_FOR_ACTION"
                and hand.current_actor is not None
                and hand.current_actor.name == self._turn_player
            ):
                self._paused_remaining = max(0.1, self._turn_deadline - time.monotonic())
                self._paused_duration = self._turn_duration or self.turn_timeout
                self._paused_player = self._turn_player
                self._paused_hand_id = hand.id
            self._cancel_turn_timer()
            bot_task = self._bot_task
            self._bot_task = None
            runout_task = self._runout_task
            self._runout_task = None
            if bot_task is not None and not bot_task.done():
                bot_task.cancel()
            if runout_task is not None and not runout_task.done():
                runout_task.cancel()

        # Await cancelled tasks outside self.lock to avoid stalling or deadlocking
        if bot_task is not None and not bot_task.done():
            try:
                await bot_task
            except asyncio.CancelledError:
                pass
        if runout_task is not None and not runout_task.done():
            try:
                await runout_task
            except asyncio.CancelledError:
                pass

    async def resume(self):
        """Resume turn timer, bot driver, and all-in runout from the exact saved hand state."""
        async with self.lock:
            self._paused = False
            self._sync_turn_timer()
        self._ensure_bot_driver()
        self._ensure_runout_driver()

    async def _drive_bots(self):
        while True:
            async with self.lock:
                if self._paused:
                    return
                hand = self.table.current_hand
                if hand is None or hand.phase != "WAITING_FOR_ACTION":
                    return
                actor = hand.current_actor
                if actor is None or not actor.is_bot:
                    return
                hand_id = hand.id
                actor_name = actor.name
                bot = actor.agent
                delay = getattr(bot, "delay", None)
                ctx = hand.get_turn_context()
                options = list(ctx["options"])

            # Run potentially CPU-heavy DCFR solver / Monte Carlo off the event loop first
            t_start = time.monotonic()
            if bot is None:
                action, amount = ("Check" if "Check" in options else "Fold"), None
            else:
                try:
                    action, amount = await asyncio.to_thread(bot.decide, hand, actor, options)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.exception("Bot %s decision error; falling back to Check/Fold", actor_name)
                    action, amount = ("Check" if "Check" in options else "Fold"), None
            solve_elapsed = time.monotonic() - t_start

            # Use context-aware human think time if available, else fall back to delay tuple
            if bot is not None and hasattr(bot, "think_time"):
                try:
                    wait_s = bot.think_time(hand, actor, options, action, amount)
                except Exception:
                    wait_s = random.uniform(*delay) if delay else 0.0
            elif delay:
                wait_s = random.uniform(*delay)
            else:
                wait_s = 0.0

            remaining_wait = max(0.0, wait_s - solve_elapsed)
            if remaining_wait > 0:
                await asyncio.sleep(remaining_wait)

            async with self.lock:
                # Re-verify state didn't change (or pause) while bot was thinking
                cur_hand = self.table.current_hand
                if (
                    self._paused
                    or cur_hand is None
                    or cur_hand.id != hand_id
                    or cur_hand.phase != "WAITING_FOR_ACTION"
                    or cur_hand.current_actor is None
                    or cur_hand.current_actor.name != actor_name
                ):
                    return
                try:
                    events = self.table.submit_action(actor_name, action, amount=amount)
                except Exception:
                    logger.exception(
                        "Bot %s submitted invalid action %r (amount=%r); falling back to Check/Fold",
                        actor_name,
                        action,
                        amount,
                    )
                    cur_ctx = cur_hand.get_turn_context()
                    fallback = "Check" if cur_ctx and "Check" in cur_ctx["options"] else "Fold"
                    events = self.table.submit_action(actor_name, fallback)
                self._sync_turn_timer()

            await self._broadcast_async_only(events)
            self._ensure_runout_driver()

    async def wait_for_bots(self):
        """Await any currently running bot or runout task (useful in tests and graceful shutdown)."""
        if self._bot_task is not None:
            await self._bot_task
        if self._runout_task is not None:
            await self._runout_task

    async def close(self):
        self._cancel_turn_timer()
        if self._bot_task is not None and not self._bot_task.done():
            self._bot_task.cancel()
            try:
                await self._bot_task
            except asyncio.CancelledError:
                pass
        if self._runout_task is not None and not self._runout_task.done():
            self._runout_task.cancel()
            try:
                await self._runout_task
            except asyncio.CancelledError:
                pass
