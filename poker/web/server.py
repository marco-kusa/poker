import ast
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime
from html import escape
import os
from pathlib import Path
import re
import sys
import time
from typing import Dict, List, Optional, Set, Tuple

from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import poker.core.bot as bot_mod
from poker.core.engine import InvalidActionError
from poker.core.llm_chat import bot_chat_llm
from poker.web.auth import (
    DEFAULT_ADMIN_PASSWORD,
    DEFAULT_ADMIN_USERNAME,
    SESSION_COOKIE_NAME,
    SESSION_TTL_SECONDS,
    UserAccount,
)
from poker.web.persistence import StateStore
import poker.web.room as room_mod
from poker.web.room import DEFAULT_TABLES, PokerRoom

STATIC_DIR = Path(__file__).resolve().parent / "static"
DEFAULT_DATA_DIR = Path(__file__).resolve().parents[2] / "data"

# Maximum time (in seconds) a player can think before auto-checking/folding (None disables)
PLAYER_TURN_TIMEOUT: Optional[float] = 60.0

# Pause between hands on autonomous tables after every hand (fold-out or showdown)
BETWEEN_HAND_DELAY: float = 5.0


class LoginBody(BaseModel):
    username: str
    password: str


class ReloadAssetsBody(BaseModel):
    mode: str = "soft"  # "soft" (CSS/cards/chips/constants) or "full" (reload all clients)


class AutoReloadBody(BaseModel):
    enabled: bool


class LlmChatLoadBody(BaseModel):
    model_id: Optional[str] = None
    device: Optional[str] = None


class LlmChatToggleBody(BaseModel):
    enabled: bool


class CreateUserBody(BaseModel):
    username: str
    password: str
    balance: int = 15000
    is_admin: bool = False


class SetBankrollBody(BaseModel):
    balance: int


class SetPasswordBody(BaseModel):
    password: str


class RenameTableBody(BaseModel):
    name: str


class SetDisplayNameBody(BaseModel):
    display_name: str


class UpdateUserSettingsBody(BaseModel):
    display_name: Optional[str] = None
    default_card_style: Optional[str] = None
    default_card_back_style: Optional[str] = None
    default_four_color: Optional[bool] = None
    default_bg_theme: Optional[str] = None
    default_table_theme: Optional[str] = None
    winner_highlight_style: Optional[str] = None
    auto_focus_bet: Optional[bool] = None
    squared_ui: Optional[bool] = None
    sound_enabled: Optional[bool] = None
    default_buyin_bb: Optional[int] = None
    apply_to_all_tables: bool = False


class WebRoomHub(object):
    """Bridges `PokerRoom` multi-user events and authenticated WebSocket connections."""

    def __init__(
        self,
        table_configs: Optional[List[dict]] = None,
        bot_delay: Optional[Tuple[float, float]] = (1.8, 6.75),
        turn_timeout: Optional[float] = PLAYER_TURN_TIMEOUT,
        between_hand_delay: float = BETWEEN_HAND_DELAY,
        starting_balance: int = 15000,
        data_dir: Optional[Path] = DEFAULT_DATA_DIR,
    ):
        self.connections: Dict[WebSocket, str] = {}  # ws -> authenticated username
        self.asset_version: str = str(int(time.time()))
        self.auto_reload_assets: bool = False
        self._watch_task: Optional[asyncio.Task] = None
        self._llm_autoload_task: Optional[asyncio.Task] = None
        self._asset_mtimes: Dict[str, float] = {}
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
        self.set_auto_reload(False)
        if self._llm_autoload_task is not None and not self._llm_autoload_task.done():
            self._llm_autoload_task.cancel()
        await self.room.close()

    def _scan_asset_mtimes(self) -> Dict[str, float]:
        out: Dict[str, float] = {}
        if STATIC_DIR.exists():
            for p in STATIC_DIR.rglob("*"):
                if p.is_file():
                    try:
                        out[str(p.relative_to(STATIC_DIR))] = p.stat().st_mtime
                    except OSError:
                        pass
        for py_path in (Path(bot_mod.__file__), Path(room_mod.__file__)):
            try:
                out[f"py:{py_path.name}"] = py_path.stat().st_mtime
            except OSError:
                pass
        return out

    def reload_server_constants(self) -> List[str]:
        """Safely hot-reload literal constants (BOT_NAMES, VALID_*_STYLES/THEMES) from disk."""
        updated: List[str] = []

        def _extract_literals(path: Path, names: Set[str]) -> Dict[str, object]:
            found: Dict[str, object] = {}
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"))
            except Exception:
                return found
            for node in tree.body:
                if isinstance(node, ast.Assign):
                    for tgt in node.targets:
                        if isinstance(tgt, ast.Name) and tgt.id in names:
                            try:
                                found[tgt.id] = ast.literal_eval(node.value)
                            except Exception:
                                pass
            return found

        bot_lits = _extract_literals(Path(bot_mod.__file__), {"BOT_NAMES"})
        new_bots = bot_lits.get("BOT_NAMES")
        if isinstance(new_bots, list) and all(isinstance(x, str) for x in new_bots) and new_bots:
            if list(bot_mod.BOT_NAMES) != new_bots:
                bot_mod.BOT_NAMES[:] = new_bots
                for lt in self.room.tables.values():
                    existing = {p.name for p in lt.table.seats} | set(lt._name_pool)
                    for nm in new_bots:
                        if nm not in existing:
                            lt._name_pool.append(nm)
                updated.append("BOT_NAMES")

        room_lits = _extract_literals(
            Path(room_mod.__file__),
            {
                "VALID_CARD_STYLES",
                "VALID_CARD_BACK_STYLES",
                "VALID_BG_THEMES",
                "VALID_TABLE_THEMES",
            },
        )
        for key, val in room_lits.items():
            if isinstance(val, (tuple, list)) and all(isinstance(x, str) for x in val) and val:
                tup = tuple(val)
                if getattr(room_mod, key, None) != tup:
                    setattr(room_mod, key, tup)
                    updated.append(key)

        return updated

    async def trigger_asset_reload(
        self, mode: str = "soft", by: Optional[str] = None
    ) -> dict:
        clean_mode = "full" if mode == "full" else "soft"
        self.asset_version = str(int(time.time() * 1000))
        updated_constants = self.reload_server_constants()
        payload = {
            "type": "ASSETS_RELOADED",
            "asset_version": self.asset_version,
            "mode": clean_mode,
            "by": by,
            "updated_constants": updated_constants,
        }
        for ws in list(self.connections.keys()):
            await self._send_safe(ws, payload)
        self.room._log(
            "ASSETS_RELOADED",
            mode=clean_mode,
            asset_version=self.asset_version,
            updated_constants=updated_constants,
            by=by,
        )
        return {
            "asset_version": self.asset_version,
            "mode": clean_mode,
            "updated_constants": updated_constants,
            "auto_reload": self.auto_reload_assets,
        }

    def set_auto_reload(self, enabled: bool):
        self.auto_reload_assets = bool(enabled)
        if self.auto_reload_assets:
            self._asset_mtimes = self._scan_asset_mtimes()
            if self._watch_task is None or self._watch_task.done():
                try:
                    loop = asyncio.get_running_loop()
                    self._watch_task = loop.create_task(self._watch_assets_loop())
                except RuntimeError:
                    pass
        else:
            if self._watch_task is not None and not self._watch_task.done():
                self._watch_task.cancel()
            self._watch_task = None

    async def _watch_assets_loop(self):
        try:
            while self.auto_reload_assets:
                await asyncio.sleep(1.5)
                current = self._scan_asset_mtimes()
                changed = [
                    k
                    for k, mtime in current.items()
                    if self._asset_mtimes.get(k) != mtime
                ]
                if changed:
                    self._asset_mtimes = current
                    needs_full = any(
                        c in ("app.js", "index.html") for c in changed
                    )
                    await self.trigger_asset_reload(
                        mode="full" if needs_full else "soft",
                        by="auto-watch",
                    )
        except asyncio.CancelledError:
            return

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
        if event.get("type") == "SIMULATION_FINISHED":
            await self.broadcast_sync_all(
                extra_message={
                    "type": "TABLE_DELETED",
                    "table_id": table_id,
                }
            )
            return
        if event.get("type") == "TABLE_CHAT":
            for client_ws in list(self.connections.keys()):
                await self._send_safe(client_ws, event)
            return
        if event.get("type") == "TABLE_CLOSED":
            await self.broadcast_sync_all(
                extra_message={
                    "type": "TABLE_CLOSED",
                    "table_id": table_id,
                    "table_name": event.get("table_name", ""),
                    "closed_by": event.get("closed_by"),
                }
            )
            return
        if event.get("type") == "TOURNAMENT_FINISHED" or table_id not in self.room.tables:
            await self.broadcast_sync_all(
                extra_message={
                    "type": "TOURNAMENT_ARCHIVED",
                    "table_id": table_id,
                    "table_name": event.get("table_name", ""),
                    "winner": event.get("winner", ""),
                }
            )
            return
        lt = self.room.tables.get(table_id)
        is_sim = bool(lt and lt.is_simulation)
        for ws, username in list(self.connections.items()):
            if is_sim:
                acct = self.room.auth.users.get(username)
                if not (acct and acct.is_admin):
                    continue
            await self._send_safe(
                ws,
                {
                    "type": "ROOM_EVENT",
                    "table_id": table_id,
                    "event": event,
                    "state": self.room.get_table_state_for_user(
                        table_id, viewer=username
                    ),
                    "room": self.room.get_room_summary(viewer=username),
                },
            )

    def build_sync_payload(self, viewer: str) -> dict:
        return {
            "type": "ROOM_SYNC",
            "room": self.room.get_room_summary(viewer=viewer),
            "table_states": self.room.get_all_table_states(viewer=viewer),
            "asset_version": self.asset_version,
            "auto_reload_assets": self.auto_reload_assets,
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
    bot_delay: Optional[Tuple[float, float]] = (1.8, 6.75),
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

    def _get_session_token(request: Request) -> Optional[str]:
        auth_hdr = request.headers.get("authorization", "")
        if auth_hdr.lower().startswith("bearer "):
            tok = auth_hdr[7:].strip()
            if tok:
                return tok
        hdr_tok = request.headers.get("x-poker-token")
        if hdr_tok:
            return hdr_tok.strip()
        q_tok = request.query_params.get("token")
        if q_tok:
            return q_tok.strip()
        return request.cookies.get(SESSION_COOKIE_NAME)

    def _get_current_user(request: Request) -> Optional[UserAccount]:
        token = _get_session_token(request)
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

    @app.middleware("http")
    async def no_stale_static_cache(request: Request, call_next):
        response = await call_next(request)
        if (
            request.url.path.startswith("/static/")
            or request.url.path == "/"
            or response.headers.get("content-type", "").startswith("text/html")
        ):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
        return response

    def _render_index_html() -> HTMLResponse:
        raw = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        v = hub.asset_version
        raw = re.sub(
            r"/static/(styles\.css|app\.js)\?v=[A-Za-z0-9_-]+",
            rf"/static/\1?v={v}",
            raw,
        )
        return HTMLResponse(
            content=raw,
            headers={
                "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )

    @app.get("/static/app.js")
    async def serve_app_js():
        raw = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
        v = hub.asset_version
        raw = re.sub(
            r"/static/(cards\.js|chips\.js|sounds\.js)\?v=[A-Za-z0-9_-]+",
            rf"/static/\1?v={v}",
            raw,
        )
        return PlainTextResponse(
            content=raw,
            media_type="application/javascript; charset=utf-8",
            headers={
                "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/")
    async def index():
        return _render_index_html()

    # --- Auth Endpoints ---

    @app.get("/api/me")
    async def api_me(request: Request):
        token = _get_session_token(request)
        user = hub.room.auth.get_user_for_token(token)
        if user is None:
            return {"authenticated": False, "user": None}
        return {"authenticated": True, "user": user.to_public_dict(), "token": token}

    @app.post("/api/login")
    async def api_login(body: LoginBody, request: Request, response: Response):
        user = hub.room.auth.authenticate(body.username, body.password)
        if user is None:
            raise HTTPException(status_code=401, detail="Invalid username or password")

        # Override any previous browser session (cookie or header) so only one user is active at once
        prev_tokens = {
            t
            for t in (
                _get_session_token(request),
                request.cookies.get(SESSION_COOKIE_NAME),
            )
            if t
        }
        prev_users = set()
        for old_tok in prev_tokens:
            old_u = hub.room.auth.get_user_for_token(old_tok)
            if old_u is not None and old_u.username != user.username:
                prev_users.add(old_u.username)
            hub.room.auth.revoke_session(old_tok)

        token = hub.room.auth.create_session(user.username)
        hub.room.save_state()

        for old_uname in prev_users:
            await hub.disconnect_user_sockets(old_uname)
            await hub.room.on_user_disconnected(
                old_uname,
                hub.connected_usernames() - {old_uname},
                logged_out=True,
            )

        is_https = (
            request.url.scheme == "https"
            or request.headers.get("x-forwarded-proto", "").lower() == "https"
        )
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=token,
            max_age=SESSION_TTL_SECONDS,
            httponly=True,
            secure=is_https,
            samesite="lax",
            path="/",
        )
        hub.room._log("USER_LOGIN", username=user.username, is_admin=user.is_admin)
        return {"authenticated": True, "user": user.to_public_dict(), "token": token}

    @app.post("/api/logout")
    async def api_logout(request: Request, response: Response):
        hdr_tok = _get_session_token(request)
        cookie_tok = request.cookies.get(SESSION_COOKIE_NAME)
        tokens_to_revoke = {t for t in (hdr_tok, cookie_tok) if t}
        logged_out_users = set()
        for tok in tokens_to_revoke:
            u = hub.room.auth.get_user_for_token(tok)
            if u is not None:
                logged_out_users.add(u.username)
            hub.room.auth.revoke_session(tok)
        hub.room.save_state()
        is_https = (
            request.url.scheme == "https"
            or request.headers.get("x-forwarded-proto", "").lower() == "https"
        )
        response.delete_cookie(
            key=SESSION_COOKIE_NAME,
            path="/",
            httponly=True,
            secure=is_https,
            samesite="lax",
        )
        for uname in logged_out_users:
            hub.room._log("USER_LOGOUT", username=uname)
            await hub.disconnect_user_sockets(uname)
            await hub.room.on_user_disconnected(
                uname,
                hub.connected_usernames() - {uname},
                logged_out=True,
            )
        return {"authenticated": False}

    # --- Protected Room Endpoint ---

    @app.get("/api/room")
    async def api_room(request: Request):
        user = _require_user(request)
        return hub.build_sync_payload(viewer=user.username)

    @app.get("/api/user/settings")
    async def api_get_user_settings(request: Request):
        user = _require_user(request)
        return {"settings": hub.room.get_user_settings(user.username)}

    @app.patch("/api/user/settings")
    async def api_update_user_settings(
        body: UpdateUserSettingsBody, request: Request
    ):
        user = _require_user(request)
        try:
            updated = hub.room.update_user_settings(
                username=user.username,
                display_name=body.display_name,
                default_card_style=body.default_card_style,
                default_card_back_style=body.default_card_back_style,
                default_four_color=body.default_four_color,
                default_bg_theme=body.default_bg_theme,
                default_table_theme=body.default_table_theme,
                winner_highlight_style=body.winner_highlight_style,
                auto_focus_bet=body.auto_focus_bet,
                squared_ui=body.squared_ui,
                sound_enabled=body.sound_enabled,
                default_buyin_bb=body.default_buyin_bb,
                apply_to_all_tables=body.apply_to_all_tables,
            )
        except InvalidActionError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        await hub.broadcast_sync_all()
        return {"settings": updated}

    @app.get("/api/tables/{table_id}/history")
    async def api_live_table_history(table_id: str, request: Request):
        user = _require_user(request)
        if table_id in hub.room.tables:
            lt = hub.room.tables[table_id]
            if lt.is_simulation and not user.is_admin:
                raise HTTPException(status_code=403, detail="Admin access required")
            return lt.get_full_history_for_viewer(
                viewer=user.username, is_admin=user.is_admin
            )
        if table_id in hub.room.archived_tables:
            if not user.is_admin and not hub.room.user_participated_in_archived_table(
                table_id, user.username
            ):
                raise HTTPException(
                    status_code=403,
                    detail="You can only view history for tables you participated in",
                )
            data = hub.room.get_archived_table_history(table_id)
            data["live"] = False
            return data
        raise HTTPException(status_code=404, detail=f"Unknown table: {table_id!r}")

    @app.get("/table-history/{table_id}", response_class=HTMLResponse)
    async def live_table_history_page(table_id: str, request: Request):
        user = _require_user(request)
        if table_id in hub.room.tables:
            lt = hub.room.tables[table_id]
            if lt.is_simulation and not user.is_admin:
                raise HTTPException(status_code=403, detail="Admin access required")
            return FileResponse(STATIC_DIR / "history.html")
        if table_id in hub.room.archived_tables:
            if not user.is_admin and not hub.room.user_participated_in_archived_table(
                table_id, user.username
            ):
                raise HTTPException(
                    status_code=403,
                    detail="You can only view history for tables you participated in",
                )
            return FileResponse(STATIC_DIR / "history.html")
        raise HTTPException(status_code=404, detail=f"Unknown table: {table_id!r}")

    # --- Admin Endpoints ---

    @app.get("/api/admin/assets-status")
    async def api_admin_assets_status(request: Request):
        _require_admin(request)
        return {
            "asset_version": hub.asset_version,
            "auto_reload": hub.auto_reload_assets,
        }

    @app.post("/api/admin/reload-assets")
    async def api_admin_reload_assets(body: ReloadAssetsBody, request: Request):
        admin = _require_admin(request)
        return await hub.trigger_asset_reload(mode=body.mode, by=admin.username)

    @app.patch("/api/admin/auto-reload")
    async def api_admin_auto_reload(body: AutoReloadBody, request: Request):
        admin = _require_admin(request)
        hub.set_auto_reload(body.enabled)
        hub.room._log(
            "AUTO_RELOAD_TOGGLED", enabled=hub.auto_reload_assets, by=admin.username
        )
        await hub.broadcast_sync_all()
        return {
            "asset_version": hub.asset_version,
            "auto_reload": hub.auto_reload_assets,
        }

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

    @app.patch("/api/admin/users/{username}/display-name")
    async def api_admin_set_display_name(
        username: str, body: SetDisplayNameBody, request: Request
    ):
        _require_admin(request)
        try:
            hub.room.update_user_settings(
                username=username, display_name=body.display_name
            )
        except InvalidActionError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        await hub.broadcast_sync_all()
        return {"users": hub.room.list_users_admin()}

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

    @app.patch("/api/admin/tables/{table_id}/name")
    async def api_admin_rename_table(
        table_id: str, body: RenameTableBody, request: Request
    ):
        admin = _require_admin(request)
        try:
            result = hub.room.rename_table(
                table_id, body.name, acting_admin=admin.username
            )
        except InvalidActionError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        await hub.broadcast_sync_all()
        return {"table": result}

    @app.post("/api/admin/restart-engine")
    async def api_admin_restart_engine(request: Request):
        admin = _require_admin(request)
        hub.room._log("ENGINE_RESTART_REQUESTED", by=admin.username)
        hub.room.save_state()
        for client_ws in list(hub.connections.keys()):
            await hub._send_safe(
                client_ws,
                {"type": "ENGINE_RESTARTING", "by": admin.username},
            )

        async def _perform_restart():
            await asyncio.sleep(0.35)
            try:
                await bot_chat_llm.unload()
            except Exception:
                pass
            try:
                await hub.close()
            except Exception:
                pass
            try:
                sys.stdout.flush()
                sys.stderr.flush()
            except Exception:
                pass
            argv = list(sys.orig_argv) if getattr(sys, "orig_argv", None) else [sys.executable, "-m", "poker.web", *sys.argv[1:]]
            os.execv(sys.executable, argv)

        if auto_start:
            asyncio.create_task(_perform_restart())
        return {"ok": True, "restarting": True}

    @app.get("/api/admin/llm-chat")
    async def api_admin_get_llm_chat(request: Request):
        _require_admin(request)
        return {"llm": bot_chat_llm.get_status()}

    @app.post("/api/admin/llm-chat/load")
    async def api_admin_load_llm_chat(body: LlmChatLoadBody, request: Request):
        _require_admin(request)
        status = await bot_chat_llm.load(model_id=body.model_id, device=body.device)
        hub.room.save_state()
        await hub.broadcast_sync_all()
        return {"llm": status}

    @app.post("/api/admin/llm-chat/unload")
    async def api_admin_unload_llm_chat(request: Request):
        _require_admin(request)
        status = await bot_chat_llm.unload()
        await hub.broadcast_sync_all()
        return {"llm": status}

    @app.patch("/api/admin/llm-chat")
    async def api_admin_toggle_llm_chat(body: LlmChatToggleBody, request: Request):
        _require_admin(request)
        status = bot_chat_llm.set_enabled(body.enabled)
        await hub.broadcast_sync_all()
        return {"llm": status}

    @app.get("/api/admin/rake")
    async def api_admin_get_room_rake(request: Request):
        _require_admin(request)
        return {"rake": hub.room.get_room_rake_overview()}

    @app.get("/api/admin/tables/{table_id}/rake")
    async def api_admin_get_table_rake(table_id: str, request: Request):
        _require_admin(request)
        try:
            return {"rake": hub.room.get_table_rake_stats(table_id)}
        except InvalidActionError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.delete("/api/admin/tables")
    async def api_admin_delete_all_tables(request: Request):
        admin = _require_admin(request)
        res = await hub.room.close_all_tables(closed_by=admin.username)
        await hub.broadcast_sync_all(
            extra_message={
                "type": "ALL_TABLES_CLOSED",
                "closed_ids": res["closed_ids"],
                "pending_ids": res["pending_ids"],
                "deleted_ids": res["closed_ids"],
            }
        )
        return {
            "closed_ids": res["closed_ids"],
            "pending_ids": res["pending_ids"],
            "deleted_ids": res["closed_ids"],
            "archived_tables": hub.room.list_archived_tables(),
        }

    @app.get("/api/admin/bots")
    async def api_admin_list_bots(request: Request):
        _require_admin(request)
        return {"bots": hub.room.list_bots_admin()}

    @app.patch("/api/admin/bots/{bot_name}/bankroll")
    async def api_admin_set_bot_bankroll(
        bot_name: str, body: SetBankrollBody, request: Request
    ):
        admin = _require_admin(request)
        try:
            hub.room.admin_set_bot_bankroll(
                bot_name, body.balance, acting_admin=admin.username
            )
        except InvalidActionError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        await hub.broadcast_sync_all()
        return {"bots": hub.room.list_bots_admin()}

    @app.post("/api/admin/bots/reset-bankrolls")
    async def api_admin_reset_bot_bankrolls(request: Request):
        admin = _require_admin(request)
        count = hub.room.admin_reset_bot_bankrolls(acting_admin=admin.username)
        await hub.broadcast_sync_all()
        return {"reset_count": count, "bots": hub.room.list_bots_admin()}

    @app.post("/api/admin/simulations/{sim_id}/spawn")
    async def api_admin_spawn_simulation(sim_id: str, request: Request):
        admin = _require_admin(request)
        try:
            lt = hub.room.spawn_simulation(sim_id, acting_admin=admin.username)
        except InvalidActionError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        await hub.broadcast_sync_all()
        return {"table_id": lt.id, "name": lt.name}

    @app.get("/api/admin/table-history")
    async def api_admin_table_history(request: Request):
        _require_admin(request)
        return {"archived_tables": hub.room.list_archived_tables()}

    @app.delete("/api/admin/table-history")
    async def api_admin_purge_all_table_history(request: Request):
        admin = _require_admin(request)
        count = hub.room.purge_all_archived_tables(acting_admin=admin.username)
        await hub.broadcast_sync_all()
        return {"purged_count": count, "archived_tables": hub.room.list_archived_tables()}

    @app.get("/api/admin/table-history/{table_id}")
    async def api_admin_table_history_detail(table_id: str, request: Request):
        _require_admin(request)
        try:
            return hub.room.get_archived_table_history(table_id)
        except InvalidActionError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.get("/admin/table-history/{table_id}", response_class=HTMLResponse)
    async def admin_table_history_page(table_id: str, request: Request):
        _require_admin(request)
        try:
            data = hub.room.get_archived_table_history(table_id)
        except InvalidActionError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

        archived_str = datetime.fromtimestamp(data["archived_at"]).strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        four_color = bool(data.get("four_color", False))

        def _render_card_chip(card_str: str, variant: str = "hole", folded: bool = False) -> str:
            if not card_str:
                return ""
            suit = card_str[-1]
            raw_rank = card_str[:-1]
            rank = "10" if raw_rank == "T" else raw_rank
            suit_cls = (
                "suit-heart"
                if suit == "♥"
                else "suit-diamond"
                if suit == "♦"
                else "suit-club"
                if suit == "♣"
                else "suit-spade"
            )
            cls = " ".join(
                c
                for c in (
                    "card-chip",
                    "board-card" if variant == "board" else "hole-card",
                    suit_cls,
                    "four-color" if four_color else "",
                    "is-folded" if folded else "",
                )
                if c
            )
            return f'<span class="{cls}">{escape(rank)}{escape(suit)}</span>'

        hands_html_parts = []
        for h in reversed(data["hands"]):
            board_chips = "".join(_render_card_chip(c, "board") for c in h["board"])
            board_html = (
                f'<div class="board-row"><span class="board-label">Board</span>{board_chips}</div>'
                if board_chips
                else '<div class="board-row"><span class="board-label">Board</span><span class="muted">Pre-flop (no board)</span></div>'
            )
            status_tag = (
                '<span class="pill warn">In Progress</span>'
                if h.get("in_progress")
                else '<span class="pill">Completed</span>'
            )
            players_rows = "".join(
                f"<tr>"
                f"<td><strong>{escape(p['name'])}</strong>"
                f"{' <span class=\"tag\">BOT</span>' if p['is_bot'] else ''}"
                f"{' <span class=\"tag fold-tag\">FOLD</span>' if p.get('folded') else ''}</td>"
                f"<td>{escape(p['position'])}</td>"
                f"<td><span class=\"cards-inline\">{''.join(_render_card_chip(c, 'hole', bool(p.get('folded'))) for c in p['cards']) or '<span class=\"muted\">—</span>'}</span></td>"
                f"<td>${p['starting_stack']:,}</td>"
                f"<td>${p['ending_stack']:,}</td>"
                f"<td class=\"{'pos' if p['net'] > 0 else 'neg' if p['net'] < 0 else ''}\">{'+' if p['net'] > 0 else ''}${p['net']:,}</td>"
                f"</tr>"
                for p in h["players"]
            )
            action_lines = "".join(
                f"<div class=\"act-line{' street' if row and row[0] == 'New Street:' else ''}\">"
                f"{escape(' '.join(str(x) for x in row))}"
                f"</div>"
                for row in h["history"]
                if not (row and row[0] == "Hand Id:")
            )
            hands_html_parts.append(
                f"""
                <section class="hand-card">
                  <div class="hand-head">
                    <div>
                      <h3>Hand #{h['hand_number']} <span class="code">{escape(h['hand_id'][:12])}</span> {status_tag}</h3>
                      {board_html}
                    </div>
                    <div class="muted">Pot: <strong>${h['pot_total']:,}</strong></div>
                  </div>
                  <table class="players-tbl">
                    <thead><tr><th>Player</th><th>Pos</th><th>Hole Cards</th><th>Start</th><th>End</th><th>Net</th></tr></thead>
                    <tbody>{players_rows}</tbody>
                  </table>
                  <div class="actions-box">{action_lines or '<div class="muted">No actions recorded.</div>'}</div>
                </section>
                """
            )

        body_hands = (
            "".join(hands_html_parts)
            if hands_html_parts
            else '<div class="hand-card muted">No hands were played at this table before it was archived.</div>'
        )
        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Table History — {escape(data['name'])} ({escape(data['id'])})</title>
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      background: #0b1017; color: #eef2f7;
      font-family: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      padding: 26px 24px 60px;
    }}
    .wrap {{ max-width: 960px; margin: 0 auto; display: flex; flex-direction: column; gap: 18px; }}
    .top {{
      display: flex; align-items: flex-start; justify-content: space-between; gap: 16px;
      padding: 18px 20px; border-radius: 14px; background: #121924;
      border: 1px solid rgba(229, 193, 108, 0.35);
    }}
    h1 {{ font-size: 22px; margin-bottom: 6px; }}
    .muted {{ color: #8b98ab; font-size: 13px; }}
    .code {{
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
      font-size: 12px; padding: 2px 7px; border-radius: 5px;
      background: rgba(255,255,255,0.07); color: #e5c16c;
    }}
    .btn {{
      display: inline-block; padding: 7px 14px; border-radius: 8px; text-decoration: none;
      background: rgba(255,255,255,0.08); color: #eef2f7; font-size: 12px; font-weight: 700;
    }}
    .hand-card {{
      background: #121924; border: 1px solid rgba(255,255,255,0.09);
      border-radius: 12px; padding: 16px 18px; display: flex; flex-direction: column; gap: 12px;
    }}
    .board-row {{ display: flex; align-items: center; flex-wrap: wrap; gap: 6px; margin-top: 8px; }}
    .board-label {{ color: #8b98ab; font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.6px; margin-right: 4px; }}
    .cards-inline {{ display: inline-flex; align-items: center; gap: 5px; flex-wrap: wrap; }}
    .card-chip {{
      display: inline-flex; align-items: center; justify-content: center;
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-weight: 800; line-height: 1; border-radius: 5px;
      background: #f8fafc; border: 1.5px solid #cbd5e1;
      box-shadow: 0 2px 5px rgba(0,0,0,0.35);
    }}
    .card-chip.board-card {{ font-size: 15px; padding: 5px 8px; min-width: 38px; }}
    .card-chip.hole-card {{ font-size: 13px; padding: 3px 6px; min-width: 31px; }}
    .card-chip.suit-heart, .card-chip.suit-diamond {{ color: #dc2626; border-color: #fca5a5; }}
    .card-chip.suit-spade, .card-chip.suit-club {{ color: #0f172a; border-color: #cbd5e1; }}
    .card-chip.four-color.suit-diamond {{ color: #1d4ed8; border-color: #93c5fd; }}
    .card-chip.four-color.suit-club {{ color: #15803d; border-color: #86efac; }}
    .card-chip.is-folded {{ opacity: 0.58; filter: saturate(0.75); }}
    .tag.fold-tag {{ background: rgba(148,163,184,0.12); color: #64748b; }}
    .hand-head {{ display: flex; justify-content: space-between; align-items: center; gap: 12px; }}
    h3 {{ font-size: 15px; display: flex; align-items: center; gap: 8px; }}
    .pill {{
      font-size: 10px; text-transform: uppercase; padding: 2px 7px; border-radius: 999px;
      background: rgba(46,204,113,0.18); color: #2ecc71; font-weight: 700;
    }}
    .pill.warn {{ background: rgba(245,158,11,0.2); color: #fbbf24; }}
    .tag {{
      font-size: 9px; padding: 1px 4px; border-radius: 4px;
      background: rgba(148,163,184,0.2); color: #94a3b8; margin-left: 4px;
    }}
    .players-tbl {{ width: 100%; border-collapse: collapse; font-size: 12px; }}
    .players-tbl th, .players-tbl td {{
      text-align: left; padding: 6px 8px; border-bottom: 1px solid rgba(255,255,255,0.06);
    }}
    .players-tbl th {{ color: #8b98ab; text-transform: uppercase; font-size: 10px; letter-spacing: 0.6px; }}
    .pos {{ color: #2ecc71; font-weight: 700; }}
    .neg {{ color: #e74c3c; font-weight: 700; }}
    .actions-box {{
      background: #0b1017; border-radius: 8px; padding: 10px 12px;
      font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px;
      display: flex; flex-direction: column; gap: 4px;
    }}
    .act-line.street {{ color: #93c5fd; font-weight: 700; margin-top: 6px; }}
  </style>
</head>
<body>
  <div class="wrap">
    <header class="top">
      <div>
        <h1>♠ {escape(data['name'])} <span class="code">{escape(data['id'])}</span></h1>
        <div class="muted">
          Blinds {escape(data['blinds'])} • {data['max_seats']}-Max • Deck: {escape(data['card_style'])}{' (4-color)' if data['four_color'] else ''} • {len(data['hands'])} hand(s) recorded
        </div>
        <div class="muted" style="margin-top:4px;">
          Archived {escape(archived_str)}{f" by {escape(data['deleted_by'])}" if data.get('deleted_by') else ""}
        </div>
      </div>
      <div>
        <a class="btn" href="/api/admin/table-history/{escape(data['id'])}" target="_blank" rel="noopener">Raw JSON ↗</a>
      </div>
    </header>
    {body_hands}
  </div>
</body>
</html>"""
        return HTMLResponse(content=html)

    @app.post("/api/admin/table-history/{table_id}/resume")
    async def api_admin_resume_table(table_id: str, request: Request):
        admin = _require_admin(request)
        try:
            lt = hub.room.resume_archived_table(table_id, acting_admin=admin.username)
        except InvalidActionError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        await hub.broadcast_sync_all()
        return {
            "table_id": lt.id,
            "archived_tables": hub.room.list_archived_tables(),
        }

    @app.delete("/api/admin/table-history/{table_id}")
    async def api_admin_purge_table(table_id: str, request: Request):
        admin = _require_admin(request)
        try:
            hub.room.purge_archived_table(table_id, acting_admin=admin.username)
        except InvalidActionError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        await hub.broadcast_sync_all()
        return {"archived_tables": hub.room.list_archived_tables()}

    # --- Authenticated WebSocket ---

    @app.websocket("/ws")
    async def websocket_endpoint(ws: WebSocket):
        token = ws.query_params.get("token") or ws.cookies.get(SESSION_COOKIE_NAME)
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
                if not isinstance(msg, dict):
                    await hub._send_safe(
                        ws, {"type": "ERROR", "message": "Invalid message payload"}
                    )
                    continue
                mtype = msg.get("type")
                table_id = msg.get("table_id")
                try:
                    if mtype == "SIT_IN":
                        lt = hub.room.get_table(table_id)
                        buy_in = msg.get("buy_in")
                        if isinstance(buy_in, bool):
                            raise InvalidActionError("Buy-in must be an integer")
                        if buy_in is not None:
                            try:
                                buy_in = int(buy_in)
                            except (TypeError, ValueError):
                                raise InvalidActionError("Buy-in must be an integer")
                        await lt.sit_in(username, buy_in=buy_in)
                    elif mtype == "LEAVE_TABLE":
                        lt = hub.room.get_table(table_id)
                        await lt.leave(username)
                    elif mtype == "SIT_OUT":
                        lt = hub.room.get_table(table_id)
                        await lt.sit_out(username)
                        hub.room.save_state()
                    elif mtype == "SIT_BACK_IN":
                        lt = hub.room.get_table(table_id)
                        await lt.sit_back_in(username)
                        hub.room.save_state()
                    elif mtype == "SET_ABSENT":
                        lt = hub.room.get_table(table_id)
                        await lt.set_absent(username, bool(msg.get("absent", True)))
                        hub.room.save_state()
                    elif mtype == "REPLAY_SIMULATION":
                        if not user.is_admin:
                            raise InvalidActionError("Only admins can control simulations")
                        lt = hub.room.get_table(table_id)
                        await lt.replay_simulation()
                    elif mtype == "CLOSE_SIMULATION":
                        if not user.is_admin:
                            raise InvalidActionError("Only admins can control simulations")
                        await hub.room.delete_table(table_id, deleted_by=username)
                        await hub.broadcast_sync_all(
                            extra_message={
                                "type": "TABLE_DELETED",
                                "table_id": table_id,
                            }
                        )
                    elif mtype == "SET_SHOW_CARDS":
                        lt = hub.room.get_table(table_id)
                        await lt.set_show_cards(username, bool(msg.get("show")))
                    elif mtype == "ADD_CHIPS":
                        lt = hub.room.get_table(table_id)
                        amount = msg.get("amount")
                        if amount is None or isinstance(amount, bool):
                            raise InvalidActionError("Top-up amount must be an integer")
                        try:
                            amount = int(amount)
                        except (TypeError, ValueError):
                            raise InvalidActionError("Top-up amount must be an integer")
                        await lt.add_chips(username, amount=amount)
                    elif mtype == "ACTION":
                        lt = hub.room.get_table(table_id)
                        action = msg.get("action")
                        amount = msg.get("amount")
                        if isinstance(amount, bool):
                            raise InvalidActionError("Bet amount must be an integer")
                        if amount is not None:
                            try:
                                amount = int(amount)
                            except (TypeError, ValueError):
                                raise InvalidActionError("Bet amount must be an integer")
                        await lt.submit_action(username, action, amount=amount)
                    elif mtype == "CREATE_TABLE":
                        name = msg.get("name", "")
                        game_type = str(msg.get("game_type", "cash") or "cash")
                        sb = msg.get("small_blind", 25 if game_type == "tournament" else 10)
                        max_seats = msg.get("max_seats", 6)
                        default_buy_in = msg.get("default_buy_in")
                        max_buy_in = msg.get("max_buy_in")
                        starting_chips = msg.get("starting_chips")
                        blind_level_minutes = msg.get("blind_level_minutes")
                        late_reg_levels = msg.get("late_reg_levels", 2)
                        payout_structure = str(msg.get("payout_structure", "standard") or "standard")
                        allow_rebuy = bool(msg.get("allow_rebuy", False))
                        bot_count = msg.get("bot_count")
                        rake_pct = msg.get("rake_pct")
                        rake_cap = msg.get("rake_cap")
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
                            if max_buy_in is not None:
                                if isinstance(max_buy_in, bool):
                                    raise ValueError
                                max_buy_in = int(max_buy_in)
                            if starting_chips is not None:
                                if isinstance(starting_chips, bool):
                                    raise ValueError
                                starting_chips = int(starting_chips)
                            if blind_level_minutes is not None:
                                if isinstance(blind_level_minutes, bool):
                                    raise ValueError
                                blind_level_minutes = int(blind_level_minutes)
                            if isinstance(late_reg_levels, bool):
                                raise ValueError
                            late_reg_levels = int(late_reg_levels)
                            if bot_count is not None:
                                if isinstance(bot_count, bool):
                                    raise ValueError
                                bot_count = int(bot_count)
                            if rake_pct is not None:
                                if isinstance(rake_pct, bool):
                                    raise ValueError
                                rake_pct = float(rake_pct)
                            if rake_cap is not None:
                                if isinstance(rake_cap, bool):
                                    raise ValueError
                                rake_cap = int(rake_cap)
                        except (TypeError, ValueError):
                            raise InvalidActionError("Invalid table numeric parameters")

                        raw_selected_bots = msg.get("selected_bots")
                        selected_bots = (
                            [str(b) for b in raw_selected_bots if isinstance(b, str)]
                            if isinstance(raw_selected_bots, list)
                            else None
                        )
                        lt = hub.room.create_table(
                            name=name,
                            small_blind=sb,
                            max_seats=max_seats,
                            default_buy_in=default_buy_in,
                            max_buy_in=max_buy_in,
                            human_only=bool(msg.get("human_only", False)),
                            game_type=game_type,
                            starting_chips=starting_chips,
                            blind_level_minutes=blind_level_minutes,
                            payout_structure=payout_structure,
                            allow_rebuy=allow_rebuy,
                            late_reg_levels=late_reg_levels,
                            bot_count=bot_count,
                            selected_bots=selected_bots,
                            full_gpu=bool(msg.get("full_gpu", False)),
                            rake_pct=rake_pct,
                            rake_cap=rake_cap,
                            created_by=username,
                        )
                        await hub.broadcast_sync_all()
                        await hub._send_safe(
                            ws, {"type": "TABLE_CREATED", "table_id": lt.id}
                        )
                    elif mtype == "UPDATE_TABLE_STYLE":
                        lt_style = hub.room.get_table(table_id)
                        if lt_style.is_simulation and not user.is_admin:
                            raise InvalidActionError("Admin access required")
                        reveal_changed = "reveal_cards" in msg and msg.get("reveal_cards") is not None
                        pref = hub.room.set_user_table_pref(
                            username=username,
                            table_id=table_id,
                            card_style=msg.get("card_style"),
                            card_back_style=msg.get("card_back_style"),
                            four_color=msg.get("four_color"),
                            bg_theme=msg.get("bg_theme"),
                            table_theme=msg.get("table_theme"),
                            winner_highlight_style=msg.get("winner_highlight_style"),
                            reveal_cards=msg.get("reveal_cards"),
                        )
                        # Notify all sockets when admin reveal_cards changes (for player warning);
                        # otherwise push personal style preference only to THIS user's sockets.
                        for uws, uname in list(hub.connections.items()):
                            if reveal_changed or uname == username:
                                await hub._send_safe(
                                    uws,
                                    {
                                        "type": "ROOM_EVENT",
                                        "table_id": table_id,
                                        "event": {
                                            "type": "TABLE_STYLE_UPDATED",
                                            "table_id": table_id,
                                            **pref,
                                        },
                                        "state": hub.room.get_table_state_for_user(
                                            table_id, viewer=uname
                                        ),
                                        "room": hub.room.get_room_summary(
                                            viewer=uname
                                        ),
                                    },
                                )
                    elif mtype == "FREEZE_TABLE":
                        await hub.room.set_table_frozen(
                            table_id=table_id,
                            frozen=bool(msg.get("frozen", True)),
                            acting_user=username,
                            connected_users=hub.connected_usernames(),
                        )
                    elif mtype == "KICK_BOTS":
                        if not user.is_admin:
                            raise InvalidActionError("Only admins can kick bots")
                        result = await hub.room.kick_table_bots(
                            table_id, acting_admin=username
                        )
                        await hub.broadcast_sync_all()
                        await hub._send_safe(
                            ws,
                            {
                                "type": "BOTS_KICKED",
                                "table_id": table_id,
                                **result,
                            },
                        )
                    elif mtype == "TOGGLE_BOT_GPU":
                        if not user.is_admin:
                            raise InvalidActionError("Only admins can toggle bot GPU acceleration")
                        bot_name = str(msg.get("bot_name", "")).strip()
                        enabled = bool(msg.get("enabled", False))
                        result = await hub.room.set_bot_gpu(
                            table_id=table_id,
                            bot_name=bot_name,
                            enabled=enabled,
                            acting_admin=username,
                        )
                        await hub.broadcast_sync_all()
                        await hub._send_safe(
                            ws,
                            {
                                "type": "BOT_GPU_UPDATED",
                                "table_id": table_id,
                                **result,
                            },
                        )
                    elif mtype == "REPLACE_BOT":
                        if not user.is_admin:
                            raise InvalidActionError("Only admins can replace bots")
                        bot_name = str(msg.get("bot_name", "")).strip()
                        raw_new = msg.get("new_bot_name")
                        new_bot_name = str(raw_new).strip() if isinstance(raw_new, str) and raw_new.strip() else None
                        result = await hub.room.replace_table_bot(
                            table_id=table_id,
                            old_bot_name=bot_name,
                            new_bot_name=new_bot_name,
                            acting_admin=username,
                        )
                        await hub.broadcast_sync_all()
                        await hub._send_safe(
                            ws,
                            {
                                "type": "BOT_REPLACE_UPDATED",
                                "table_id": table_id,
                                **result,
                            },
                        )
                    elif mtype == "TOGGLE_TABLE_GPU":
                        if not user.is_admin:
                            raise InvalidActionError("Only admins can toggle full-GPU table mode")
                        enabled = bool(msg.get("enabled", False))
                        result = await hub.room.set_table_full_gpu(
                            table_id=table_id,
                            enabled=enabled,
                            acting_admin=username,
                        )
                        await hub.broadcast_sync_all()
                        await hub._send_safe(
                            ws,
                            {
                                "type": "TABLE_GPU_UPDATED",
                                "table_id": table_id,
                                **result,
                            },
                        )
                    elif mtype == "USE_TIME_BANK":
                        lt = hub.room.get_table(table_id)
                        await lt.use_time_bank(username)
                    elif mtype == "SET_RUN_IT_TWICE":
                        lt = hub.room.get_table(table_id)
                        await lt.set_run_it_twice(username, bool(msg.get("enabled", False)))
                        hub.room.save_state()
                    elif mtype == "TABLE_CHAT":
                        lt = hub.room.get_table(table_id)
                        settings = hub.room.get_user_settings(username)
                        dname = settings.get("display_name") or username
                        chat_msg = lt.add_chat_message(
                            username=username,
                            text=msg.get("text", ""),
                            display_name=dname,
                            is_admin=bool(user.is_admin),
                        )
                        hub.room.save_state()
                        for client_ws in list(hub.connections.keys()):
                            await hub._send_safe(
                                client_ws,
                                {
                                    "type": "TABLE_CHAT",
                                    "table_id": table_id,
                                    "message": chat_msg,
                                },
                            )
                        lt.maybe_schedule_bot_reply_to_chat(dname, chat_msg["text"])
                    elif mtype == "CLEAR_TABLE_CHAT":
                        if not user.is_admin:
                            raise InvalidActionError("Only admins can clear table chat")
                        lt = hub.room.get_table(table_id)
                        lt.clear_chat()
                        hub.room.save_state()
                        for client_ws in list(hub.connections.keys()):
                            await hub._send_safe(
                                client_ws,
                                {
                                    "type": "TABLE_CHAT_CLEARED",
                                    "table_id": table_id,
                                },
                            )
                    elif mtype == "SET_TABLE_RAKE":
                        if not user.is_admin:
                            raise InvalidActionError("Only admins can change table rake")
                        raw_pct = msg.get("rake_pct", 0)
                        raw_cap = msg.get("rake_cap", 0)
                        try:
                            if isinstance(raw_pct, bool) or isinstance(raw_cap, bool):
                                raise ValueError
                            pct_val = float(raw_pct)
                            cap_val = int(raw_cap)
                        except (TypeError, ValueError):
                            raise InvalidActionError("Invalid rake values")
                        result = await hub.room.set_table_rake(
                            table_id=table_id,
                            rake_pct=pct_val,
                            rake_cap=cap_val,
                            acting_admin=username,
                        )
                        await hub.broadcast_sync_all()
                        await hub._send_safe(
                            ws,
                            {
                                "type": "TABLE_RAKE_UPDATED",
                                "table_id": table_id,
                                **result,
                            },
                        )
                    elif mtype in ("CLOSE_TABLE", "DELETE_TABLE"):
                        if not user.is_admin:
                            raise InvalidActionError("Only admins can close tables")
                        res = await hub.room.close_table(table_id, closed_by=username)
                        if res["status"] == "pending_close":
                            await hub.broadcast_sync_all(
                                extra_message={
                                    "type": "TABLE_CLOSING",
                                    "table_id": table_id,
                                    "table_name": res["table_name"],
                                    "by": username,
                                }
                            )
                        else:
                            await hub.broadcast_sync_all(
                                extra_message={
                                    "type": "TABLE_CLOSED",
                                    "table_id": table_id,
                                    "table_name": res["table_name"],
                                    "by": username,
                                }
                            )
                    elif mtype in ("CLOSE_ALL_TABLES", "DELETE_ALL_TABLES"):
                        if not user.is_admin:
                            raise InvalidActionError("Only admins can close all tables")
                        res = await hub.room.close_all_tables(closed_by=username)
                        await hub.broadcast_sync_all(
                            extra_message={
                                "type": "ALL_TABLES_CLOSED",
                                "closed_ids": res["closed_ids"],
                                "pending_ids": res["pending_ids"],
                                "deleted_ids": res["closed_ids"],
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

    # Catch-all top-level table route (`/<table_id>`) so each table can be opened
    # directly in its own browser tab (placed last so /api, /admin, /static, /ws win)
    @app.get("/{table_id}")
    async def table_direct_page(table_id: str):
        return _render_index_html()

    return app


app = create_app()
