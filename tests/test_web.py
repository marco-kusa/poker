import unittest

from fastapi.testclient import TestClient

from poker.web.server import create_app


class TestWebServer(unittest.TestCase):
    def setUp(self):
        self.app = create_app(bot_delay=None, persist=False)
        self.client = TestClient(self.app)

    def test_static_and_index_routes(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Texas Hold'em", r.text)

        for path in (
            "/static/styles.css",
            "/static/app.js",
            "/static/cards.js",
            "/static/assets/table.svg",
            "/static/assets/card-back.svg",
            "/static/assets/dealer.svg",
            "/static/assets/chip.svg",
        ):
            res = self.client.get(path)
            self.assertEqual(res.status_code, 200, f"Failed to load {path}")

    def test_api_state(self):
        res = self.client.get("/api/state")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["viewer"], "Player0")
        self.assertEqual(data["state"]["status"], "idle")

    def test_websocket_full_hand_fog_of_war_and_reset(self):
        with self.client.websocket_connect("/ws") as ws:
            sync = ws.receive_json()
            self.assertEqual(sync["type"], "STATE_SYNC")
            self.assertEqual(sync["viewer"], "Player0")

            # Start a hand
            ws.send_json({"type": "START_HAND"})

            # Consume events until Player0's turn or hand finishes
            latest_state = None
            for _ in range(100):
                msg = ws.receive_json()
                self.assertEqual(msg["type"], "EVENT")
                latest_state = msg["state"]
                hand = latest_state["hand"]
                if hand["phase"] == "WAITING_FOR_ACTION":
                    # Verify fog of war during active hand
                    for p in hand["players"]:
                        if p["name"] == "Player0":
                            self.assertEqual(len(p["cards"]), 2)
                        else:
                            self.assertIsNone(p["cards"])
                    if (
                        msg["event"]["type"] == "TURN_STARTED"
                        and msg["event"]["player"] == "Player0"
                    ):
                        break
                elif msg["event"]["type"] == "SESSION_UPDATED":
                    break

            self.assertIsNotNone(latest_state)
            hand = latest_state["hand"]

            if hand["phase"] == "WAITING_FOR_ACTION":
                # Verify turn_timer metadata is exposed for the active player
                self.assertIsNotNone(latest_state["turn_timer"])
                self.assertEqual(latest_state["turn_timer"]["player"], "Player0")
                self.assertEqual(latest_state["turn_timer"]["duration"], 60.0)
                self.assertGreater(latest_state["turn_timer"]["remaining"], 0.0)

                # Test validation error handling over WS
                ws.send_json({"type": "ACTION", "action": "Raise", "amount": 999999})
                err = ws.receive_json()
                self.assertEqual(err["type"], "ERROR")

                # Fold to let bots finish the hand
                ws.send_json({"type": "ACTION", "action": "Fold"})
                for _ in range(100):
                    msg = ws.receive_json()
                    if msg["type"] == "EVENT" and msg["event"]["type"] == "SESSION_UPDATED":
                        latest_state = msg["state"]
                        break

            self.assertIn(latest_state["status"], ("between_hands", "session_over"))
            self.assertEqual(latest_state["hand_number"], 1)

            # Reset session
            ws.send_json({"type": "NEW_SESSION"})
            reset_msg = ws.receive_json()
            self.assertEqual(reset_msg["type"], "STATE_SYNC")
            self.assertEqual(reset_msg["state"]["hand_number"], 0)
            self.assertEqual(reset_msg["state"]["status"], "idle")


if __name__ == "__main__":
    unittest.main(verbosity=2)
