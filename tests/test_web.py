import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from poker.web.persistence import StateStore
from poker.web.room import PokerRoom
from poker.web.server import create_app


class TestMultiTableWebRoom(unittest.TestCase):
    def test_static_and_room_api_routes(self):
        app = create_app(
            bot_delay=None,
            between_hand_delay=0.05,
            auto_start=False,
            data_dir=None,
        )
        with TestClient(app) as client:
            r = client.get("/")
            self.assertEqual(r.status_code, 200)
            self.assertIn("Hold'em Room", r.text)

            for path in (
                "/static/styles.css",
                "/static/app.js",
                "/static/cards.js",
                "/static/assets/table.svg",
                "/static/assets/card-back.svg",
                "/static/assets/dealer.svg",
                "/static/assets/chip.svg",
            ):
                res = client.get(path)
                self.assertEqual(res.status_code, 200, f"Failed to load {path}")

            res = client.get("/api/room")
            self.assertEqual(res.status_code, 200)
            data = res.json()
            self.assertEqual(data["type"], "ROOM_SYNC")
            self.assertEqual(len(data["room"]["tables"]), 3)
            self.assertEqual(data["room"]["bankroll"]["balance"], 15000)

    def test_autonomous_tables_and_multi_table_sit_leave_bankroll(self):
        async def run():
            room = PokerRoom(
                bot_delay=None,
                turn_timeout=60.0,
                between_hand_delay=0.02,
                starting_balance=10000,
            )
            room.start()
            # Let autonomous bot tables play at least one hand on their own
            await asyncio.sleep(0.25)
            for tid, lt in room.tables.items():
                self.assertGreaterEqual(
                    lt.table.hand_number, 1, f"Table {tid} did not run autonomously"
                )

            # Sit in at TWO tables simultaneously
            await room.get_table("main").sit_in(buy_in=2000)
            await room.get_table("turbo").sit_in(buy_in=1000)
            self.assertEqual(room.bankroll.balance, 7000)
            self.assertEqual(room.total_chips_in_play(), 3000)

            summary = room.get_room_summary()
            self.assertEqual(len(summary["bankroll"]["active_seats"]), 2)
            self.assertEqual(summary["bankroll"]["total_equity"], 10000)

            # Leave both tables and verify chips return to independent bankroll
            await room.get_table("main").leave()
            await room.get_table("turbo").leave()

            # Wait briefly for any active hand to finish if seated mid-hand
            for _ in range(30):
                for lt in room.tables.values():
                    if lt.is_human_turn():
                        await lt.submit_action("Fold")
                if not room.active_seats_info():
                    break
                await asyncio.sleep(0.05)

            self.assertEqual(len(room.active_seats_info()), 0)
            self.assertGreater(room.bankroll.balance, 0)
            # Total equity conservation: wallet == starting_balance + total_net
            self.assertEqual(
                room.bankroll.balance,
                room.bankroll.starting_balance + room.bankroll.total_net,
            )

            await room.close()

        asyncio.run(run())

    def test_websocket_sit_in_action_fog_of_war_and_leave(self):
        app = create_app(
            bot_delay=None,
            turn_timeout=60.0,
            between_hand_delay=0.05,
            starting_balance=15000,
            auto_start=True,
            data_dir=None,
        )
        with TestClient(app) as client:
            with client.websocket_connect("/ws") as ws:
                sync = ws.receive_json()
                self.assertEqual(sync["type"], "ROOM_SYNC")
                self.assertEqual(sync["room"]["bankroll"]["balance"], 15000)
                self.assertIn("main", sync["table_states"])

                # Sit in at main table with $2000
                ws.send_json({"type": "SIT_IN", "table_id": "main", "buy_in": 2000})

                # Receive events until Player0 gets a turn at main table
                got_turn = False
                for _ in range(250):
                    msg = ws.receive_json()
                    if msg["type"] != "ROOM_EVENT" or msg["table_id"] != "main":
                        continue
                    hand = msg["state"]["hand"]
                    if hand and hand["phase"] == "WAITING_FOR_ACTION":
                        for p in hand["players"]:
                            if p["name"] == "Player0":
                                self.assertEqual(len(p["cards"]), 2)
                            else:
                                self.assertIsNone(p["cards"])
                    if (
                        msg["event"].get("type") == "TURN_STARTED"
                        and msg["event"].get("player") == "Player0"
                    ):
                        self.assertIsNotNone(msg["state"]["turn_timer"])
                        self.assertEqual(msg["state"]["turn_timer"]["duration"], 60.0)
                        got_turn = True
                        break

                self.assertTrue(got_turn, "Player0 never received a turn at main table")

                # Fold and leave table
                ws.send_json({"type": "ACTION", "table_id": "main", "action": "Fold"})
                ws.send_json({"type": "LEAVE_TABLE", "table_id": "main"})

                cashed_out = False
                for _ in range(200):
                    msg = ws.receive_json()
                    if msg["type"] == "ROOM_EVENT" and msg["table_id"] == "main":
                        if (
                            not msg["state"]["human_seated"]
                            and msg["state"]["pending_sit_in"] is None
                        ):
                            cashed_out = True
                            break

                self.assertTrue(cashed_out, "Player0 did not cash out cleanly")

    def test_websocket_create_custom_table_and_validation(self):
        app = create_app(
            bot_delay=(0.03, 0.06),
            turn_timeout=60.0,
            between_hand_delay=0.05,
            starting_balance=20000,
            auto_start=True,
            data_dir=None,
        )
        with TestClient(app) as client:
            with client.websocket_connect("/ws") as ws:
                sync = ws.receive_json()
                self.assertEqual(len(sync["room"]["tables"]), 3)

                # Invalid seat count (e.g. 12) returns ERROR
                ws.send_json(
                    {
                        "type": "CREATE_TABLE",
                        "name": "Too Big",
                        "small_blind": 10,
                        "max_seats": 12,
                    }
                )
                err = None
                for _ in range(50):
                    msg = ws.receive_json()
                    if msg["type"] == "ERROR":
                        err = msg
                        break
                self.assertIsNotNone(err)

                # Create a valid 8-max $50/$100 custom table
                ws.send_json(
                    {
                        "type": "CREATE_TABLE",
                        "name": "VIP Lounge",
                        "small_blind": 50,
                        "max_seats": 8,
                        "default_buy_in": 10000,
                    }
                )
                created_id = None
                synced_tables = None
                for _ in range(80):
                    msg = ws.receive_json()
                    if msg["type"] == "ROOM_SYNC":
                        synced_tables = msg["room"]["tables"]
                    elif msg["type"] == "TABLE_CREATED":
                        created_id = msg["table_id"]
                        break

                self.assertIsNotNone(created_id)
                self.assertIsNotNone(synced_tables)
                self.assertEqual(len(synced_tables), 4)
                vip = next(t for t in synced_tables if t["id"] == created_id)
                self.assertEqual(vip["name"], "VIP Lounge")
                self.assertEqual(vip["blinds"], "$50/$100")
                self.assertEqual(vip["max_seats"], 8)
                self.assertEqual(vip["default_buy_in"], 10000)

                # Sit in at VIP Lounge, then delete it and verify chips return to wallet
                ws.send_json(
                    {"type": "SIT_IN", "table_id": created_id, "buy_in": 5000}
                )
                ws.send_json({"type": "DELETE_TABLE", "table_id": created_id})

                deleted_ok = False
                final_sync = None
                for _ in range(100):
                    msg = ws.receive_json()
                    if msg["type"] == "ROOM_SYNC":
                        final_sync = msg
                    elif msg["type"] == "TABLE_DELETED" and msg["table_id"] == created_id:
                        deleted_ok = True
                        break

                self.assertTrue(deleted_ok)
                self.assertIsNotNone(final_sync)
                self.assertEqual(len(final_sync["room"]["tables"]), 3)
                self.assertEqual(final_sync["room"]["bankroll"]["balance"], 20000)

    def test_atomic_persistence_restart_resume_and_human_pause(self):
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
                custom = room1.create_table(
                    name="Saved VIP", small_blind=25, max_seats=4
                )
                await room1.get_table("main").sit_in(buy_in=2000)

                # Wait until human is dealt into a hand at main (or at least seated)
                for _ in range(60):
                    main_lt = room1.get_table("main")
                    if main_lt.human_seated and main_lt.table.current_hand is not None:
                        break
                    await asyncio.sleep(0.05)

                saved_hand_id = room1.get_table("main").table.current_hand.id
                saved_wallet = room1.bankroll.balance
                saved_turbo_hand_num = room1.get_table("turbo").table.hand_number

                # Simulate server shutdown
                await room1.close()

                # Verify atomic state file and JSONL event log exist and are valid
                self.assertTrue(store1.state_path.exists())
                self.assertTrue(store1.events_log_path.exists())
                lines = store1.events_log_path.read_text(encoding="utf-8").strip().splitlines()
                self.assertGreater(len(lines), 0)
                json.loads(lines[-1])  # valid JSONL

                # Simulate server restart into a fresh PokerRoom with same StateStore
                store2 = StateStore(tmp_path)
                room2 = PokerRoom(
                    bot_delay=None,
                    turn_timeout=60.0,
                    between_hand_delay=0.03,
                    starting_balance=15000,
                    state_store=store2,
                )
                room2.start()

                # Custom table and wallet restored identically
                self.assertIn(custom.id, room2.tables)
                self.assertEqual(room2.tables[custom.id].name, "Saved VIP")
                self.assertEqual(room2.bankroll.balance, saved_wallet)

                # Main table (has human) MUST be paused until human returns
                main2 = room2.get_table("main")
                self.assertTrue(main2.paused)
                self.assertEqual(main2.table.current_hand.id, saved_hand_id)

                # Bot-only turbo table is NOT paused and keeps playing autonomously
                turbo2 = room2.get_table("turbo")
                self.assertFalse(turbo2.paused)
                await asyncio.sleep(0.25)
                self.assertTrue(main2.paused)
                self.assertEqual(main2.table.current_hand.id, saved_hand_id)
                self.assertGreaterEqual(turbo2.table.hand_number, saved_turbo_hand_num)

                # Human reconnects -> main table unpauses cleanly
                await room2.on_player_connected()
                self.assertFalse(main2.paused)

                await room2.close()

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main(verbosity=2)
