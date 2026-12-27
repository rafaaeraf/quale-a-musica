import unittest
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
