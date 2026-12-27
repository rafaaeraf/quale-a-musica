import unittest
import xml.etree.ElementTree as ET
from unittest.mock import patch

from fastapi.testclient import TestClient

import quale_a_musica.app as app_module
from quale_a_musica.app import ConnectionManager
from quale_a_musica.game import GameLobby


class GameApiTests(unittest.TestCase):
    def setUp(self):
        app_module.lobby = GameLobby()
        app_module.connections = ConnectionManager()
        self.client = TestClient(
            app_module.app,
            client=("127.0.0.1", 12345),
        )

    def test_serves_notebook_and_player_pages(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/play").status_code, 200)
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})

    def test_player_join_and_duplicate_name_rejection(self):
        first = self.client.post("/api/players", json={"name": "Rafa"})
        duplicate = self.client.post("/api/players", json={"name": "rafa"})

        self.assertEqual(first.status_code, 201)
        self.assertEqual(duplicate.status_code, 409)
        state = self.client.get("/api/state").json()
        self.assertEqual([player["name"] for player in state["players"]], ["Rafa"])
        self.assertEqual(
            self.client.get("/api/players/{}".format(first.json()["id"])).status_code,
            200,
        )

    def test_old_player_session_returns_not_found(self):
        response = self.client.get("/api/players/old-session")

        self.assertEqual(response.status_code, 404)

    def test_host_can_change_song_count(self):
        response = self.client.put(
            "/api/settings",
            json={"songs_per_player": 7},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["songs_per_player"], 7)

    def test_remote_player_cannot_change_host_settings(self):
        remote_client = TestClient(
            app_module.app,
            client=("192.168.1.50", 12345),
        )

        response = remote_client.put(
            "/api/settings",
            json={"songs_per_player": 7},
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(app_module.lobby.songs_per_player, 5)

    def test_phone_urls_only_include_private_network_addresses(self):
        addresses = [
            (None, None, None, None, ("192.168.1.10", 0)),
            (None, None, None, None, ("54.232.189.113", 0)),
            (None, None, None, None, ("127.0.0.1", 0)),
        ]
        with patch("quale_a_musica.app.socket.getaddrinfo", return_value=addresses):
            state = self.client.get("/api/state").json()

        self.assertEqual(
            state["phone_urls"],
            ["http://192.168.1.10:8000/play"],
        )

    def test_qr_endpoint_returns_svg_for_phone_join_url(self):
        with patch(
            "quale_a_musica.app.local_ipv4_addresses",
            return_value=["192.168.1.10"],
        ):
            response = self.client.get("/api/qr.svg")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["content-type"].startswith("image/svg+xml"))
        self.assertTrue(ET.fromstring(response.content).tag.endswith("svg"))

    def test_qr_endpoint_reports_missing_private_address(self):
        with patch("quale_a_musica.app.local_ipv4_addresses", return_value=[]):
            response = self.client.get("/api/qr.svg")

        self.assertEqual(response.status_code, 503)

    def test_player_song_submission_updates_shared_progress(self):
        first = self.client.post("/api/players", json={"name": "Rafa"}).json()
        second = self.client.post("/api/players", json={"name": "Bia"}).json()
        self.client.put("/api/settings", json={"songs_per_player": 1})
        link = "https://open.spotify.com/track/4iV5W9uYEdYUVa79Axb7Rh"

        first_submit = self.client.post(
            "/api/players/{}/songs".format(first["id"]),
            json={"link": link},
        )
        second_submit = self.client.post(
            "/api/players/{}/songs".format(second["id"]),
            json={"link": link},
        )
        state = self.client.get("/api/state").json()

        self.assertEqual(first_submit.status_code, 201)
        self.assertEqual(second_submit.status_code, 201)
        self.assertTrue(state["can_start"])
        self.assertEqual(
            [player["songs_submitted"] for player in state["players"]],
            [1, 1],
        )

    def test_invalid_song_link_is_rejected(self):
        player = self.client.post("/api/players", json={"name": "Rafa"}).json()

        response = self.client.post(
            "/api/players/{}/songs".format(player["id"]),
            json={"link": "https://example.com/song"},
        )

        self.assertEqual(response.status_code, 422)

    def test_remote_player_cannot_start_game(self):
        remote_client = TestClient(
            app_module.app,
            client=("192.168.1.50", 12345),
        )

        response = remote_client.post("/api/start")

        self.assertEqual(response.status_code, 403)

    def test_notebook_can_start_when_all_players_submitted(self):
        first = self.client.post("/api/players", json={"name": "Rafa"}).json()
        second = self.client.post("/api/players", json={"name": "Bia"}).json()
        self.client.put("/api/settings", json={"songs_per_player": 1})
        link = "spotify:track:4iV5W9uYEdYUVa79Axb7Rh"
        self.client.post("/api/players/{}/songs".format(first["id"]), json={"link": link})
        self.client.post("/api/players/{}/songs".format(second["id"]), json={"link": link})

        response = self.client.post("/api/start")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["phase"], "playing")
        self.assertEqual(
            self.client.get("/api/state").json()["current_leader_id"],
            response.json()["first_leader_id"],
        )

    def test_websocket_broadcasts_join_and_connection_state(self):
        with TestClient(app_module.app) as client:
            with client.websocket_connect("/ws") as host_socket:
                host_socket.receive_json()
                joined = client.post("/api/players", json={"name": "Rafa"}).json()
                after_join = host_socket.receive_json()
                self.assertEqual(after_join["players"][0]["name"], "Rafa")
                self.assertFalse(after_join["players"][0]["connected"])

                with client.websocket_connect(
                    "/ws?player_id={}".format(joined["id"])
                ) as player_socket:
                    player_state = player_socket.receive_json()
                    host_state = host_socket.receive_json()
                    self.assertTrue(player_state["players"][0]["connected"])
                    self.assertTrue(host_state["players"][0]["connected"])

                after_disconnect = host_socket.receive_json()
                self.assertFalse(after_disconnect["players"][0]["connected"])


if __name__ == "__main__":
    unittest.main()
