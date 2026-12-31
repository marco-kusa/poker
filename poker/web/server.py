from contextlib import asynccontextmanager
from pathlib import Path
from typing import List, Optional, Set, Tuple

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from poker.core.engine import InvalidActionError
from poker.web.room import DEFAULT_TABLES, PokerRoom

STATIC_DIR = Path(__file__).resolve().parent / "static"

# Maximum time (in seconds) a player can think before auto-checking/folding (None disables)
PLAYER_TURN_TIMEOUT: Optional[float] = 60.0

# Pause between hands on autonomous tables so players/spectators can read showdown results
BETWEEN_HAND_DELAY: float = 3.0


class WebRoomHub(object):
    """Bridges `PokerRoom` multi-table events and connected WebSocket clients."""

    def __init__(
        self,
        table_configs: Optional[List[dict]] = None,
        bot_delay: Optional[Tuple[float, float]] = (1.2, 4.5),
        turn_timeout: Optional[float] = PLAYER_TURN_TIMEOUT,
        between_hand_delay: float = BETWEEN_HAND_DELAY,
        starting_balance: int = 15000,
    ):
        self.connections: Set[WebSocket] = set()
        self.room = PokerRoom(
            table_configs=table_configs or DEFAULT_TABLES,
            on_broadcast=self._on_table_event,
            bot_delay=bot_delay,
            turn_timeout=turn_timeout,
            between_hand_delay=between_hand_delay,
            starting_balance=starting_balance,
        )

    def start(self):
        self.room.start()

    async def close(self):
        await self.room.close()

    async def _broadcast(self, payload: dict):
        dead = []
        for ws in list(self.connections):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.connections.discard(ws)

    async def _on_table_event(self, table_id: str, event: dict):
        if not self.connections:
            return
        lt = self.room.get_table(table_id)
        await self._broadcast(
            {
                "type": "ROOM_EVENT",
                "table_id": table_id,
                "event": event,
                "state": lt.get_state(),
                "room": self.room.get_room_summary(),
            }
        )

    def build_sync_payload(self) -> dict:
        return {
            "type": "ROOM_SYNC",
            "room": self.room.get_room_summary(),
            "table_states": self.room.get_all_table_states(),
        }


def create_app(
    table_configs: Optional[List[dict]] = None,
    bot_delay: Optional[Tuple[float, float]] = (1.2, 4.5),
    turn_timeout: Optional[float] = PLAYER_TURN_TIMEOUT,
    between_hand_delay: float = BETWEEN_HAND_DELAY,
    starting_balance: int = 15000,
    auto_start: bool = True,
) -> FastAPI:
    hub = WebRoomHub(
        table_configs=table_configs,
        bot_delay=bot_delay,
        turn_timeout=turn_timeout,
        between_hand_delay=between_hand_delay,
        starting_balance=starting_balance,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if auto_start:
            hub.start()
        try:
            yield
        finally:
            await hub.close()

    app = FastAPI(title="Texas Hold'em — Multi-Table Poker Room", lifespan=lifespan)
    app.state.hub = hub
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/")
    async def index():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/api/room")
    async def api_room():
        return hub.build_sync_payload()

    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket):
        await ws.accept()
        hub.connections.add(ws)
        try:
            await ws.send_json(hub.build_sync_payload())
            while True:
                msg = await ws.receive_json()
                mtype = msg.get("type")
                table_id = msg.get("table_id")
                try:
                    if mtype == "SIT_IN":
                        lt = hub.room.get_table(table_id)
                        buy_in = msg.get("buy_in")
                        if buy_in is not None and not isinstance(buy_in, bool):
                            try:
                                buy_in = int(buy_in)
                            except (TypeError, ValueError):
                                raise InvalidActionError("Buy-in must be an integer")
                        await lt.sit_in(buy_in=buy_in)
                    elif mtype == "LEAVE_TABLE":
                        lt = hub.room.get_table(table_id)
                        await lt.leave()
                    elif mtype == "ACTION":
                        lt = hub.room.get_table(table_id)
                        action = msg.get("action")
                        amount = msg.get("amount")
                        if amount is not None and not isinstance(amount, bool):
                            try:
                                amount = int(amount)
                            except (TypeError, ValueError):
                                raise InvalidActionError("Bet amount must be an integer")
                        await lt.submit_action(action, amount=amount)
                    elif mtype == "RESET_BANKROLL":
                        await hub.room.reset_bankroll()
                        await hub._broadcast(hub.build_sync_payload())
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
