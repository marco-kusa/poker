import asyncio
import inspect
import random


class AsyncTableController(object):
    """
    Non-blocking asyncio controller around a `Table` for web servers (WebSockets/SSE).

    - Serializes state mutations with an `asyncio.Lock`.
    - Broadcasts emitted domain events to async/sync subscribers.
    - Runs bot thinking delays (`asyncio.sleep`) and Monte Carlo decisions
      (`asyncio.to_thread`) in a background task without blocking the event loop.
    """

    def __init__(self, table):
        self.table = table
        self.lock = asyncio.Lock()
        self._bot_task = None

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

    async def start_next_hand(self):
        async with self.lock:
            events = self.table.start_next_hand()
        await self._broadcast_async_only(events)
        self._ensure_bot_driver()
        return events

    async def submit_action(self, player_name, action, amount=None):
        async with self.lock:
            events = self.table.submit_action(player_name, action, amount=amount)
        await self._broadcast_async_only(events)
        self._ensure_bot_driver()
        return events

    def get_state(self, viewer=None):
        return self.table.get_state(viewer=viewer)

    def _ensure_bot_driver(self):
        hand = self.table.current_hand
        if hand is None or hand.phase != "WAITING_FOR_ACTION":
            return
        actor = hand.current_actor
        if actor is None or not actor.is_bot:
            return
        if self._bot_task is None or self._bot_task.done():
            self._bot_task = asyncio.create_task(self._drive_bots())

    async def _drive_bots(self):
        while True:
            async with self.lock:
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

            if delay:
                await asyncio.sleep(random.uniform(*delay))

            # Run potentially CPU-heavy Monte Carlo off the event loop
            action, amount = await asyncio.to_thread(bot.decide, hand, actor, options)

            async with self.lock:
                # Re-verify state didn't change while bot was thinking
                cur_hand = self.table.current_hand
                if (
                    cur_hand is None
                    or cur_hand.id != hand_id
                    or cur_hand.phase != "WAITING_FOR_ACTION"
                    or cur_hand.current_actor is None
                    or cur_hand.current_actor.name != actor_name
                ):
                    return
                events = self.table.submit_action(actor_name, action, amount=amount)

            await self._broadcast_async_only(events)

    async def wait_for_bots(self):
        """Await any currently running bot task (useful in tests and graceful shutdown)."""
        if self._bot_task is not None:
            await self._bot_task

    async def close(self):
        if self._bot_task is not None and not self._bot_task.done():
            self._bot_task.cancel()
            try:
                await self._bot_task
            except asyncio.CancelledError:
                pass
