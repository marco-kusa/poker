from contextlib import asynccontextmanager
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from poker.core.engine import InvalidActionError
from poker.web.auth import (
    DEFAULT_ADMIN_PASSWORD,
    DEFAULT_ADMIN_USERNAME,
    SESSION_COOKIE_NAME,
    UserAccount,
)
from poker.web.persistence import StateStore
from poker.web.room import DEFAULT_TABLES, PokerRoom

STATIC_DIR = Path(__file__).resolve().parent / "static"
DEFAULT_DATA_DIR = Path(__file__).resolve().parents[2] / "data"

# Maximum time (in seconds) a player can think before auto-checking/folding (None disables)
PLAYER_TURN_TIMEOUT: Optional[float] = 60.0

# Pause between hands on autonomous tables so players/spectators can read showdown results
BETWEEN_HAND_DELAY: float = 3.0


class LoginBody(BaseModel):
    username: str
    password: str


class CreateUserBody(BaseModel):
    username: str
    password: str
    balance: int = 15000
    is_admin: bool = False


class SetBankrollBody(BaseModel):
    balance: int


class SetPasswordBody(BaseModel):
    password: str


class WebRoomHub(object):
    """Bridges `PokerRoom` multi-user events and authenticated WebSocket connections."""

    def __init__(
        self,
        table_configs: Optional[List[dict]] = None,
        bot_delay: Optional[Tuple[float, float]] = (1.2, 4.5),
        turn_timeout: Optional[float] = PLAYER_TURN_TIMEOUT,
        between_hand_delay: float = BETWEEN_HAND_DELAY,
        starting_balance: int = 15000,
        data_dir: Optional[Path] = DEFAULT_DATA_DIR,
    ):
        self.connections: Dict[WebSocket, str] = {}  # ws -> authenticated username
        store = StateStore(data_dir) if data_dir is not None else None
        self.room = PokerRoom(
            table_configs=table_configs or DEFAULT_TABLES,
            on_broadcast=self._on_table_event,
            bot_delay=bot_delay,
            turn_timeout=turn_timeout,
            between_hand_delay=between_hand_delay,
            starting_balance=starting_balance,
            state_store=store,
        )

    def start(self):
        self.room.start()

    async def close(self):
        await self.room.close()

    def connected_usernames(self) -> Set[str]:
        return set(self.connections.values())

    async def _send_safe(self, ws: WebSocket, payload: dict) -> bool:
        try:
            await ws.send_json(payload)
            return True
        except Exception:
            self.connections.pop(ws, None)
            return False

    async def _on_table_event(self, table_id: str, event: dict):
        if not self.connections:
            return
        lt = self.room.get_table(table_id)
        for ws, username in list(self.connections.items()):
            await self._send_safe(
                ws,
                {
                    "type": "ROOM_EVENT",
                    "table_id": table_id,
                    "event": event,
                    "state": lt.get_state(viewer=username),
                    "room": self.room.get_room_summary(viewer=username),
                },
            )

    def build_sync_payload(self, viewer: str) -> dict:
        return {
            "type": "ROOM_SYNC",
            "room": self.room.get_room_summary(viewer=viewer),
            "table_states": self.room.get_all_table_states(viewer=viewer),
        }

    async def broadcast_sync_all(self, extra_message: Optional[dict] = None):
        for ws, username in list(self.connections.items()):
            await self._send_safe(ws, self.build_sync_payload(viewer=username))
            if extra_message is not None:
                await self._send_safe(ws, extra_message)

    async def disconnect_user_sockets(self, username: str):
        for ws, uname in list(self.connections.items()):
            if uname == username:
                self.connections.pop(ws, None)
                try:
                    await ws.close(code=4401, reason="Account removed")
                except Exception:
                    pass


def create_app(
    table_configs: Optional[List[dict]] = None,
    bot_delay: Optional[Tuple[float, float]] = (1.2, 4.5),
    turn_timeout: Optional[float] = PLAYER_TURN_TIMEOUT,
    between_hand_delay: float = BETWEEN_HAND_DELAY,
    starting_balance: int = 15000,
    auto_start: bool = True,
    data_dir: Optional[Path] = DEFAULT_DATA_DIR,
) -> FastAPI:
    hub = WebRoomHub(
        table_configs=table_configs,
        bot_delay=bot_delay,
        turn_timeout=turn_timeout,
        between_hand_delay=between_hand_delay,
        starting_balance=starting_balance,
        data_dir=data_dir,
    )

    def _get_current_user(request: Request) -> Optional[UserAccount]:
        token = request.cookies.get(SESSION_COOKIE_NAME)
        return hub.room.auth.get_user_for_token(token)

    def _require_user(request: Request) -> UserAccount:
        user = _get_current_user(request)
        if user is None:
            raise HTTPException(status_code=401, detail="Authentication required")
        return user

    def _require_admin(request: Request) -> UserAccount:
        user = _require_user(request)
        if not user.is_admin:
            raise HTTPException(status_code=403, detail="Admin access required")
        return user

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

    # --- Auth Endpoints ---

    @app.get("/api/me")
    async def api_me(request: Request):
        user = _get_current_user(request)
        if user is None:
            return {"authenticated": False, "user": None}
        return {"authenticated": True, "user": user.to_public_dict()}

    @app.post("/api/login")
    async def api_login(body: LoginBody, response: Response):
        user = hub.room.auth.authenticate(body.username, body.password)
        if user is None:
            raise HTTPException(status_code=401, detail="Invalid username or password")
        token = hub.room.auth.create_session(user.username)
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=token,
            httponly=True,
            samesite="lax",
            path="/",
        )
        hub.room._log("USER_LOGIN", username=user.username, is_admin=user.is_admin)
        return {"authenticated": True, "user": user.to_public_dict()}

    @app.post("/api/logout")
    async def api_logout(request: Request, response: Response):
        token = request.cookies.get(SESSION_COOKIE_NAME)
        user = hub.room.auth.get_user_for_token(token)
        hub.room.auth.revoke_session(token)
        response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
        if user is not None:
            hub.room._log("USER_LOGOUT", username=user.username)
        return {"authenticated": False}

    # --- Protected Room Endpoint ---

    @app.get("/api/room")
    async def api_room(request: Request):
        user = _require_user(request)
        return hub.build_sync_payload(viewer=user.username)

    # --- Admin Endpoints ---

    @app.get("/api/admin/users")
    async def api_admin_list_users(request: Request):
        _require_admin(request)
        return {"users": hub.room.list_users_admin()}

    @app.post("/api/admin/users", status_code=201)
    async def api_admin_create_user(body: CreateUserBody, request: Request):
        admin = _require_admin(request)
        try:
            acct = hub.room.create_user(
                username=body.username,
                password=body.password,
                balance=body.balance,
                is_admin=body.is_admin,
                acting_admin=admin.username,
            )
        except InvalidActionError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        await hub.broadcast_sync_all()
        return {"user": acct.to_public_dict(), "users": hub.room.list_users_admin()}

    @app.patch("/api/admin/users/{username}/bankroll")
    async def api_admin_set_bankroll(
        username: str, body: SetBankrollBody, request: Request
    ):
        admin = _require_admin(request)
        try:
            hub.room.set_user_bankroll(
                username, body.balance, acting_admin=admin.username
            )
        except InvalidActionError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        await hub.broadcast_sync_all()
        return {"users": hub.room.list_users_admin()}

    @app.patch("/api/admin/users/{username}/password")
    async def api_admin_set_password(
        username: str, body: SetPasswordBody, request: Request
    ):
        admin = _require_admin(request)
        try:
            hub.room.set_user_password(
                username, body.password, acting_admin=admin.username
            )
        except InvalidActionError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"ok": True}

    @app.delete("/api/admin/users/{username}")
    async def api_admin_delete_user(username: str, request: Request):
        admin = _require_admin(request)
        try:
            await hub.room.delete_user(username, acting_admin=admin.username)
        except InvalidActionError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        await hub.disconnect_user_sockets(username)
        await hub.broadcast_sync_all()
        return {"users": hub.room.list_users_admin()}

    # --- Authenticated WebSocket ---

    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket):
        token = ws.cookies.get(SESSION_COOKIE_NAME)
        user = hub.room.auth.get_user_for_token(token)
        if user is None:
            await ws.close(code=4401, reason="Authentication required")
            return

        await ws.accept()
        username = user.username
        hub.connections[ws] = username
        try:
            await hub.room.on_user_connected(username, hub.connected_usernames())
            await hub._send_safe(ws, hub.build_sync_payload(viewer=username))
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
                        await lt.sit_in(username, buy_in=buy_in)
                    elif mtype == "LEAVE_TABLE":
                        lt = hub.room.get_table(table_id)
                        await lt.leave(username)
                    elif mtype == "ACTION":
                        lt = hub.room.get_table(table_id)
                        action = msg.get("action")
                        amount = msg.get("amount")
                        if amount is not None and not isinstance(amount, bool):
                            try:
                                amount = int(amount)
                            except (TypeError, ValueError):
                                raise InvalidActionError("Bet amount must be an integer")
                        await lt.submit_action(username, action, amount=amount)
                    elif mtype == "CREATE_TABLE":
                        name = msg.get("name", "")
                        sb = msg.get("small_blind", 10)
                        max_seats = msg.get("max_seats", 6)
                        default_buy_in = msg.get("default_buy_in")
                        try:
                            if isinstance(sb, bool):
                                raise ValueError
                            sb = int(sb)
                            if isinstance(max_seats, bool):
                                raise ValueError
                            max_seats = int(max_seats)
                            if default_buy_in is not None:
                                if isinstance(default_buy_in, bool):
                                    raise ValueError
                                default_buy_in = int(default_buy_in)
                        except (TypeError, ValueError):
                            raise InvalidActionError("Invalid table numeric parameters")

                        lt = hub.room.create_table(
                            name=name,
                            small_blind=sb,
                            max_seats=max_seats,
                            default_buy_in=default_buy_in,
                        )
                        await hub.broadcast_sync_all()
                        await hub._send_safe(
                            ws, {"type": "TABLE_CREATED", "table_id": lt.id}
                        )
                    elif mtype == "DELETE_TABLE":
                        await hub.room.delete_table(table_id)
                        await hub.broadcast_sync_all(
                            extra_message={
                                "type": "TABLE_DELETED",
                                "table_id": table_id,
                            }
                        )
                    elif mtype == "PING":
                        await hub._send_safe(ws, {"type": "PONG"})
                    else:
                        await hub._send_safe(
                            ws,
                            {
                                "type": "ERROR",
                                "message": f"Unknown message type: {mtype!r}",
                            },
                        )
                except InvalidActionError as exc:
                    await hub._send_safe(ws, {"type": "ERROR", "message": str(exc)})
        except WebSocketDisconnect:
            pass
        finally:
            hub.connections.pop(ws, None)
            await hub.room.on_user_disconnected(username, hub.connected_usernames())

    return app


app = create_app()
