from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional, Set, Tuple

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from poker.core.controller import AsyncTableController
from poker.core.engine import InvalidActionError, Player, Table
from poker.core.seats import PLAYERS

STATIC_DIR = Path(__file__).resolve().parent / "static"

# Maximum time (in seconds) a player can think before auto-checking/folding (None disables)
PLAYER_TURN_TIMEOUT: Optional[float] = 60.0


def _build_default_table(
    bot_delay: Optional[Tuple[float, float]] = (0.7, 1.5),
    persist: bool = True,
) -> Table:
    seats = [Player(*args, **kwargs) for args, kwargs in PLAYERS()]
    for p in seats:
        if p.agent is not None:
            p.agent.delay = bot_delay
    return Table(seats=seats, dealer_idx=0, persist=persist, clear_screen=False)


class WebGameHub(object):
    """Bridges `AsyncTableController` events and client WebSocket connections."""

    def __init__(
        self,
        bot_delay: Optional[Tuple[float, float]] = (0.7, 1.5),
        persist: bool = True,
        turn_timeout: Optional[float] = PLAYER_TURN_TIMEOUT,
    ):
        self.bot_delay = bot_delay
        self.persist = persist
        self.turn_timeout = turn_timeout
        self.connections: Set[WebSocket] = set()
        self.controller = self._new_controller()

    def _new_controller(self) -> AsyncTableController:
        table = _build_default_table(bot_delay=self.bot_delay, persist=self.persist)
        controller = AsyncTableController(table, turn_timeout=self.turn_timeout)
        controller.subscribe(self._on_engine_event)
        return controller

    @property
    def viewer_name(self) -> Optional[str]:
        me = next((p for p in self.controller.table.seats if not p.is_bot), None)
        if me is not None:
            return me.name
        hand = self.controller.table.current_hand
        if hand is not None:
            all_p = list(hand.players) + list(hand.folded_players)
            me = next((p for p in all_p if not p.is_bot), None)
            if me is not None:
                return me.name
        return "Player0"

    def get_state(self) -> dict:
        return self.controller.get_state(viewer=self.viewer_name)

    async def _broadcast(self, payload: dict):
        dead = []
        for ws in list(self.connections):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.connections.discard(ws)

    async def _on_engine_event(self, event: dict):
        await self._broadcast(
            {
                "type": "EVENT",
                "event": event,
                "viewer": self.viewer_name,
                "state": self.get_state(),
            }
        )

    async def reset_session(self):
        await self.controller.close()
        self.controller = self._new_controller()
        await self._broadcast(
            {
                "type": "STATE_SYNC",
                "viewer": self.viewer_name,
                "state": self.get_state(),
            }
        )

    async def close(self):
        await self.controller.close()


def create_app(
    bot_delay: Optional[Tuple[float, float]] = (0.7, 1.5),
    persist: bool = True,
    turn_timeout: Optional[float] = PLAYER_TURN_TIMEOUT,
) -> FastAPI:
    hub = WebGameHub(
        bot_delay=bot_delay, persist=persist, turn_timeout=turn_timeout
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        await hub.close()

    app = FastAPI(title="Texas Hold'em Web Interface", lifespan=lifespan)
    app.state.hub = hub
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/")
    async def index():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/state")
    async def api_state():
        return {"viewer": hub.viewer_name, "state": hub.get_state()}

    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket):
        await ws.accept()
        hub.connections.add(ws)
        try:
            await ws.send_json(
                {
                    "type": "STATE_SYNC",
                    "viewer": hub.viewer_name,
                    "state": hub.get_state(),
                }
            )
            while True:
                msg = await ws.receive_json()
                mtype = msg.get("type")
                try:
                    if mtype == "START_HAND":
                        await hub.controller.start_next_hand()
                    elif mtype == "ACTION":
                        action = msg.get("action")
                        amount = msg.get("amount")
                        if amount is not None and not isinstance(amount, bool):
                            try:
                                amount = int(amount)
                            except (TypeError, ValueError):
                                raise InvalidActionError("Bet amount must be an integer")
                        await hub.controller.submit_action(
                            hub.viewer_name, action, amount=amount
                        )
                    elif mtype == "NEW_SESSION":
                        await hub.reset_session()
                    elif mtype == "PING":
                        await ws.send_json({"type": "PONG"})
                    else:
                        await ws.send_json(
                            {
                                "type": "ERROR",
                                "message": f"Unknown message type: {mtype!r}",
                            }
                        )
                except InvalidActionError as exc:
                    await ws.send_json({"type": "ERROR", "message": str(exc)})
        except WebSocketDisconnect:
            pass
        finally:
            hub.connections.discard(ws)

    return app


app = create_app()
