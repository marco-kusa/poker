import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from poker.core.engine import InvalidActionError
from poker.web.auth import DEFAULT_ADMIN_PASSWORD, DEFAULT_ADMIN_USERNAME
from poker.web.persistence import StateStore
from poker.web.room import PokerRoom
from poker.web.server import create_app


def _login(client: TestClient, username: str, password: str):
    res = client.post(
        "/api/login", json={"username": username, "password": password}
    )
    return res


class TestMultiUserWebRoom(unittest.TestCase):
    def test_auth_gate_blocks_unauthenticated_api_and_ws(self):
        app = create_app(
            bot_delay=None,
            between_hand_delay=0.05,
            auto_start=False,
            data_dir=None,
        )
        with TestClient(app) as client:
            # Index HTML and direct /<table_id> routes load (shows login gate)
            r = client.get("/")
            self.assertEqual(r.status_code, 200)
            self.assertIn("login-form", r.text)

            r_direct = client.get("/main")
            self.assertEqual(r_direct.status_code, 200)
            self.assertIn("login-form", r_direct.text)

            # Unauthenticated /api/me -> authenticated: False
            me = client.get("/api/me").json()
            self.assertFalse(me["authenticated"])

            # Protected endpoints reject unauthenticated requests
            self.assertEqual(client.get("/api/room").status_code, 401)
            self.assertEqual(client.get("/api/admin/users").status_code, 401)

            # Unauthenticated WebSocket is rejected with 4401
            with self.assertRaises(WebSocketDisconnect) as ctx:
                with client.websocket_connect("/ws"):
                    pass
            self.assertEqual(ctx.exception.code, 4401)

            # Bad password returns 401
            bad = _login(client, DEFAULT_ADMIN_USERNAME, "wrongpass")
            self.assertEqual(bad.status_code, 401)

            # Admin login succeeds
            ok = _login(client, DEFAULT_ADMIN_USERNAME, DEFAULT_ADMIN_PASSWORD)
            self.assertEqual(ok.status_code, 200)
            self.assertTrue(ok.json()["user"]["is_admin"])

            # Now /api/room works
            room_res = client.get("/api/room")
            self.assertEqual(room_res.status_code, 200)
            self.assertEqual(room_res.json()["room"]["viewer"], DEFAULT_ADMIN_USERNAME)

    def test_admin_user_crud_bankroll_edit_and_non_admin_restriction(self):
        app = create_app(
            bot_delay=None,
            between_hand_delay=0.05,
            auto_start=False,
            data_dir=None,
        )
        with TestClient(app) as admin_client, TestClient(app) as user_client:
            self.assertEqual(
                _login(
                    admin_client, DEFAULT_ADMIN_USERNAME, DEFAULT_ADMIN_PASSWORD
                ).status_code,
                200,
            )

            # Admin creates a regular human user "alice" with $5000 bankroll
            cr = admin_client.post(
                "/api/admin/users",
                json={
                    "username": "alice",
                    "password": "secret",
                    "balance": 5000,
                    "is_admin": False,
                },
            )
            self.assertEqual(cr.status_code, 201)

            # Alice logs in
            self.assertEqual(_login(user_client, "alice", "secret").status_code, 200)
            alice_room = user_client.get("/api/room").json()
            self.assertEqual(alice_room["room"]["viewer"], "alice")
            self.assertFalse(alice_room["room"]["is_admin"])
            self.assertEqual(alice_room["room"]["bankroll"]["balance"], 5000)

            # Alice cannot access admin endpoints (403)
            self.assertEqual(user_client.get("/api/admin/users").status_code, 403)
            self.assertEqual(
                user_client.patch(
                    "/api/admin/users/alice/bankroll", json={"balance": 999999}
                ).status_code,
                403,
            )

            # Admin edits Alice's bankroll to $12,500
            upd = admin_client.patch(
                "/api/admin/users/alice/bankroll", json={"balance": 12500}
            )
            self.assertEqual(upd.status_code, 200)
            alice_room2 = user_client.get("/api/room").json()
            self.assertEqual(alice_room2["room"]["bankroll"]["balance"], 12500)

            # Admin changes Alice's password
            pw_res = admin_client.patch(
                "/api/admin/users/alice/password", json={"password": "newpass"}
            )
            self.assertEqual(pw_res.status_code, 200)
            self.assertEqual(_login(user_client, "alice", "secret").status_code, 401)
            self.assertEqual(_login(user_client, "alice", "newpass").status_code, 200)

            # Admin cannot delete self
            self.assertEqual(
                admin_client.delete(
                    f"/api/admin/users/{DEFAULT_ADMIN_USERNAME}"
                ).status_code,
                400,
            )

            # Admin deletes Alice
            self.assertEqual(
                admin_client.delete("/api/admin/users/alice").status_code, 200
            )
            self.assertEqual(_login(user_client, "alice", "newpass").status_code, 401)

    def test_autonomous_tables_and_multi_user_sit_leave_bankroll(self):
        async def run():
            room = PokerRoom(
                bot_delay=None,
                turn_timeout=60.0,
                between_hand_delay=0.02,
                starting_balance=10000,
            )
            room.create_user("alice", "pw123", balance=8000, is_admin=False)
            room.start()
            await asyncio.sleep(0.25)

            for tid, lt in room.tables.items():
                self.assertGreaterEqual(
                    lt.table.hand_number, 1, f"Table {tid} did not run autonomously"
                )

            # Admin and Alice sit at the same table + Admin also sits at Micro Stakes
            await room.get_table("main").sit_in(DEFAULT_ADMIN_USERNAME, buy_in=2000)
            await room.get_table("main").sit_in("alice", buy_in=1500)
            await room.get_table("turbo").sit_in(DEFAULT_ADMIN_USERNAME, buy_in=1000)

            self.assertEqual(room.get_bankroll(DEFAULT_ADMIN_USERNAME).balance, 7000)
            self.assertEqual(room.get_bankroll("alice").balance, 6500)

            # Leave all tables
            await room.get_table("main").leave(DEFAULT_ADMIN_USERNAME)
            await room.get_table("main").leave("alice")
            await room.get_table("turbo").leave(DEFAULT_ADMIN_USERNAME)

            for _ in range(40):
                for lt in room.tables.values():
                    for u in (DEFAULT_ADMIN_USERNAME, "alice"):
                        if lt.is_user_turn(u):
                            await lt.submit_action(u, "Fold")
                if not room.user_active_seats_info(
                    DEFAULT_ADMIN_USERNAME
                ) and not room.user_active_seats_info("alice"):
                    break
                await asyncio.sleep(0.05)

            admin_br = room.get_bankroll(DEFAULT_ADMIN_USERNAME)
            alice_br = room.get_bankroll("alice")
            self.assertEqual(
                admin_br.balance, admin_br.starting_balance + admin_br.total_net
            )
            self.assertEqual(
                alice_br.balance, alice_br.starting_balance + alice_br.total_net
            )
            await room.close()

        asyncio.run(run())

    def test_websocket_admin_plays_creates_and_deletes_table(self):
        app = create_app(
            bot_delay=(0.03, 0.06),
            turn_timeout=60.0,
            between_hand_delay=0.05,
            starting_balance=20000,
            auto_start=True,
            data_dir=None,
        )
        with TestClient(app) as client:
            self.assertEqual(
                _login(client, DEFAULT_ADMIN_USERNAME, DEFAULT_ADMIN_PASSWORD).status_code,
                200,
            )
            with client.websocket_connect("/ws") as ws:
                sync = ws.receive_json()
                self.assertEqual(sync["type"], "ROOM_SYNC")
                self.assertEqual(sync["room"]["viewer"], DEFAULT_ADMIN_USERNAME)
                self.assertTrue(sync["room"]["is_admin"])
                self.assertEqual(len(sync["room"]["tables"]), 3)

                # Create a custom 8-max $50/$100 table with custom max_buy_in
                ws.send_json(
                    {
                        "type": "CREATE_TABLE",
                        "name": "VIP Lounge",
                        "small_blind": 50,
                        "max_seats": 8,
                        "default_buy_in": 10000,
                        "max_buy_in": 25000,
                    }
                )
                created_id = None
                vip_summary = None
                for _ in range(100):
                    msg = ws.receive_json()
                    if msg["type"] == "ROOM_SYNC":
                        vip_summary = next(
                            (t for t in msg["room"]["tables"] if t["name"] == "VIP Lounge"),
                            vip_summary,
                        )
                    elif msg["type"] == "TABLE_CREATED":
                        created_id = msg["table_id"]
                        break
                self.assertIsNotNone(created_id)
                self.assertIsNotNone(vip_summary)
                self.assertEqual(vip_summary["max_buy_in"], 25000)

                # Admin sits in at VIP Lounge, then deletes it and gets full refund
                ws.send_json(
                    {"type": "SIT_IN", "table_id": created_id, "buy_in": 5000}
                )
                ws.send_json({"type": "DELETE_TABLE", "table_id": created_id})

                deleted_ok = False
                final_sync = None
                for _ in range(150):
                    msg = ws.receive_json()
                    if msg["type"] == "ROOM_SYNC":
                        final_sync = msg
                    elif (
                        msg["type"] == "TABLE_DELETED"
                        and msg["table_id"] == created_id
                    ):
                        deleted_ok = True
                        break

                self.assertTrue(deleted_ok)
                self.assertIsNotNone(final_sync)
                self.assertEqual(len(final_sync["room"]["tables"]), 3)
                self.assertEqual(final_sync["room"]["bankroll"]["balance"], 20000)

    def test_atomic_persistence_restart_restores_users_bankrolls_and_pauses(self):
        async def run():
            with tempfile.TemporaryDirectory() as tmp:
                tmp_path = Path(tmp)
                store1 = StateStore(tmp_path)
                room1 = PokerRoom(
                    bot_delay=None,
                    turn_timeout=60.0,
                    between_hand_delay=0.03,
                    starting_balance=15000,
                    state_store=store1,
                )
                room1.start()
                room1.create_user("bob", "bobpw", balance=9000, is_admin=False)
                room1.set_user_bankroll("bob", 11000, acting_admin=DEFAULT_ADMIN_USERNAME)
                custom = room1.create_table(
                    name="Saved VIP", small_blind=25, max_seats=4
                )
                await room1.get_table("main").sit_in("bob", buy_in=2000)

                for _ in range(60):
                    main_lt = room1.get_table("main")
                    if "bob" in main_lt.human_seats and main_lt.table.current_hand is not None:
                        break
                    await asyncio.sleep(0.05)

                saved_hand_id = room1.get_table("main").table.current_hand.id
                saved_bob_wallet = room1.get_bankroll("bob").balance
                await room1.close()

                # Restart into fresh PokerRoom with same StateStore
                store2 = StateStore(tmp_path)
                room2 = PokerRoom(
                    bot_delay=None,
                    turn_timeout=60.0,
                    between_hand_delay=0.03,
                    starting_balance=15000,
                    state_store=store2,
                )
                room2.start()

                # Bob's account, password, and bankroll survived restart
                self.assertIsNotNone(room2.auth.authenticate("bob", "bobpw"))
                self.assertEqual(room2.get_bankroll("bob").balance, saved_bob_wallet)
                self.assertIn(custom.id, room2.tables)

                # Main table (has bob seated) is paused until bob returns
                main2 = room2.get_table("main")
                self.assertTrue(main2.paused)
                self.assertEqual(main2.table.current_hand.id, saved_hand_id)

                # Bot-only turbo table is NOT paused
                self.assertFalse(room2.get_table("turbo").paused)

                # Bob reconnects -> main table unpauses
                await room2.on_user_connected("bob", {"bob"})
                self.assertFalse(main2.paused)

                await room2.close()

        asyncio.run(run())

    def test_zero_tables_archive_history_resume_and_per_table_card_styles(self):
        app = create_app(
            bot_delay=(0.05, 0.1),
            turn_timeout=60.0,
            between_hand_delay=0.05,
            starting_balance=15000,
            auto_start=True,
            data_dir=None,
        )
        with TestClient(app) as admin_client:
            self.assertEqual(
                _login(
                    admin_client, DEFAULT_ADMIN_USERNAME, DEFAULT_ADMIN_PASSWORD
                ).status_code,
                200,
            )
            admin_client.post(
                "/api/admin/users",
                json={"username": "player1", "password": "pw1", "balance": 5000},
            )

            # Verify non-admin cannot access admin archived table history,
            # but CAN access live table history for active tables, and that
            # two simultaneous per-tab Bearer tokens work independently
            admin_login = _login(
                admin_client, DEFAULT_ADMIN_USERNAME, DEFAULT_ADMIN_PASSWORD
            ).json()
            admin_token = admin_login["token"]
            p1_login = _login(admin_client, "player1", "pw1").json()
            p1_token = p1_login["token"]

            # Even though cookie is now player1, Bearer admin_token still authenticates as admin!
            self.assertEqual(
                admin_client.get(
                    "/api/me", headers={"Authorization": f"Bearer {admin_token}"}
                ).json()["user"]["username"],
                DEFAULT_ADMIN_USERNAME,
            )
            self.assertEqual(
                admin_client.get(
                    "/api/me", headers={"Authorization": f"Bearer {p1_token}"}
                ).json()["user"]["username"],
                "player1",
            )
            self.assertEqual(
                admin_client.get(
                    "/api/admin/table-history",
                    headers={"Authorization": f"Bearer {p1_token}"},
                ).status_code,
                403,
            )
            live_hist_page = admin_client.get(f"/table-history/main?token={p1_token}")
            self.assertEqual(live_hist_page.status_code, 200)
            self.assertIn("Live Table History", live_hist_page.text)
            live_hist_api = admin_client.get(
                "/api/tables/main/history",
                headers={"Authorization": f"Bearer {p1_token}"},
            )
            self.assertEqual(live_hist_api.status_code, 200)
            self.assertTrue(live_hist_api.json()["live"])
            # Verify user options: decoupled table display_name + default preferences
            opt_res = admin_client.patch(
                "/api/user/settings",
                headers={"Authorization": f"Bearer {p1_token}"},
                json={
                    "display_name": "SharkOne",
                    "default_card_style": "noir",
                    "default_card_back_style": "vintage",
                    "default_four_color": True,
                    "default_table_theme": "crimson",
                    "default_bg_theme": "obsidian",
                    "default_buyin_bb": 150,
                    "auto_focus_bet": False,
                    "squared_ui": False,
                },
            )
            self.assertEqual(opt_res.status_code, 200)
            self.assertEqual(opt_res.json()["settings"]["display_name"], "SharkOne")
            # Duplicate display_name for another user is rejected
            dup_res = admin_client.patch(
                "/api/user/settings",
                headers={"Authorization": f"Bearer {admin_token}"},
                json={"display_name": "sharkone"},
            )
            self.assertEqual(dup_res.status_code, 400)
            # Room sync reflects decoupled display_name and inherited table defaults
            p1_sync = admin_client.get(
                "/api/room", headers={"Authorization": f"Bearer {p1_token}"}
            ).json()
            self.assertEqual(p1_sync["room"]["viewer"], "player1")
            self.assertEqual(p1_sync["room"]["display_name"], "SharkOne")
            self.assertEqual(p1_sync["room"]["display_names"]["player1"], "SharkOne")
            self.assertFalse(p1_sync["room"]["settings"]["squared_ui"])
            # Admin still has the default squared_ui=True
            admin_sync = admin_client.get(
                "/api/room", headers={"Authorization": f"Bearer {admin_token}"}
            ).json()
            self.assertTrue(admin_sync["room"]["settings"]["squared_ui"])
            self.assertEqual(p1_sync["table_states"]["main"]["card_style"], "noir")
            self.assertEqual(p1_sync["table_states"]["main"]["card_back_style"], "vintage")
            self.assertEqual(p1_sync["table_states"]["main"]["table_theme"], "crimson")
            self.assertEqual(p1_sync["table_states"]["main"]["bg_theme"], "obsidian")
            self.assertTrue(p1_sync["table_states"]["main"]["four_color"])

            # Admin can rename a table; non-admin is forbidden
            forbid_rename = admin_client.patch(
                "/api/admin/tables/main/name",
                headers={"Authorization": f"Bearer {p1_token}"},
                json={"name": "Hacked Table"},
            )
            self.assertEqual(forbid_rename.status_code, 403)
            ok_rename = admin_client.patch(
                "/api/admin/tables/main/name",
                headers={"Authorization": f"Bearer {admin_token}"},
                json={"name": "VIP Main"},
            )
            self.assertEqual(ok_rename.status_code, 200)
            self.assertEqual(ok_rename.json()["table"]["name"], "VIP Main")

            # Non-admin cannot delete all tables or delete a table, and can create at most 2 tables
            forbid_del_all = admin_client.delete(
                "/api/admin/tables",
                headers={"Authorization": f"Bearer {p1_token}"},
            )
            self.assertEqual(forbid_del_all.status_code, 403)
            with admin_client.websocket_connect(f"/ws?token={p1_token}") as p1_ws:
                p1_ws.receive_json()  # ROOM_SYNC
                created_p1 = []
                for idx in range(2):
                    p1_ws.send_json({"type": "CREATE_TABLE", "name": f"P1 T{idx+1}", "small_blind": 10})
                    for _ in range(40):
                        m = p1_ws.receive_json()
                        if m["type"] == "TABLE_CREATED":
                            created_p1.append(m["table_id"])
                            break
                self.assertEqual(len(created_p1), 2)
                # 3rd table by standard user must be rejected
                p1_ws.send_json({"type": "CREATE_TABLE", "name": "Rogue 3", "small_blind": 10})
                got_create_err = False
                for _ in range(40):
                    m = p1_ws.receive_json()
                    if m["type"] == "ERROR" and "at most 2" in m["message"].lower():
                        got_create_err = True
                        break
                self.assertTrue(got_create_err)
                p1_ws.send_json({"type": "DELETE_TABLE", "table_id": "main"})
                got_del_err = False
                for _ in range(40):
                    m = p1_ws.receive_json()
                    if m["type"] == "ERROR" and "admin" in m["message"].lower():
                        got_del_err = True
                        break
                self.assertTrue(got_del_err)
            # Clean up the 2 tables created by player1 so initial count stays 3
            with admin_client.websocket_connect(f"/ws?token={admin_token}") as a_ws:
                a_ws.receive_json()
                for tid in created_p1:
                    a_ws.send_json({"type": "DELETE_TABLE", "table_id": tid})
                    for _ in range(40):
                        if a_ws.receive_json()["type"] == "TABLE_DELETED":
                            break
                for tid in created_p1:
                    admin_client.delete(
                        f"/api/admin/table-history/{tid}",
                        headers={"Authorization": f"Bearer {admin_token}"},
                    )

            # Admin can edit a player's table display name; non-admin is forbidden
            forbid_dname = admin_client.patch(
                "/api/admin/users/player1/display-name",
                headers={"Authorization": f"Bearer {p1_token}"},
                json={"display_name": "Nope"},
            )
            self.assertEqual(forbid_dname.status_code, 403)
            ok_dname = admin_client.patch(
                "/api/admin/users/player1/display-name",
                headers={"Authorization": f"Bearer {admin_token}"},
                json={"display_name": "ProPlayer"},
            )
            self.assertEqual(ok_dname.status_code, 200)
            p1_sync2 = admin_client.get(
                "/api/room", headers={"Authorization": f"Bearer {p1_token}"}
            ).json()
            self.assertEqual(p1_sync2["room"]["display_names"]["player1"], "ProPlayer")
            # Restore original name so later assertions on "Main Table" remain valid
            self.assertEqual(
                admin_client.patch(
                    "/api/admin/tables/main/name",
                    headers={"Authorization": f"Bearer {admin_token}"},
                    json={"name": "Main Table"},
                ).status_code,
                200,
            )

            # Restore admin cookie for the rest of the test
            self.assertEqual(
                _login(
                    admin_client, DEFAULT_ADMIN_USERNAME, DEFAULT_ADMIN_PASSWORD
                ).status_code,
                200,
            )

            with admin_client.websocket_connect("/ws") as ws:
                sync = ws.receive_json()
                initial_ids = [t["id"] for t in sync["room"]["tables"]]
                self.assertEqual(len(initial_ids), 3)

                # Update card front/back styles, table & background themes, and admin reveal_cards on "main"
                ws.send_json(
                    {
                        "type": "UPDATE_TABLE_STYLE",
                        "table_id": "main",
                        "card_style": "vintage",
                        "card_back_style": "noir",
                        "bg_theme": "burgundy",
                        "table_theme": "royal_blue",
                        "four_color": True,
                        "reveal_cards": True,
                    }
                )
                for _ in range(80):
                    msg = ws.receive_json()
                    if (
                        msg["type"] == "ROOM_EVENT"
                        and msg["table_id"] == "main"
                        and msg["event"].get("type") == "TABLE_STYLE_UPDATED"
                    ):
                        self.assertEqual(msg["state"]["card_style"], "vintage")
                        self.assertEqual(msg["state"]["card_back_style"], "noir")
                        self.assertEqual(msg["state"]["bg_theme"], "burgundy")
                        self.assertEqual(msg["state"]["table_theme"], "royal_blue")
                        self.assertTrue(msg["state"]["four_color"])
                        self.assertTrue(msg["state"]["reveal_cards"])
                        self.assertEqual(msg["state"]["admin_revealing"], [DEFAULT_ADMIN_USERNAME])
                        if msg["state"]["hand"]:
                            for p in msg["state"]["hand"]["players"]:
                                self.assertEqual(len(p["cards"]), 2)
                        break

                # Verify non-admin player is warned that admin can see cards
                saved_admin_cookies = dict(admin_client.cookies)
                admin_client.cookies.clear()
                self.assertEqual(_login(admin_client, "player1", "pw1").status_code, 200)
                p1_room = admin_client.get("/api/room").json()
                self.assertEqual(
                    p1_room["table_states"]["main"]["admin_revealing"],
                    [DEFAULT_ADMIN_USERNAME],
                )
                admin_client.cookies.clear()
                admin_client.cookies.update(saved_admin_cookies)

                # Admin freezes and unfreezes "main"
                ws.send_json({"type": "FREEZE_TABLE", "table_id": "main", "frozen": True})
                for _ in range(80):
                    msg = ws.receive_json()
                    if (
                        msg["type"] == "ROOM_EVENT"
                        and msg["table_id"] == "main"
                        and msg["event"].get("type") == "TABLE_PAUSED"
                    ):
                        self.assertTrue(msg["state"]["paused"])
                        self.assertTrue(msg["state"]["admin_frozen"])
                        break
                ws.send_json({"type": "FREEZE_TABLE", "table_id": "main", "frozen": False})
                for _ in range(80):
                    msg = ws.receive_json()
                    if (
                        msg["type"] == "ROOM_EVENT"
                        and msg["table_id"] == "main"
                        and msg["event"].get("type") == "TABLE_RESUMED"
                    ):
                        self.assertFalse(msg["state"]["paused"])
                        self.assertFalse(msg["state"]["admin_frozen"])
                        break

                # Delete ALL 3 tables down to 0 active tables
                for tid in initial_ids:
                    ws.send_json({"type": "DELETE_TABLE", "table_id": tid})
                    for _ in range(120):
                        msg = ws.receive_json()
                        if msg["type"] == "TABLE_DELETED" and msg["table_id"] == tid:
                            break

                room_now = admin_client.get("/api/room").json()["room"]
                self.assertEqual(len(room_now["tables"]), 0)

                # All 3 deleted tables are in admin table history with unique IDs
                hist = admin_client.get("/api/admin/table-history").json()[
                    "archived_tables"
                ]
                self.assertEqual(len(hist), 3)
                hist_ids = {h["id"] for h in hist}
                self.assertEqual(hist_ids, set(initial_ids))

                # Full history page and JSON detail work for admin
                detail_json = admin_client.get("/api/admin/table-history/main")
                self.assertEqual(detail_json.status_code, 200)
                self.assertEqual(detail_json.json()["id"], "main")
                self.assertIsInstance(detail_json.json()["hands"], list)

                detail_html = admin_client.get("/admin/table-history/main")
                self.assertEqual(detail_html.status_code, 200)
                self.assertIn("Main Table", detail_html.text)
                self.assertIn("main", detail_html.text)

                # Resume "main" from history -> restores exact ID and vintage + 4-color style
                res = admin_client.post("/api/admin/table-history/main/resume")
                self.assertEqual(res.status_code, 200)
                room_after = admin_client.get("/api/room").json()["room"]
                self.assertEqual(len(room_after["tables"]), 1)
                resumed = room_after["tables"][0]
                self.assertEqual(resumed["id"], "main")
                self.assertEqual(resumed["card_style"], "vintage")
                self.assertEqual(resumed["card_back_style"], "noir")
                self.assertEqual(resumed["bg_theme"], "burgundy")
                self.assertEqual(resumed["table_theme"], "royal_blue")
                self.assertTrue(resumed["four_color"])

                # Delete ALL remaining active tables in one admin call
                del_all = admin_client.delete("/api/admin/tables")
                self.assertEqual(del_all.status_code, 200)
                self.assertEqual(len(del_all.json()["deleted_ids"]), 1)
                self.assertEqual(len(admin_client.get("/api/room").json()["room"]["tables"]), 0)

                # Purge another archived table permanently
                purge = admin_client.delete("/api/admin/table-history/turbo")
                self.assertEqual(purge.status_code, 200)
                self.assertEqual(len(purge.json()["archived_tables"]), 2)

                # Admin live asset hot-reload & auto-watch toggle work without server restart
                reload_res = admin_client.post(
                    "/api/admin/reload-assets", json={"mode": "soft"}
                )
                self.assertEqual(reload_res.status_code, 200)
                new_ver = reload_res.json()["asset_version"]
                self.assertIn(f"styles.css?v={new_ver}", admin_client.get("/").text)
                served_app_js = admin_client.get("/static/app.js").text
                self.assertIn(f"cards.js?v={new_ver}", served_app_js)
                # Ensure dynamic template literals in applyHotAssetReload are NOT mangled
                self.assertIn("`/static/cards.js?v=${encodeURIComponent(v)}`", served_app_js)

                auto_on = admin_client.patch(
                    "/api/admin/auto-reload", json={"enabled": True}
                )
                self.assertEqual(auto_on.status_code, 200)
                self.assertTrue(auto_on.json()["auto_reload"])
                auto_off = admin_client.patch(
                    "/api/admin/auto-reload", json={"enabled": False}
                )
                self.assertEqual(auto_off.status_code, 200)
                self.assertFalse(auto_off.json()["auto_reload"])

                # Non-admin cannot trigger asset reload
                self.assertEqual(
                    admin_client.post(
                        "/api/admin/reload-assets",
                        json={"mode": "soft"},
                        headers={"Authorization": f"Bearer {p1_token}"},
                    ).status_code,
                    403,
                )

    def test_disconnected_human_warns_and_auto_acts_on_timeout(self):
        async def run():
            events = []

            async def on_broadcast(table_id, event):
                events.append((table_id, event))

            room = PokerRoom(
                table_configs=[
                    {
                        "id": "main",
                        "name": "Main Table",
                        "small_blind": 10,
                        "default_buy_in": 2000,
                        "min_buy_in": 400,
                        "max_buy_in": 6000,
                        "max_seats": 2,
                    }
                ],
                on_broadcast=on_broadcast,
                bot_delay=None,
                turn_timeout=0.15,
                between_hand_delay=0.05,
                starting_balance=15000,
                state_store=None,
            )
            room.create_user("alice", "alicepw", balance=10000)
            room.start()
            try:
                await room.on_user_connected("alice", {"alice"})
                main = room.get_table("main")
                await main.sit_in("alice", buy_in=2000)

                # Wait until it is alice's turn
                for _ in range(100):
                    hand = main.table.current_hand
                    if (
                        hand is not None
                        and hand.phase == "WAITING_FOR_ACTION"
                        and hand.current_actor is not None
                        and hand.current_actor.name == "alice"
                    ):
                        break
                    await asyncio.sleep(0.02)

                hand = main.table.current_hand
                self.assertIsNotNone(hand)
                self.assertEqual(hand.current_actor.name, "alice")
                expected_action = (
                    "Check" if "Check" in hand.get_turn_context()["options"] else "Fold"
                )

                # Alice disconnects -> table must NOT pause, and disconnected warning is shown
                await room.on_user_disconnected("alice", set())
                self.assertFalse(main.paused)
                st = room.get_table_state_for_user("main", viewer=DEFAULT_ADMIN_USERNAME)
                self.assertEqual(st["disconnected_players"], ["alice"])

                # Wait for allocated turn timeout to auto-check or auto-fold alice
                await asyncio.sleep(0.35)
                alice_acts = [
                    ev
                    for tid, ev in events
                    if tid == "main"
                    and ev.get("type") == "PLAYER_ACTED"
                    and ev.get("player") == "alice"
                ]
                self.assertTrue(
                    any(ev["action"] == expected_action for ev in alice_acts),
                    f"Expected auto-{expected_action} on disconnect timeout, got {alice_acts}",
                )

                # Alice reconnects -> disconnected warning clears
                await room.on_user_connected("alice", {"alice"})
                st_after = room.get_table_state_for_user("main", viewer=DEFAULT_ADMIN_USERNAME)
                self.assertEqual(st_after["disconnected_players"], [])

                # Alice queues a chip top-up for the next hand while seated
                wallet_before = room.get_bankroll("alice").balance
                await main.add_chips("alice", 500)
                self.assertEqual(room.get_bankroll("alice").balance, wallet_before - 500)
                # Exceeding table max_buy_in (6000) is rejected
                with self.assertRaises(InvalidActionError):
                    await main.add_chips("alice", 10000)
                # Preparing next hand applies queued top-up to alice's stack
                seat_before = main._find_seat("alice").stack.value
                queued_before = main.pending_top_ups.get("alice", 0)
                async with main.controller.lock:
                    main._prepare_seats_for_next_hand()
                self.assertEqual(main.pending_top_ups.get("alice", 0), 0)
                self.assertEqual(
                    main._find_seat("alice").stack.value,
                    seat_before + queued_before,
                )
            finally:
                await room.close()

        asyncio.run(run())

    def test_human_only_table_waits_for_players_and_kick_bots(self):
        async def run():
            room = PokerRoom(
                table_configs=[
                    {
                        "id": "main",
                        "name": "Regular Table",
                        "small_blind": 10,
                        "default_buy_in": 2000,
                        "min_buy_in": 400,
                        "max_buy_in": 6000,
                        "max_seats": 4,
                    }
                ],
                bot_delay=None,
                turn_timeout=60.0,
                between_hand_delay=0.05,
                starting_balance=15000,
                state_store=None,
            )
            room.create_user("alice", "alicepw", balance=10000)
            room.create_user("bob", "bobpw", balance=10000)
            room.start()
            try:
                # 1. Human-only table starts empty and waits for 2+ humans
                ht = room.create_table(
                    name="Friends Only",
                    small_blind=10,
                    max_seats=6,
                    human_only=True,
                )
                self.assertTrue(ht.human_only)
                self.assertEqual(len(ht.table.seats), 0)
                await asyncio.sleep(0.15)
                self.assertIsNone(ht.table.current_hand)

                # First human sits in -> still waiting (1/2)
                await ht.sit_in("alice", buy_in=2000)
                self.assertEqual(len(ht.table.seats), 1)
                await asyncio.sleep(0.15)
                self.assertIsNone(ht.table.current_hand)

                # Second human sits in -> hand automatically deals!
                await ht.sit_in("bob", buy_in=2000)
                for _ in range(40):
                    if ht.table.current_hand is not None:
                        break
                    await asyncio.sleep(0.05)
                self.assertIsNotNone(ht.table.current_hand)
                self.assertEqual(len(ht.table.seats), 2)
                self.assertTrue(all(not p.is_bot for p in ht.table.seats))

                # 2. Kick bots from regular table -> sets human_only & removes bots on next hand
                main = room.get_table("main")
                self.assertFalse(main.human_only)
                self.assertGreater(sum(1 for p in main.table.seats if p.is_bot), 0)
                await room.kick_table_bots("main", acting_admin=DEFAULT_ADMIN_USERNAME)
                self.assertTrue(main.human_only)
                # Wait for current hand to finish and bots to be cleared on next hand
                for _ in range(60):
                    if len(main.table.seats) == 0 and main.table.current_hand is None:
                        break
                    await asyncio.sleep(0.05)
                self.assertEqual(len(main.table.seats), 0)
                self.assertIsNone(main.table.current_hand)
            finally:
                await room.close()

        asyncio.run(run())

    def test_bot_gpu_toggle_defaults_cpu_and_applies_next_hand(self):
        async def run():
            room = PokerRoom(
                bot_delay=None,
                turn_timeout=None,
                between_hand_delay=0.05,
                state_store=None,
            )
            room.start()
            try:
                main = room.get_table("main")
                bot_seat = next(p for p in main.table.seats if p.is_bot)
                # Default is standard CPU (use_gpu=False)
                self.assertFalse(bot_seat.agent.use_gpu)

                # Queue GPU toggle -> takes effect on the following hand
                res = await room.set_bot_gpu(
                    "main", bot_seat.name, True, acting_admin=DEFAULT_ADMIN_USERNAME
                )
                self.assertEqual(res["bot_name"], bot_seat.name)
                self.assertTrue(res["gpu_pending"])

                # Wait for next hand to apply the pending GPU toggle
                for _ in range(60):
                    if bot_seat.agent.use_gpu:
                        break
                    await asyncio.sleep(0.05)
                self.assertTrue(bot_seat.agent.use_gpu)
                st = main.get_state(viewer=DEFAULT_ADMIN_USERNAME)
                self.assertTrue(st["bot_gpu"][bot_seat.name]["enabled"])
                self.assertIsNone(st["bot_gpu"][bot_seat.name]["pending"])

                # Full GPU table switch enables GPU for all bots on the next hand
                t_res = await room.set_table_full_gpu(
                    "main", True, acting_admin=DEFAULT_ADMIN_USERNAME
                )
                self.assertTrue(t_res["full_gpu"])
                for _ in range(160):
                    if all(p.agent.use_gpu for p in main.table.seats if p.is_bot):
                        break
                    await asyncio.sleep(0.05)
                self.assertTrue(all(p.agent.use_gpu for p in main.table.seats if p.is_bot))

                # Graceful failure when CUDA is unavailable (server still runs on CPU)
                from unittest.mock import patch

                with patch("poker.web.room.is_gpu_available", return_value=False):
                    with self.assertRaises(InvalidActionError):
                        await room.set_bot_gpu(
                            "main", bot_seat.name, True, acting_admin=DEFAULT_ADMIN_USERNAME
                        )
                    with self.assertRaises(InvalidActionError):
                        await room.set_table_full_gpu(
                            "main", True, acting_admin=DEFAULT_ADMIN_USERNAME
                        )
            finally:
                await room.close()

        asyncio.run(run())

    def test_human_sit_out_holds_seat_continues_game_and_expires(self):
        async def run():
            room = PokerRoom(
                bot_delay=None,
                turn_timeout=None,
                between_hand_delay=0.04,
                sit_out_timeout=0.35,
                state_store=None,
            )
            room.create_user("alice", "alicepw", balance=10000)
            room.start()
            try:
                main = room.get_table("main")
                await main.sit_in("alice", buy_in=2000)
                # Wait until alice is seated
                for _ in range(50):
                    if "alice" in main.human_seats:
                        break
                    await asyncio.sleep(0.03)
                self.assertIn("alice", main.human_seats)

                # Sit out: alice stays in human_seats, is removed from active table.seats, and game continues!
                await main.sit_out("alice")
                for _ in range(50):
                    st = main.get_state("alice")
                    if st["sitting_out"]:
                        break
                    # If it's alice's turn in the current hand, fold so the hand finishes
                    if main.is_user_turn("alice"):
                        await main.submit_action("alice", "Fold")
                    await asyncio.sleep(0.03)

                st = main.get_state("alice")
                self.assertTrue(st["human_seated"])
                self.assertTrue(st["sitting_out"])
                self.assertIsNotNone(st["sit_out_until"])
                held_stack = st["sit_out_stack"]
                self.assertGreater(held_stack, 0)
                self.assertIsNone(main._find_seat("alice"))
                # Alice remains visible in table seats (grayed out / sitting_out) while not dealt cards
                self.assertIn("alice", st["sitting_out_players"])
                alice_seat = next((s for s in st["seats"] if s["name"] == "alice"), None)
                self.assertIsNotNone(alice_seat)
                self.assertTrue(alice_seat["sitting_out"])
                self.assertEqual(alice_seat["stack"], held_stack)

                # Game continues dealing hands to the other players while alice sits out
                h_before = main.table.hand_number
                for _ in range(50):
                    if main.table.hand_number > h_before:
                        break
                    await asyncio.sleep(0.04)
                self.assertGreater(main.table.hand_number, h_before)

                # Sit back in before timeout -> alice returns with her preserved stack
                await main.sit_back_in("alice")
                for _ in range(50):
                    if main._find_seat("alice") is not None:
                        break
                    await asyncio.sleep(0.04)
                self.assertIsNotNone(main._find_seat("alice"))
                self.assertFalse(main.get_state("alice")["sitting_out"])

                # Sit out again and let the timeout expire -> auto-cashes out to wallet
                wallet_before = room.get_bankroll("alice").balance
                await main.sit_out("alice")
                for _ in range(80):
                    if "alice" not in main.human_seats:
                        break
                    if main.is_user_turn("alice"):
                        await main.submit_action("alice", "Fold")
                    await asyncio.sleep(0.04)
                self.assertNotIn("alice", main.human_seats)
                self.assertGreater(room.get_bankroll("alice").balance, wallet_before)
            finally:
                await room.close()

        asyncio.run(run())

    def test_bot_bankrolls_reload_and_cash_out(self):
        async def run():
            from poker.web.room import DEFAULT_BOT_BANKROLL

            room = PokerRoom(
                table_configs=[
                    {
                        "id": "main",
                        "name": "Main Table",
                        "small_blind": 10,
                        "default_buy_in": 2000,
                        "min_buy_in": 400,
                        "max_buy_in": 6000,
                        "max_seats": 4,
                    }
                ],
                bot_delay=None,
                turn_timeout=60.0,
                between_hand_delay=0.05,
                state_store=None,
            )
            try:
                main = room.get_table("main")
                bots = [p for p in main.table.seats if p.is_bot]
                self.assertEqual(len(bots), 4)

                # 1. Each seated bot withdrew default_buy_in from its own bankroll
                b0 = bots[0]
                br0 = room.get_bot_bankroll(b0.name)
                self.assertEqual(b0.stack.value, 2000)
                self.assertEqual(br0.balance, DEFAULT_BOT_BANKROLL - 2000)

                # 2. Short-stacked bot reloads from its own bankroll up to default_buy_in
                b0.stack.value = 300
                br0.balance = 5000
                async with main.controller.lock:
                    main._prepare_seats_for_next_hand()
                self.assertEqual(b0.stack.value, 2000)
                self.assertEqual(br0.balance, 5000 - 1700)

                # 3. Partial reload when bot's bankroll has less than needed
                b0.stack.value = 200
                br0.balance = 600
                async with main.controller.lock:
                    main._prepare_seats_for_next_hand()
                self.assertEqual(b0.stack.value, 800)
                self.assertEqual(br0.balance, 0)

                # 4. Busted bot with $0 bankroll leaves the table and is replaced by a solvent bot
                b0_name = b0.name
                b0.stack.value = 0
                br0.balance = 0
                async with main.controller.lock:
                    main._prepare_seats_for_next_hand()
                self.assertIsNone(main._find_seat(b0_name))
                self.assertEqual(len(main.table.seats), 4)

                # 5. Bot replaced by a human cashes out its stack back to its bankroll
                room.create_user("alice", "alicepw", balance=10000)
                target_bot = next(p for p in main.table.seats if p.is_bot)
                target_bot.stack.value = 3450
                br_before = room.get_bot_bankroll(target_bot.name).balance
                await main.sit_in("alice", buy_in=2000)
                self.assertEqual(
                    room.get_bot_bankroll(target_bot.name).balance,
                    br_before + 3450,
                )

                # 6. Admin set & reset bot bankrolls (deducting in-play chips on reset)
                room.admin_set_bot_bankroll(target_bot.name, 12345, acting_admin="admin")
                self.assertEqual(room.get_bot_bankroll(target_bot.name).balance, 12345)
                seated_bot = next(p for p in main.table.seats if p.is_bot)
                seated_stack = seated_bot.stack.value
                room.admin_reset_bot_bankrolls(acting_admin="admin")
                self.assertEqual(
                    room.get_bot_bankroll(seated_bot.name).balance,
                    DEFAULT_BOT_BANKROLL - seated_stack,
                )
            finally:
                await room.close()

        asyncio.run(run())

    def test_tournament_table_blinds_eliminations_and_payouts(self):
        async def run():
            room = PokerRoom(
                table_configs=[],
                bot_delay=None,
                turn_timeout=60.0,
                between_hand_delay=0.05,
                state_store=None,
            )
            room.create_user("alice", "alicepw", balance=5000)
            try:
                lt = room.create_table(
                    name="Sunday Major",
                    game_type="tournament",
                    small_blind=25,
                    max_seats=4,
                    bot_count=3,
                    default_buy_in=100,
                    starting_chips=5000,
                    blind_level_minutes=5,
                    payout_structure="top_2",
                    allow_rebuy=False,
                    late_reg_levels=2,
                )
                self.assertEqual(lt.game_type, "tournament")
                self.assertEqual(lt._blinds_label(), "25 / 50")
                # 3 bots seated, waiting for 1 human to reach 4/4 before starting
                self.assertEqual(lt.tournament_status, "registering")
                self.assertEqual(lt.prize_pool, 300)
                self.assertEqual(len(lt.table.seats), 3)
                self.assertTrue(all(p.stack.value == 5000 for p in lt.table.seats))

                # Alice registers as 4th player -> tournament starts (4/4) and top-ups are rejected
                await lt.sit_in("alice")
                self.assertEqual(lt.tournament_status, "running")
                self.assertEqual(lt.prize_pool, 400)
                self.assertEqual(len(lt.table.seats), 4)
                self.assertEqual(room.get_bankroll("alice").balance, 4900)
                self.assertEqual(lt._find_seat("alice").stack.value, 5000)
                with self.assertRaises(InvalidActionError):
                    await lt.add_chips("alice", 500)

                # Timed blind level increment advances 25/50 -> 50/100
                lt.next_level_at = 0.0
                async with lt.controller.lock:
                    lt._prepare_seats_for_next_hand()
                self.assertEqual(lt.blind_level, 2)
                self.assertEqual(lt.small_blind, 50)
                self.assertEqual(lt.big_blind, 100)
                self.assertEqual(lt._blinds_label(), "50 / 100")

                # Eliminate 3 bots -> alice wins 1st place (65% of $400 = $260)
                lt.table.hand_number = 5
                bots = [p for p in lt.table.seats if p.is_bot]
                for b in bots:
                    b.stack.value = 0
                alice_br_before = room.get_bankroll("alice").balance
                async with lt.controller.lock:
                    lt._prepare_seats_for_next_hand()
                self.assertEqual(lt.tournament_status, "finished")
                self.assertEqual(lt.tournament_winner, "alice")
                self.assertEqual(room.get_bankroll("alice").balance, alice_br_before + 260)
            finally:
                await room.close()

        asyncio.run(run())

    def test_between_hand_delay_applies_on_fold_out_and_resumed_hand(self):
        async def run():
            import time

            async def noop_broadcast(_tid, _ev):
                pass

            delay = 0.55
            room = PokerRoom(
                table_configs=[
                    {
                        "id": "hu_fold",
                        "name": "HU Fold Pause",
                        "small_blind": 5,
                        "max_seats": 2,
                        "bot_count": 0,
                        "human_only": True,
                        "min_buy_in": 100,
                        "default_buy_in": 500,
                        "max_buy_in": 1000,
                        "starting_chips": 500,
                    }
                ],
                on_broadcast=noop_broadcast,
                bot_delay=None,
                between_hand_delay=delay,
                state_store=None,
            )
            try:
                room.create_user("alice", "secret", balance=5000)
                room.create_user("bob", "secret", balance=5000)
                lt = room.get_table("hu_fold")
                await lt.sit_in("alice", 500)
                await lt.sit_in("bob", 500)

                # Simulate a restored in-progress hand before _run_loop starts
                async with lt.controller.lock:
                    lt._prepare_seats_for_next_hand()
                await lt.controller.start_next_hand()
                first_hand_id = lt.table.current_hand.id

                room.start()
                await asyncio.sleep(0.05)

                # First actor folds -> hand ends by fold-out (not showdown)
                actor = lt.table.current_hand.current_actor.name
                t_fold = time.monotonic()
                await lt.submit_action(actor, "Fold")
                self.assertEqual(lt.table.current_hand.phase, "HAND_OVER")
                self.assertTrue(lt.table.current_hand.over)

                # Wait until next hand is dealt and verify full between_hand_delay elapsed
                deadline = t_fold + 3.0
                while time.monotonic() < deadline:
                    cur = lt.table.current_hand
                    if cur is not None and cur.id != first_hand_id:
                        break
                    await asyncio.sleep(0.02)
                elapsed_1 = time.monotonic() - t_fold
                self.assertNotEqual(lt.table.current_hand.id, first_hand_id)
                self.assertGreaterEqual(elapsed_1, delay - 0.05)

                # Second hand (dealt by _run_loop) also folds out -> must also wait full delay
                second_hand_id = lt.table.current_hand.id
                actor2 = lt.table.current_hand.current_actor.name
                t_fold2 = time.monotonic()
                await lt.submit_action(actor2, "Fold")
                self.assertEqual(lt.table.current_hand.phase, "HAND_OVER")

                deadline2 = t_fold2 + 3.0
                while time.monotonic() < deadline2:
                    cur = lt.table.current_hand
                    if cur is not None and cur.id != second_hand_id:
                        break
                    await asyncio.sleep(0.02)
                elapsed_2 = time.monotonic() - t_fold2
                self.assertNotEqual(lt.table.current_hand.id, second_hand_id)
                self.assertGreaterEqual(elapsed_2, delay - 0.05)
            finally:
                await room.close()

        asyncio.run(run())

    def test_cash_unresponsive_and_logout_away_then_removed(self):
        async def run():
            import time

            async def noop_broadcast(_tid, _ev):
                pass

            room = PokerRoom(
                table_configs=[
                    {
                        "id": "cash_away",
                        "name": "Cash Away Test",
                        "small_blind": 5,
                        "max_seats": 2,
                        "bot_count": 1,
                        "min_buy_in": 100,
                        "default_buy_in": 500,
                        "max_buy_in": 1000,
                        "starting_chips": 500,
                    },
                    {
                        "id": "tourn_no_away",
                        "name": "Tourn No Away",
                        "game_type": "tournament",
                        "small_blind": 25,
                        "max_seats": 2,
                        "bot_count": 1,
                        "default_buy_in": 100,
                        "min_buy_in": 100,
                        "max_buy_in": 100,
                        "starting_chips": 5000,
                        "blind_level_minutes": 5,
                    },
                ],
                on_broadcast=noop_broadcast,
                bot_delay=None,
                between_hand_delay=0.05,
                sit_out_timeout=0.45,
                cash_inactivity_timeout=0.35,
                state_store=None,
            )
            try:
                room.create_user("alice", "secret", balance=5000)
                room.create_user("bob", "secret", balance=5000)

                cash_lt = room.get_table("cash_away")
                tourn_lt = room.get_table("tourn_no_away")
                await cash_lt.sit_in("alice", 500)
                await tourn_lt.sit_in("bob")
                room.start()

                # 1) Inactive for > cash_inactivity_timeout (2 min in prod) -> auto Sit Out (never paused)
                deadline = time.monotonic() + 3.0
                while time.monotonic() < deadline:
                    info = cash_lt.human_seats.get("alice")
                    if info and info.get("sitting_out"):
                        break
                    await asyncio.sleep(0.03)
                self.assertFalse(cash_lt.paused)
                self.assertIn("alice", cash_lt.human_seats)
                self.assertTrue(cash_lt.human_seats["alice"].get("sitting_out"))

                # 2) After sit_out_timeout (10 min in prod) -> removed from cash table and cashed out
                deadline2 = time.monotonic() + 4.0
                while time.monotonic() < deadline2:
                    if "alice" not in cash_lt.human_seats:
                        break
                    await asyncio.sleep(0.03)
                self.assertNotIn("alice", cash_lt.human_seats)
                self.assertIsNone(cash_lt._find_seat("alice"))
                self.assertGreater(room.get_bankroll("alice").balance, 4500)

                # 3) Logout puts cash player into Sit Out -> removed after sit_out_timeout
                await cash_lt.sit_in("alice", 500)
                deadline3 = time.monotonic() + 2.0
                while time.monotonic() < deadline3:
                    if "alice" in cash_lt.human_seats:
                        break
                    await asyncio.sleep(0.03)
                self.assertIn("alice", cash_lt.human_seats)
                self.assertFalse(cash_lt.human_seats["alice"].get("sitting_out", False))

                await room.on_user_disconnected("alice", set(), logged_out=True)
                self.assertFalse(cash_lt.paused)

                deadline4 = time.monotonic() + 4.0
                while time.monotonic() < deadline4:
                    info = cash_lt.human_seats.get("alice")
                    if info and info.get("sitting_out"):
                        break
                    await asyncio.sleep(0.03)
                self.assertIn("alice", cash_lt.human_seats)
                self.assertTrue(cash_lt.human_seats["alice"].get("sitting_out"))

                deadline5 = time.monotonic() + 4.0
                while time.monotonic() < deadline5:
                    if "alice" not in cash_lt.human_seats:
                        break
                    await asyncio.sleep(0.03)
                self.assertNotIn("alice", cash_lt.human_seats)

                # 4) Tournament player is NEVER sat out or removed by cash inactivity/logout
                await room.on_user_disconnected("bob", set(), logged_out=True)
                await asyncio.sleep(0.6)
                self.assertIn("bob", tourn_lt.human_seats)
                self.assertFalse(tourn_lt.human_seats["bob"].get("sitting_out", False))
            finally:
                await room.close()

        asyncio.run(run())

    def test_close_table_waits_for_hand_finish_warns_refunds_and_archives(self):
        async def run():
            import time

            events = []

            async def record_broadcast(tid, ev):
                events.append((tid, ev))

            room = PokerRoom(
                table_configs=[
                    {
                        "id": "graceful_close",
                        "name": "Graceful Close Cash",
                        "small_blind": 5,
                        "max_seats": 2,
                        "bot_count": 0,
                        "human_only": True,
                        "min_buy_in": 100,
                        "default_buy_in": 500,
                        "max_buy_in": 1000,
                        "starting_chips": 500,
                    }
                ],
                on_broadcast=record_broadcast,
                bot_delay=None,
                between_hand_delay=0.05,
                state_store=None,
            )
            try:
                room.create_user("alice", "secret", balance=5000)
                room.create_user("bob", "secret", balance=5000)
                lt = room.get_table("graceful_close")
                await lt.sit_in("alice", 500)
                await lt.sit_in("bob", 500)
                room.start()

                # Wait for live hand to be dealt
                deadline = time.monotonic() + 2.0
                while time.monotonic() < deadline:
                    if lt.table.current_hand and lt.table.current_hand.phase == "WAITING_FOR_ACTION":
                        break
                    await asyncio.sleep(0.02)
                self.assertEqual(lt.table.current_hand.phase, "WAITING_FOR_ACTION")

                # Admin requests close mid-hand -> enters pending_close, NOT immediately removed
                res = await room.close_table("graceful_close", closed_by="admin")
                self.assertEqual(res["status"], "pending_close")
                self.assertIn("graceful_close", room.tables)
                self.assertTrue(lt.pending_close)

                # Current actor folds -> hand ends -> table finishes pause, refunds both players, archives & closes
                actor = lt.table.current_hand.current_actor.name
                await lt.submit_action(actor, "Fold")

                deadline2 = time.monotonic() + 3.0
                while time.monotonic() < deadline2:
                    if "graceful_close" not in room.tables:
                        break
                    await asyncio.sleep(0.03)
                self.assertNotIn("graceful_close", room.tables)
                self.assertIn("graceful_close", room.archived_tables)
                # Total chips across alice + bob must equal 10000 (all refunded cleanly)
                total_wallets = (
                    room.get_bankroll("alice").balance + room.get_bankroll("bob").balance
                )
                self.assertEqual(total_wallets, 10000)
                self.assertTrue(
                    any(ev.get("type") == "TABLE_CLOSED" for _tid, ev in events)
                )
            finally:
                await room.close()

        asyncio.run(run())

    def test_cash_table_rake_defaults_post_creation_edit_and_analytics(self):
        async def run():
            async def noop_broadcast(_tid, _ev):
                pass

            room = PokerRoom(
                table_configs=[],
                on_broadcast=noop_broadcast,
                bot_delay=None,
                between_hand_delay=0.05,
                state_store=None,
            )
            try:
                room.create_user("alice", "secret", balance=10000)
                room.create_user("bob", "secret", balance=10000)

                # 1) Sensible default rake for cash table (5% capped at 3 BB = $60 at $10/$20)
                lt = room.create_table(
                    name="Rake Cash",
                    small_blind=10,
                    max_seats=2,
                    human_only=True,
                    game_type="cash",
                    created_by="admin",
                )
                self.assertEqual(lt.rake_pct, 5.0)
                self.assertEqual(lt.rake_cap, 60)

                # Tournament table always has 0 rake
                tourn = room.create_table(
                    name="No Rake Tourn",
                    small_blind=25,
                    max_seats=2,
                    human_only=True,
                    game_type="tournament",
                    created_by="admin",
                )
                self.assertEqual(tourn.rake_pct, 0.0)
                self.assertEqual(tourn.rake_cap, 0)
                with self.assertRaises(InvalidActionError):
                    await room.set_table_rake(tourn.id, 5.0, 50, acting_admin="admin")

                # 2) Admin edits rake after creation (10% capped at $15)
                await room.set_table_rake(lt.id, 10.0, 15, acting_admin="admin")
                self.assertEqual(lt.rake_pct, 10.0)
                self.assertEqual(lt.rake_cap, 15)
                self.assertEqual(lt.table.rake_pct, 10.0)
                self.assertEqual(lt.table.rake_cap, 15)

                await lt.sit_in("alice", 2000)
                await lt.sit_in("bob", 2000)

                # 3) Preflop fold-out -> No Flop, No Drop ($0 rake)
                await lt.controller.start_next_hand()
                actor = lt.table.current_hand.current_actor.name
                await lt.submit_action(actor, "Fold")
                self.assertEqual(lt.table.current_hand.phase, "HAND_OVER")
                self.assertEqual(lt.table.current_hand.rake_taken, 0)
                self.assertEqual(lt.rake_total, 0)

                # 4) Postflop pot -> rake collected & capped properly
                await lt.controller.start_next_hand()
                # Preflop: SB calls to $20, BB raises to $100, SB calls -> $200 pot on Flop
                a1 = lt.table.current_hand.current_actor.name
                await lt.submit_action(a1, "Call")
                a2 = lt.table.current_hand.current_actor.name
                await lt.submit_action(a2, "Raise", amount=100)
                a3 = lt.table.current_hand.current_actor.name
                await lt.submit_action(a3, "Call")
                self.assertEqual(len(lt.table.current_hand.comcards), 3)

                # Flop: bet $100, fold -> pot is $300 -> 10% = $30, capped at $15
                f1 = lt.table.current_hand.current_actor.name
                await lt.submit_action(f1, "Bet", amount=100)
                f2 = lt.table.current_hand.current_actor.name
                await lt.submit_action(f2, "Fold")
                self.assertEqual(lt.table.current_hand.phase, "HAND_OVER")
                self.assertEqual(lt.table.current_hand.rake_taken, 15)
                self.assertEqual(lt.rake_total, 15)
                self.assertEqual(lt.raked_hands, 1)

                # 5) Rake analytics breakdown
                stats = room.get_table_rake_stats(lt.id)
                self.assertEqual(stats["total_rake"], 15)
                self.assertEqual(stats["raked_hands"], 1)
                self.assertEqual(stats["total_hands"], 2)
                self.assertEqual(stats["last_1h_rake"], 15)
                self.assertEqual(stats["last_24h_rake"], 15)
                self.assertGreater(stats["avg_hourly"], 0)
                self.assertGreater(stats["avg_daily"], 0)
                self.assertEqual(len(stats["daily_breakdown"]), 1)
                self.assertEqual(stats["daily_breakdown"][0]["rake"], 15)
                self.assertEqual(len(stats["recent_rakes"]), 1)

                # 6) Room-wide Admin Rake Overview (active -> archived preservation)
                ov = room.get_room_rake_overview()
                self.assertEqual(ov["total_rake"], 15)
                self.assertEqual(ov["active_rake"], 15)
                self.assertEqual(ov["archived_rake"], 0)
                self.assertTrue(any(t["table_id"] == lt.id and t["total_rake"] == 15 for t in ov["tables"]))

                # Close/archive the table and confirm room-wide total rake preserves archived rake
                await room.close_table(lt.id, closed_by="admin")
                ov_after = room.get_room_rake_overview()
                self.assertEqual(ov_after["total_rake"], 15)
                self.assertEqual(ov_after["active_rake"], 0)
                self.assertEqual(ov_after["archived_rake"], 15)
                self.assertEqual(ov_after["archived_cash_tables"], 1)
            finally:
                await room.close()

        asyncio.run(run())

    def test_per_table_chat_messages_rate_limit_persistence_and_clear(self):
        async def run():
            async def noop_broadcast(_tid, _ev):
                pass

            room = PokerRoom(
                table_configs=[],
                on_broadcast=noop_broadcast,
                bot_delay=None,
                between_hand_delay=0.05,
                state_store=None,
            )
            try:
                room.create_user("alice", "secret", balance=5000)
                lt = room.create_table(
                    name="Chat Table",
                    small_blind=10,
                    max_seats=6,
                    human_only=True,
                    created_by="admin",
                )
                await lt.sit_in("alice", 1000)

                # Empty message rejected
                with self.assertRaises(InvalidActionError):
                    lt.add_chat_message("alice", "   ")

                # Valid message recorded with seated=True and trimmed whitespace
                m1 = lt.add_chat_message("alice", "  nice   hand!  ", display_name="Alice", is_admin=False)
                self.assertEqual(m1["text"], "nice hand!")
                self.assertTrue(m1["seated"])
                self.assertEqual(len(lt.get_state("alice")["chat_messages"]), 1)

                # Immediate rapid duplicate from same user throttled
                with self.assertRaises(InvalidActionError):
                    lt.add_chat_message("alice", "spam")

                # Different user (spectator admin) can send immediately
                m2 = lt.add_chat_message("admin", "gg", display_name="Admin", is_admin=True)
                self.assertFalse(m2["seated"])
                self.assertTrue(m2["is_admin"])
                self.assertEqual(len(lt.chat_messages), 2)

                # Persists in snapshot
                snap = lt.to_snapshot()
                self.assertEqual(len(snap["chat_messages"]), 2)

                # Clear chat empties list
                lt.clear_chat()
                self.assertEqual(lt.chat_messages, [])
            finally:
                await room.close()

        asyncio.run(run())

    def test_persistent_24h_session_cookie_survives_server_restart(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            data_dir = Path(tmpdir)
            app1 = create_app(
                bot_delay=None,
                between_hand_delay=0.05,
                auto_start=False,
                data_dir=data_dir,
            )
            with TestClient(app1) as client1:
                res = _login(client1, DEFAULT_ADMIN_USERNAME, DEFAULT_ADMIN_PASSWORD)
                self.assertEqual(res.status_code, 200)
                set_cookie_hdr = res.headers.get("set-cookie", "")
                self.assertIn("Max-Age=86400", set_cookie_hdr)
                cookie_val = client1.cookies.get("poker_session")
                self.assertTrue(cookie_val)

            # Simulate full server restart with a brand new app pointing at the same data_dir
            app2 = create_app(
                bot_delay=None,
                between_hand_delay=0.05,
                auto_start=False,
                data_dir=data_dir,
            )
            with TestClient(app2) as client2:
                client2.cookies.set("poker_session", cookie_val)
                me = client2.get("/api/me").json()
                self.assertTrue(me["authenticated"])
                self.assertEqual(me["user"]["username"], DEFAULT_ADMIN_USERNAME)
                self.assertEqual(me["token"], cookie_val)

                # Logout revokes and persists revocation across restart
                out = client2.post("/api/logout")
                self.assertEqual(out.status_code, 200)

            app3 = create_app(
                bot_delay=None,
                between_hand_delay=0.05,
                auto_start=False,
                data_dir=data_dir,
            )
            with TestClient(app3) as client3:
                client3.cookies.set("poker_session", cookie_val)
                me3 = client3.get("/api/me").json()
                self.assertFalse(me3["authenticated"])

    def test_time_bank_extends_active_turn_and_deducts_reserve(self):
        async def run():
            async def noop_broadcast(_tid, _ev):
                pass

            room = PokerRoom(
                table_configs=[],
                on_broadcast=noop_broadcast,
                bot_delay=None,
                turn_timeout=30.0,
                between_hand_delay=0.05,
                state_store=None,
            )
            try:
                room.create_user("alice", "secret", balance=5000)
                room.create_user("bob", "secret", balance=5000)
                lt = room.create_table(
                    name="Time Bank Table",
                    small_blind=10,
                    max_seats=2,
                    human_only=True,
                    created_by="admin",
                )
                await lt.sit_in("alice", 1000)
                await lt.sit_in("bob", 1000)
                await lt.controller.start_next_hand()

                actor = lt.table.current_hand.current_actor.name
                other = "bob" if actor == "alice" else "alice"
                before_rem = lt.controller.get_state(viewer=actor)["turn_timer"]["remaining"]
                self.assertEqual(lt.get_state(actor)["time_bank"], 60.0)

                # Non-acting player cannot use time bank
                with self.assertRaises(InvalidActionError):
                    await lt.use_time_bank(other)

                # Acting player extends turn by 15s
                res = await lt.use_time_bank(actor)
                self.assertEqual(res["added_seconds"], 15.0)
                self.assertEqual(res["time_bank_remaining"], 45.0)
                after_rem = lt.controller.get_state(viewer=actor)["turn_timer"]["remaining"]
                self.assertGreater(after_rem, before_rem + 10.0)
                self.assertEqual(lt.get_state(actor)["time_bank"], 45.0)
            finally:
                await room.close()

        asyncio.run(run())

    def test_run_it_twice_deals_two_boards_and_splits_pot_conserving_chips(self):
        async def run():
            async def noop_broadcast(_tid, _ev):
                pass

            room = PokerRoom(
                table_configs=[],
                on_broadcast=noop_broadcast,
                bot_delay=None,
                between_hand_delay=0.05,
                state_store=None,
            )
            try:
                room.create_user("alice", "secret", balance=5000)
                room.create_user("bob", "secret", balance=5000)
                lt = room.create_table(
                    name="RIT Cash",
                    small_blind=10,
                    max_seats=2,
                    human_only=True,
                    rake_pct=0.0,
                    rake_cap=0,
                    created_by="admin",
                )
                await lt.sit_in("alice", 1000)
                await lt.sit_in("bob", 1000)
                await lt.set_run_it_twice("alice", True)
                await lt.set_run_it_twice("bob", True)
                self.assertTrue(lt.get_state("alice")["run_it_twice_pref"])

                await lt.controller.start_next_hand()
                a1 = lt.table.current_hand.current_actor.name
                await lt.submit_action(a1, "AllIn")
                a2 = lt.table.current_hand.current_actor.name
                await lt.submit_action(a2, "AllIn")

                hand = lt.table.current_hand
                self.assertEqual(hand.phase, "HAND_OVER")
                self.assertTrue(hand.run_it_twice)
                self.assertEqual(len(hand.comcards), 5)
                self.assertEqual(len(hand.comcards_second), 5)
                # All 10 board cards across Run 1 and Run 2 must be distinct (dealt from same deck)
                all_board = [str(c) for c in hand.comcards] + [str(c) for c in hand.comcards_second]
                self.assertEqual(len(set(all_board)), 10)
                # Total chips across both players strictly conserved (= 2000)
                total_chips = sum(p.stack.value for p in lt.table.seats)
                self.assertEqual(total_chips, 2000)
                hdict = hand.to_dict(viewer="alice")
                self.assertTrue(hdict["run_it_twice"])
                self.assertEqual(len(hdict["board_second"]), 5)
                self.assertEqual(len(hdict["showdown_second"]), 2)
            finally:
                await room.close()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main(verbosity=2)
