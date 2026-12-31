import asyncio
import unittest

from fastapi.testclient import TestClient

from poker.web.room import PokerRoom
from poker.web.server import create_app


class TestMultiTableWebRoom(unittest.TestCase):
    def test_static_and_room_api_routes(self):
        app = create_app(
            bot_delay=None,
            between_hand_delay=0.05,
            auto_start=False,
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
