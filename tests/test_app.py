import asyncio
import logging
import os
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import quale_a_musica.app as app_module
from quale_a_musica.app import (
    ConnectionManager,
    OAuthCallbackAccessLogFilter,
    server_log_config,
)
from quale_a_musica.game import GameLobby
from quale_a_musica.spotify_playback import SpotifyPlayback


class GameApiTests(unittest.TestCase):
    def setUp(self):
        app_module.lobby = GameLobby()
        app_module.connections = ConnectionManager()
        app_module.spotify = SpotifyPlayback("test-client")
        app_module.selected_device_id = ""
        self.client = TestClient(
            app_module.app,
            client=("127.0.0.1", 12345),
        )

    def test_serves_computer_and_player_pages(self):
        host_page = self.client.get("/")
        self.assertEqual(host_page.status_code, 200)
        self.assertIn("<h1>Qualé a Música? 🎵</h1>", host_page.text)
        self.assertNotIn("v0.2.0", host_page.text)
        self.assertIn('id="playersTable"', host_page.text)
        self.assertIn('target="_blank" rel="noopener noreferrer"', host_page.text)
        self.assertIn('href="/spotify/help"', host_page.text)
        self.assertIn('id="confirmSetup"', host_page.text)
        self.assertIn('id="confirmSetup" type="button" disabled', host_page.text)
        self.assertNotIn('id="saveSettings"', host_page.text)
        self.assertNotIn(
            "No modo aleatório, a música começa em um ponto aleatório da primeira metade.",
            host_page.text,
        )
        self.assertNotIn("<fieldset>", host_page.text)
        self.assertIn('<h3 class="settings-title">Pontuação por rodada</h3>', host_page.text)
        self.assertIn(
            ".points-grid label { margin: 0 0 .25rem; font-weight: 400; }",
            host_page.text,
        )
        self.assertIn(
            ".points-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr));",
            host_page.text,
        )
        self.assertIn("&& state.spotify_authorized", host_page.text)
        self.assertIn("&& state.spotify_device_selected", host_page.text)
        self.assertIn('id="playbackStart"', host_page.text)
        self.assertIn("if (!settingsDirty || !settingsEditable)", host_page.text)
        self.assertIn('value="beginning">Início da música', host_page.text)
        self.assertIn('value="random">Aleatório na primeira metade', host_page.text)
        self.assertIn('id="newGame"', host_page.text)
        self.assertLess(host_page.text.index('id="phoneQr"'), host_page.text.index('id="spotifyClientId"'))
        self.assertNotIn("Configuração da sala. Cada jogador entra pelo próprio celular.", host_page.text)
        self.assertNotIn("O Client ID fica salvo somente neste computador", host_page.text)
        self.assertNotIn("A lista e o QR code atualizam automaticamente.", host_page.text)
        self.assertNotIn("Quando uma pessoa acerta ambos", host_page.text)
        self.assertIn('id="phoneUrls"></div>', host_page.text)
        self.assertIn('id="pointsArtist"', host_page.text)
        self.assertIn("spotifyClientId", host_page.text)
        self.assertIn('String(device.type || "").toLowerCase()', host_page.text)
        self.assertIn('$("saveSpotifyDevice").disabled = true;', host_page.text)
        self.assertIn("Dispositivos: ${devices}", host_page.text)
        self.assertIn('font-weight: 700;', host_page.text)
        help_page = self.client.get("/spotify/help")
        self.assertEqual(help_page.status_code, 200)
        self.assertIn("http://127.0.0.1:8000/spotify/callback", help_page.text)
        self.assertIn("Client ID", help_page.text)
        self.assertIn("Client Secret", help_page.text)
        player_page = self.client.get("/play")
        self.assertEqual(player_page.status_code, 200)
        self.assertIn(
            '<h1 id="pageTitle">Qualé a Música? 🎵</h1>',
            player_page.text,
        )
        self.assertNotIn("v0.2.0", player_page.text)
        self.assertIn('id="playersTable"', player_page.text)
        self.assertIn('id="submittedSongs"', player_page.text)
        self.assertIn('id="setupStatus"', player_page.text)
        self.assertIn("const canSubmitSong =", player_page.text)
        self.assertIn("&& state.setup_confirmed", player_page.text)
        self.assertIn("id=\"leaderInstructions\"", player_page.text)
        self.assertIn(
            "Qualé a Música? 🎵 - Rodada ${state.round_number}/${state.total_rounds}",
            player_page.text,
        )
        self.assertIn('"Pensando"', player_page.text)
        self.assertIn("function removeSubmittedSong", player_page.text)
        self.assertIn("Quem acertou o artista?", player_page.text)
        self.assertNotIn("Sua música", player_page.text)
        self.assertNotIn("Você é o líder desta rodada. Estado:", player_page.text)
        self.assertNotIn("Selecione quem acertou cada resposta.", player_page.text)
        self.assertNotIn("Líder desta rodada:", player_page.text)
        self.assertIn("Retomar música", player_page.text)
        self.assertIn('$("finishRound").disabled = roundActionPending', player_page.text)
        self.assertIn('id="guessButton"', player_page.text)
        self.assertIn('id="withdrawButton"', player_page.text)
        self.assertIn('id="playerInstructions"', player_page.text)
        self.assertIn("Aperte “Quero palpitar” quando souber", player_page.text)
        self.assertIn("“Desistir”;", player_page.text)
        self.assertIn("o líder continua responsável por encerrá-la.", player_page.text)
        self.assertIn('id="scoringForm"', player_page.text)
        self.assertLess(
            player_page.text.index('id="roundPanel"'),
            player_page.text.index('id="playersTable"'),
        )
        self.assertLess(
            player_page.text.index('id="scoringSection"'),
            player_page.text.index('id="playersTable"'),
        )
        self.assertNotIn("<h2>Jogadores</h2>", player_page.text)
        self.assertNotIn(
            "A sala atualiza automaticamente para todos os jogadores.",
            player_page.text,
        )
        self.assertIn('|| state.round_status !== "playing"', player_page.text)
        self.assertIn('Aguardando o Spotify iniciar a música...', player_page.text)
        self.assertIn("PLAYBACK_START_GRACE_MS", player_page.text)
        self.assertNotIn('id="guessQueue"', player_page.text)
        self.assertNotIn('id="scoreboard"', player_page.text)
        self.assertNotIn('id="lastRoundSummary"', player_page.text)
        self.assertIn(
            "#leaderTrack { margin: .5rem 0; font-size: 1.05rem; font-weight: 600; }",
            player_page.text,
        )
        self.assertIn(
            '$("startRound").hidden = state.round_status === "finished";',
            player_page.text,
        )
        self.assertIn('id="finalResults"', player_page.text)
        self.assertIn('localStorage.removeItem("qualemusica.playerId")', player_page.text)
        self.assertIn('id="endGame"', host_page.text)
        self.assertIn('id="newGame"', host_page.text)
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})
        self.assertEqual(self.client.get("/favicon.ico").status_code, 204)

    def test_oauth_callback_access_log_redacts_query_parameters(self):
        record = logging.LogRecord(
            name="uvicorn.access",
            level=logging.INFO,
            pathname="",
            lineno=0,
            msg='%s - "%s %s HTTP/%s" %d',
            args=("127.0.0.1", "GET", "/spotify/callback?code=private&state=secret", "1.1", 200),
            exc_info=None,
        )

        OAuthCallbackAccessLogFilter().filter(record)

        self.assertEqual(record.args[2], "/spotify/callback")
        self.assertNotIn("private", str(record.args))
        self.assertNotIn("secret", str(record.args))

    def test_main_installs_oauth_callback_access_log_filter(self):
        access_logger = logging.getLogger("uvicorn.access")
        original_filters = access_logger.filters[:]
        try:
            with (
                patch.object(app_module, "local_ipv4_addresses", return_value=[]),
                patch.object(app_module.uvicorn, "Config") as config,
                patch.object(app_module.uvicorn, "Server") as server,
                patch("builtins.print"),
                patch.object(logging.getLogger("uvicorn.error"), "warning") as warning,
            ):
                app_module.main()

            server.assert_called_once_with(config.return_value)
            warning.assert_called_once()
            self.assertTrue(
                any(
                    isinstance(item, OAuthCallbackAccessLogFilter)
                    for item in access_logger.filters
                )
            )
            self.assertEqual(
                config.call_args.kwargs["log_config"]["handlers"]["file"]["filename"],
                str(Path.cwd() / app_module.LOG_FILE_NAME),
            )
        finally:
            access_logger.filters[:] = original_filters

    def test_server_log_configuration_uses_only_a_file_handler(self):
        config = server_log_config(Path("session.log"))

        self.assertEqual(config["handlers"]["file"]["class"], "logging.FileHandler")
        self.assertEqual(config["handlers"]["file"]["filename"], "session.log")
        self.assertEqual(config["handlers"]["file"]["mode"], "w")
        self.assertEqual(config["root"]["handlers"], ["file"])
        self.assertEqual(config["loggers"]["uvicorn.access"]["handlers"], ["file"])

    def test_broadcast_removes_disconnected_socket_and_continues(self):
        disconnected_socket = AsyncMock()
        disconnected_socket.send_json.side_effect = WebSocketDisconnect(code=1006)
        connected_socket = AsyncMock()
        app_module.connections.connections = {
            disconnected_socket: None,
            connected_socket: None,
        }

        asyncio.run(app_module.connections.broadcast())

        self.assertNotIn(disconnected_socket, app_module.connections.connections)
        connected_socket.send_json.assert_awaited_once()

    def test_uvicorn_writes_logs_to_file_without_console_output(self):
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "server.log"
            log_path.write_text("old log contents\n", encoding="utf-8")
            script = (
                "import logging; import sys; import uvicorn; "
                "from pathlib import Path; "
                "from quale_a_musica.app import app, server_log_config; "
                "uvicorn.Config(app, log_config=server_log_config(Path(sys.argv[1]))); "
                "logging.getLogger('uvicorn.access').info('request logged')"
            )
            result = subprocess.run(
                [sys.executable, "-c", script, str(log_path)],
                cwd=Path(__file__).resolve().parents[1],
                capture_output=True,
                text=True,
                check=True,
            )

            self.assertEqual(result.stdout, "")
            self.assertEqual(result.stderr, "")
            log_contents = log_path.read_text(encoding="utf-8")
            self.assertNotIn("old log contents", log_contents)
            self.assertIn("request logged", log_contents)

    def test_player_join_and_duplicate_name_rejection(self):
        first = self.client.post("/api/players", json={"name": "Rafa"})
        duplicate = self.client.post("/api/players", json={"name": "rafa"})

        self.assertEqual(first.status_code, 201)
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(
            duplicate.json()["detail"]["code"],
            "player_name_exists",
        )
        self.assertEqual(
            self.client.post(
                "/api/players/rejoin",
                json={"name": " RAFA "},
            ).json()["id"],
            first.json()["id"],
        )
        state = self.client.get("/api/state").json()
        self.assertEqual([player["name"] for player in state["players"]], ["Rafa"])
        self.assertEqual(
            self.client.get("/api/players/{}".format(first.json()["id"])).status_code,
            200,
        )

    def test_player_can_rejoin_the_same_identity_after_game_starts(self):
        self._start_one_song_game()
        player_id = self.player_ids[0]
        app_module.lobby.players[player_id].score = 7

        duplicate = self.client.post("/api/players", json={"name": "Rafa"})
        rejoined = self.client.post(
            "/api/players/rejoin",
            json={"name": "Rafa"},
        )

        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(rejoined.status_code, 200)
        self.assertEqual(rejoined.json()["id"], player_id)
        self.assertEqual(
            next(
                player["score"]
                for player in self.client.get("/api/state").json()["players"]
                if player["id"] == player_id
            ),
            7,
        )

    def test_old_player_session_returns_not_found(self):
        response = self.client.get("/api/players/old-session")

        self.assertEqual(response.status_code, 404)

    def test_host_can_change_song_count(self):
        response = self.client.put(
            "/api/settings",
            json={
                "songs_per_player": 7,
                "points_artist": 2,
                "points_title": 4,
                "points_both": 7,
                "playback_start": "random",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["songs_per_player"], 7)
        self.assertEqual(response.json()["playback_start"], "random")
        self.assertEqual(
            (
                response.json()["points_artist"],
                response.json()["points_title"],
                response.json()["points_both"],
            ),
            (2, 4, 7),
        )

    def test_host_settings_reject_negative_scoring_points(self):
        response = self.client.put(
            "/api/settings",
            json={"songs_per_player": 5, "points_artist": -1},
        )

        self.assertEqual(response.status_code, 422)

    def test_host_settings_reject_unknown_playback_start(self):
        response = self.client.put(
            "/api/settings",
            json={"songs_per_player": 5, "playback_start": "middle"},
        )

        self.assertEqual(response.status_code, 422)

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

    def test_host_can_delete_player_and_skip_their_current_song(self):
        app_module.lobby.set_songs_per_player(1)
        app_module.lobby.confirm_setup()
        players = [
            app_module.lobby.add_player(name)
            for name in ("Rafa", "Bia", "Kai")
        ]
        for player in players:
            app_module.lobby.submit_song(
                player.id,
                "spotify:track:4iV5W9uYEdYUVa79Axb7Rh",
            )
        with patch("quale_a_musica.game.random.shuffle", side_effect=lambda items: None):
            app_module.lobby.start_game()

        response = self.client.delete("/api/players/{}".format(players[0].id))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["removed_player"], "Rafa")
        self.assertEqual(response.json()["current_leader_id"], players[1].id)
        self.assertEqual(
            [player["id"] for player in response.json()["players"]],
            [players[1].id, players[2].id],
        )
        self.assertEqual(len(app_module.lobby.playlist), 2)
        self.assertEqual(response.json()["round_status"], "waiting")

    def test_remote_player_cannot_delete_a_player(self):
        player = self.client.post("/api/players", json={"name": "Rafa"}).json()
        remote_client = TestClient(
            app_module.app,
            client=("192.168.1.50", 12345),
        )

        response = remote_client.delete("/api/players/{}".format(player["id"]))

        self.assertEqual(response.status_code, 403)
        self.assertIn(player["id"], app_module.lobby.players)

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
        self.assertEqual(self._confirm_setup().status_code, 200)
        app_module.spotify.tokens = {
            "access_token": "test-token",
            "expires_at": 9999999999,
        }
        link = "https://open.spotify.com/track/4iV5W9uYEdYUVa79Axb7Rh"

        with patch.object(
            app_module.spotify,
            "track_details",
            return_value={"artist": "Artist A", "title": "Song A"},
        ):
            first_submit = self.client.post(
                "/api/players/{}/songs".format(first["id"]),
                json={"link": link},
            )
            second_submit = self.client.post(
                "/api/players/{}/songs".format(second["id"]),
                json={"link": link},
            )
        state = self.client.get("/api/state").json()
        own_songs = self.client.get(
            "/api/players/{}/songs".format(first["id"])
        ).json()

        self.assertEqual(first_submit.status_code, 201)
        self.assertEqual(second_submit.status_code, 201)
        self.assertEqual(
            first_submit.json()["songs"][0],
            {
                "id": own_songs["songs"][0]["id"],
                "artist": "Artist A",
                "title": "Song A",
            },
        )
        self.assertNotIn("songs", state["players"][0])
        self.assertEqual(own_songs["songs"][0]["artist"], "Artist A")
        self.assertTrue(state["can_start"])
        self.assertEqual(
            [player["songs_submitted"] for player in state["players"]],
            [1, 1],
        )

    def test_player_can_search_spotify_tracks_without_submitting_them(self):
        player = self.client.post("/api/players", json={"name": "Rafa"}).json()
        self.assertEqual(self._confirm_setup().status_code, 200)
        matches = [
            {
                "uri": "spotify:track:track-id",
                "title": "Song title",
                "artist": "Artist A",
                "album": "Album name",
            }
        ]

        with patch.object(
            app_module.spotify,
            "search_tracks",
            return_value=matches,
        ) as search_tracks:
            response = self.client.get(
                "/api/players/{}/songs/search".format(player["id"]),
                params={"q": "Song title"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"results": matches})
        search_tracks.assert_called_once_with("Song title")
        self.assertEqual(app_module.lobby.players[player["id"]].songs_submitted, 0)

    def test_player_song_search_is_blocked_until_host_confirms_setup(self):
        player = self.client.post("/api/players", json={"name": "Rafa"}).json()

        response = self.client.get(
            "/api/players/{}/songs/search".format(player["id"]),
            params={"q": "Song title"},
        )

        self.assertEqual(response.status_code, 409)
        self.assertIn("não confirmou", response.json()["detail"])

    def test_player_song_search_requires_spotify_connection(self):
        app_module.lobby.confirm_setup()
        player = self.client.post("/api/players", json={"name": "Rafa"}).json()

        response = self.client.get(
            "/api/players/{}/songs/search".format(player["id"]),
            params={"q": "Song title"},
        )

        self.assertEqual(response.status_code, 409)
        self.assertIn("Conecte o Spotify", response.json()["detail"])

    def test_song_submission_requires_spotify_metadata_and_rolls_back_on_failure(self):
        self.assertEqual(self._confirm_setup().status_code, 200)
        player = self.client.post("/api/players", json={"name": "Rafa"}).json()
        app_module.spotify.tokens = {
            "access_token": "test-token",
            "expires_at": 9999999999,
        }

        with patch.object(
            app_module.spotify,
            "track_details",
            side_effect=RuntimeError("Spotify indisponível"),
        ):
            response = self.client.post(
                "/api/players/{}/songs".format(player["id"]),
                json={"link": "spotify:track:4iV5W9uYEdYUVa79Axb7Rh"},
            )

        self.assertEqual(response.status_code, 502)
        self.assertIn("Spotify indisponível", response.json()["detail"])
        self.assertEqual(
            self.client.get("/api/players/{}/songs".format(player["id"])).json(),
            {"songs_submitted": 0, "songs": []},
        )

    def test_player_song_submission_requires_spotify_connection(self):
        app_module.lobby.confirm_setup()
        player = self.client.post("/api/players", json={"name": "Rafa"}).json()

        response = self.client.post(
            "/api/players/{}/songs".format(player["id"]),
            json={"link": "spotify:track:4iV5W9uYEdYUVa79Axb7Rh"},
        )

        self.assertEqual(response.status_code, 409)
        self.assertIn("Conecte o Spotify", response.json()["detail"])
        self.assertEqual(app_module.lobby.players[player["id"]].songs_submitted, 0)

    def test_player_song_submission_is_blocked_until_host_confirms_setup(self):
        player = self.client.post("/api/players", json={"name": "Rafa"}).json()

        response = self.client.post(
            "/api/players/{}/songs".format(player["id"]),
            json={"link": "spotify:track:4iV5W9uYEdYUVa79Axb7Rh"},
        )

        self.assertEqual(response.status_code, 409)
        self.assertIn("não confirmou", response.json()["detail"])
        self.assertEqual(app_module.lobby.players[player["id"]].songs_submitted, 0)

    def test_player_can_remove_song_before_game_starts(self):
        self.assertEqual(self._confirm_setup().status_code, 200)
        player = self.client.post("/api/players", json={"name": "Rafa"}).json()
        app_module.spotify.tokens = {
            "access_token": "test-token",
            "expires_at": 9999999999,
        }
        with patch.object(
            app_module.spotify,
            "track_details",
            return_value={"artist": "Artist A", "title": "Song A"},
        ):
            submitted = self.client.post(
                "/api/players/{}/songs".format(player["id"]),
                json={"link": "spotify:track:4iV5W9uYEdYUVa79Axb7Rh"},
            )

        response = self.client.delete(
            "/api/players/{}/songs/{}".format(
                player["id"],
                submitted.json()["songs"][0]["id"],
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"songs_submitted": 0, "songs": []})

    def test_player_cannot_remove_song_after_game_starts(self):
        self._start_one_song_game()
        player_id = self.player_ids[0]
        song_id = app_module.lobby.players[player_id].songs[0].id

        response = self.client.delete(
            "/api/players/{}/songs/{}".format(player_id, song_id)
        )

        self.assertEqual(response.status_code, 409)

    def test_invalid_song_link_is_rejected(self):
        self.assertEqual(self._confirm_setup().status_code, 200)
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

    def test_remote_player_cannot_end_or_restart_game(self):
        remote_client = TestClient(
            app_module.app,
            client=("192.168.1.50", 12345),
        )

        end_response = remote_client.post("/api/end")
        new_game_response = remote_client.post("/api/new-game")

        self.assertEqual(end_response.status_code, 403)
        self.assertEqual(new_game_response.status_code, 403)

    def test_remote_player_cannot_confirm_setup(self):
        remote_client = TestClient(
            app_module.app,
            client=("192.168.1.50", 12345),
        )

        response = remote_client.post("/api/setup/confirm")

        self.assertEqual(response.status_code, 403)

    def test_setup_confirmation_checks_spotify_and_selected_device(self):
        no_account = self.client.post("/api/setup/confirm")
        self.assertEqual(no_account.status_code, 409)

        app_module.spotify.tokens = {
            "access_token": "test-token",
            "expires_at": 9999999999,
        }
        no_device = self.client.post("/api/setup/confirm")
        self.assertEqual(no_device.status_code, 409)

        app_module.selected_device_id = "computer-device"
        with patch.object(app_module.spotify, "devices", return_value=[]):
            unavailable_device = self.client.post("/api/setup/confirm")
        self.assertEqual(unavailable_device.status_code, 409)
        self.assertFalse(app_module.lobby.setup_confirmed)

        with patch.object(
            app_module.spotify,
            "devices",
            return_value=[{
                "id": "computer-device",
                "type": "Computer",
                "is_restricted": False,
            }],
        ):
            confirmed = self.client.post("/api/setup/confirm")

        self.assertEqual(confirmed.status_code, 200)
        self.assertTrue(confirmed.json()["setup_confirmed"])
        self.assertTrue(app_module.lobby.setup_confirmed)

    def test_changing_game_rules_requires_setup_confirmation_again(self):
        self.assertEqual(self._confirm_setup().status_code, 200)

        response = self.client.put(
            "/api/settings",
            json={"songs_per_player": 5, "points_artist": 2},
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["setup_confirmed"])

    def test_computer_can_start_when_all_players_submitted(self):
        first = self.client.post("/api/players", json={"name": "Rafa"}).json()
        second = self.client.post("/api/players", json={"name": "Bia"}).json()
        self.client.put("/api/settings", json={"songs_per_player": 1})
        self.assertEqual(self._confirm_setup().status_code, 200)
        link = "spotify:track:4iV5W9uYEdYUVa79Axb7Rh"
        app_module.spotify.tokens = {
            "access_token": "test-token",
            "expires_at": 9999999999,
        }
        with patch.object(
            app_module.spotify,
            "track_details",
            return_value={"artist": "Artist A", "title": "Song A"},
        ):
            self.client.post("/api/players/{}/songs".format(first["id"]), json={"link": link})
            self.client.post("/api/players/{}/songs".format(second["id"]), json={"link": link})

        response = self.client.post("/api/start")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["phase"], "playing")
        self.assertEqual(
            self.client.get("/api/state").json()["current_leader_id"],
            response.json()["first_leader_id"],
        )

    def test_host_can_end_game_only_while_waiting_between_rounds(self):
        leader_id = self._start_one_song_game()
        app_module.selected_device_id = "computer-device"
        with patch.object(app_module.spotify, "play"):
            self.client.post(
                "/api/players/{}/round/start".format(leader_id)
            )

        active_round_response = self.client.post("/api/end")
        self.assertEqual(active_round_response.status_code, 409)

        app_module.lobby.finish_round(leader_id)
        app_module.lobby.score_round(leader_id, None, None)
        app_module.lobby.advance_after_scoring()
        response = self.client.post("/api/end")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["phase"], "finished")
        self.assertEqual(response.json()["finish_reason"], "ended_early")
        self.assertEqual(response.json()["round_number"], 1)

    def test_new_game_resets_lobby_and_broadcasts_while_preserving_spotify(self):
        old_player_id = self._start_one_song_game()
        app_module.selected_device_id = "computer-device"
        app_module.spotify.tokens = {
            "access_token": "test-token",
            "expires_at": 9999999999,
        }
        spotify_before = app_module.spotify

        with self.client.websocket_connect(
            "/ws?player_id={}".format(old_player_id)
        ) as websocket:
            websocket.receive_json()
            response = self.client.post("/api/new-game")
            reset_state = websocket.receive_json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(reset_state["players"], [])
        self.assertEqual(response.json()["players"], [])
        self.assertEqual(response.json()["phase"], "collecting")
        self.assertFalse(response.json()["setup_confirmed"])
        self.assertEqual(response.json()["songs_per_player"], 5)
        self.assertEqual(
            (
                response.json()["points_artist"],
                response.json()["points_title"],
                response.json()["points_both"],
            ),
            (1, 1, 3),
        )
        self.assertEqual(app_module.selected_device_id, "computer-device")
        self.assertIs(app_module.spotify, spotify_before)
        self.assertEqual(
            self.client.get("/api/players/{}".format(old_player_id)).status_code,
            404,
        )

    def test_restart_during_active_round_pauses_spotify_and_clears_the_game(self):
        leader_id = self._start_one_song_game()
        with (
            patch.object(app_module.spotify, "play"),
            patch.object(app_module.spotify, "pause") as pause,
        ):
            start_response = self.client.post(
                "/api/players/{}/round/start".format(leader_id)
            )
            response = self.client.post("/api/new-game")

        self.assertEqual(start_response.status_code, 200)
        pause.assert_called_once_with("computer-device")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["players"], [])
        self.assertFalse(response.json()["setup_confirmed"])

    def test_restart_reports_spotify_pause_failure_but_resets_the_game(self):
        leader_id = self._start_one_song_game()
        with (
            patch.object(app_module.spotify, "play"),
            patch.object(
                app_module.spotify,
                "pause",
                side_effect=RuntimeError("Spotify indisponível"),
            ),
        ):
            self.client.post("/api/players/{}/round/start".format(leader_id))
            response = self.client.post("/api/new-game")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["players"], [])
        self.assertIn("Spotify indisponível", response.json()["restart_warning"])

    def test_only_round_leader_can_view_current_song_metadata(self):
        first_leader_id = self._start_one_song_game()
        other_player_id = next(
            player_id for player_id in self.player_ids if player_id != first_leader_id
        )
        with patch.object(
            app_module.spotify,
            "track_details",
            return_value={"title": "Song title", "artist": "Artist"},
        ):
            leader_response = self.client.get(
                "/api/players/{}/current-song".format(first_leader_id)
            )
            other_response = self.client.get(
                "/api/players/{}/current-song".format(other_player_id)
            )

        self.assertEqual(leader_response.status_code, 200)
        self.assertEqual(leader_response.json()["title"], "Song title")
        self.assertEqual(other_response.status_code, 403)

    def test_round_leader_starts_track_then_resumes_without_restarting(self):
        leader_id = self._start_one_song_game()
        app_module.selected_device_id = "computer-device"
        with (
            patch.object(app_module.spotify, "play") as play,
            patch.object(app_module.spotify, "resume") as resume,
        ):
            response = self.client.post(
                "/api/players/{}/round/start".format(leader_id)
            )
            resumed = self.client.post(
                "/api/players/{}/round/start".format(leader_id)
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(resumed.status_code, 200)
        self.assertEqual(response.json()["round_status"], "playing")
        play.assert_called_once_with(
            "spotify:track:4iV5W9uYEdYUVa79Axb7Rh",
            "computer-device",
        )
        resume.assert_called_once_with("computer-device")

    def test_round_leader_starts_random_track_once_and_resume_keeps_position(self):
        leader_id = self._start_one_song_game(playback_start="random")
        app_module.selected_device_id = "computer-device"
        with (
            patch.object(
                app_module.spotify,
                "random_start_position_ms",
                return_value=42000,
            ) as random_position,
            patch.object(app_module.spotify, "play_at_position") as play_at_position,
            patch.object(app_module.spotify, "resume") as resume,
        ):
            response = self.client.post(
                "/api/players/{}/round/start".format(leader_id)
            )
            resumed = self.client.post(
                "/api/players/{}/round/start".format(leader_id)
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(resumed.status_code, 200)
        random_position.assert_called_once_with(
            "spotify:track:4iV5W9uYEdYUVa79Axb7Rh"
        )
        play_at_position.assert_called_once_with(
            "spotify:track:4iV5W9uYEdYUVa79Axb7Rh",
            "computer-device",
            42000,
        )
        resume.assert_called_once_with("computer-device")

    def test_random_start_lookup_failure_does_not_start_round(self):
        leader_id = self._start_one_song_game(playback_start="random")
        app_module.selected_device_id = "computer-device"
        with (
            patch.object(
                app_module.spotify,
                "random_start_position_ms",
                side_effect=RuntimeError("Não foi possível obter a duração."),
            ),
            patch.object(app_module.spotify, "play_at_position") as play_at_position,
        ):
            response = self.client.post(
                "/api/players/{}/round/start".format(leader_id)
            )

        self.assertEqual(response.status_code, 502)
        self.assertEqual(app_module.lobby.round_status, "waiting")
        play_at_position.assert_not_called()

    def test_round_leader_can_check_playback_state(self):
        leader_id = self._start_one_song_game()
        app_module.selected_device_id = "computer-device"
        with patch.object(app_module.spotify, "play"):
            self.client.post("/api/players/{}/round/start".format(leader_id))
        with patch.object(app_module.spotify, "is_playing", return_value=True) as is_playing:
            response = self.client.get(
                "/api/players/{}/round/playback".format(leader_id)
            )
        other_player_id = next(
            player_id for player_id in self.player_ids if player_id != leader_id
        )
        forbidden = self.client.get(
            "/api/players/{}/round/playback".format(other_player_id)
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["is_playing"])
        is_playing.assert_called_once_with("computer-device")
        self.assertEqual(forbidden.status_code, 403)

    def test_guess_and_withdraw_actions_update_shared_round_state(self):
        leader_id = self._start_one_song_game()
        app_module.selected_device_id = "computer-device"
        other_player_id = next(
            player_id for player_id in self.player_ids if player_id != leader_id
        )
        with patch.object(app_module.spotify, "play"):
            self.client.post("/api/players/{}/round/start".format(leader_id))

        with patch.object(app_module.spotify, "is_playing", return_value=False):
            guessed = self.client.post(
                "/api/players/{}/round/guess".format(other_player_id)
            )
            withdrawn = self.client.post(
                "/api/players/{}/round/withdraw".format(other_player_id)
            )
            guessed_again = self.client.post(
                "/api/players/{}/round/guess".format(other_player_id)
            )
        leader_guess = self.client.post(
            "/api/players/{}/round/guess".format(leader_id)
        )

        self.assertEqual(guessed.status_code, 200)
        self.assertEqual(guessed.json()["guess_queue"], [other_player_id])
        self.assertEqual(withdrawn.status_code, 409)
        self.assertIn("não pode desistir", withdrawn.json()["detail"])
        self.assertEqual(guessed_again.status_code, 200)
        self.assertEqual(guessed_again.json()["guess_queue"], [other_player_id])
        self.assertEqual(guessed_again.json()["withdrawn_player_ids"], [])
        self.assertEqual(leader_guess.status_code, 403)

    def test_guess_before_music_starts_is_rejected_without_spotify_commands(self):
        leader_id = self._start_one_song_game()
        app_module.selected_device_id = "computer-device"
        other_player_id = next(
            player_id for player_id in self.player_ids if player_id != leader_id
        )
        with (
            patch.object(app_module.spotify, "is_playing") as is_playing,
            patch.object(app_module.spotify, "pause") as pause,
        ):
            response = self.client.post(
                "/api/players/{}/round/guess".format(other_player_id)
            )

        self.assertEqual(response.status_code, 409)
        self.assertIn("estado atual: waiting", response.json()["detail"])
        is_playing.assert_not_called()
        pause.assert_not_called()

    def test_guess_pauses_music_when_it_is_playing(self):
        leader_id = self._start_one_song_game()
        app_module.selected_device_id = "computer-device"
        other_player_id = next(
            player_id for player_id in self.player_ids if player_id != leader_id
        )
        with patch.object(app_module.spotify, "play"):
            self.client.post("/api/players/{}/round/start".format(leader_id))
        with (
            patch.object(app_module.spotify, "is_playing", return_value=True) as is_playing,
            patch.object(app_module.spotify, "pause") as pause,
        ):
            response = self.client.post(
                "/api/players/{}/round/guess".format(other_player_id)
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["guess_queue"], [other_player_id])
        is_playing.assert_called_once_with("computer-device")
        pause.assert_called_once_with("computer-device")

    def test_guess_and_finish_succeed_when_spotify_returns_non_json_success_body(self):
        leader_id = self._start_one_song_game()
        app_module.selected_device_id = "computer-device"
        other_player_id = next(
            player_id for player_id in self.player_ids if player_id != leader_id
        )
        with patch.object(app_module.spotify, "play"):
            self.client.post("/api/players/{}/round/start".format(leader_id))

        response_body = MagicMock()
        response_body.__enter__.return_value = response_body
        response_body.read.return_value = b"OK"
        response_body.status = 200
        with (
            patch.object(app_module.spotify, "is_playing", return_value=True),
            patch(
                "quale_a_musica.spotify_playback.urlopen",
                return_value=response_body,
            ),
        ):
            guess_response = self.client.post(
                "/api/players/{}/round/guess".format(other_player_id)
            )
            finish_response = self.client.post(
                "/api/players/{}/round/finish".format(leader_id)
            )

        self.assertEqual(guess_response.status_code, 200)
        self.assertEqual(finish_response.status_code, 200)
        self.assertEqual(finish_response.json()["round_status"], "finished")

    def test_guess_remains_registered_when_music_cannot_be_paused(self):
        leader_id = self._start_one_song_game()
        app_module.selected_device_id = "computer-device"
        other_player_id = next(
            player_id for player_id in self.player_ids if player_id != leader_id
        )
        with patch.object(app_module.spotify, "play"):
            self.client.post("/api/players/{}/round/start".format(leader_id))
        with patch.object(
            app_module.connections,
            "broadcast",
            new_callable=AsyncMock,
        ) as broadcast:
            def playback_status(device_id):
                self.assertEqual(broadcast.await_count, 1)
                self.assertEqual(
                    app_module.lobby.snapshot(set())["guess_queue"],
                    [other_player_id],
                )
                return True

            with (
                patch.object(
                    app_module.spotify,
                    "is_playing",
                    side_effect=playback_status,
                ),
                patch.object(
                    app_module.spotify,
                    "pause",
                    side_effect=RuntimeError("Spotify indisponível."),
                ),
            ):
                response = self.client.post(
                    "/api/players/{}/round/guess".format(other_player_id)
                )

        self.assertEqual(response.status_code, 502)
        self.assertIn("Palpite registrado", response.json()["detail"])
        broadcast.assert_awaited_once()
        self.assertEqual(
            app_module.lobby.snapshot(set())["guess_queue"],
            [other_player_id],
        )

    def test_spotify_playback_failure_does_not_start_round(self):
        leader_id = self._start_one_song_game()
        app_module.selected_device_id = "computer-device"
        with patch.object(
            app_module.spotify,
            "play",
            side_effect=RuntimeError("Spotify indisponível."),
        ):
            response = self.client.post(
                "/api/players/{}/round/start".format(leader_id)
            )

        self.assertEqual(response.status_code, 502)
        self.assertEqual(app_module.lobby.snapshot(set())["round_status"], "waiting")

    def test_round_can_be_skipped_if_playback_does_not_start(self):
        leader_id = self._start_one_song_game()
        with patch.object(app_module.spotify, "pause") as pause:
            response = self.client.post(
                "/api/players/{}/round/finish".format(leader_id)
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["round_status"], "finished")
        pause.assert_not_called()

    def test_scoring_advances_to_next_leader_and_finishes_after_last_song(self):
        leader_id = self._start_one_song_game()
        other_player_id = next(
            player_id for player_id in self.player_ids if player_id != leader_id
        )
        request = {
            "artist_player_id": other_player_id,
            "title_player_id": other_player_id,
        }
        not_finished = self.client.post(
            "/api/players/{}/round/score".format(leader_id),
            json=request,
        )
        unauthorized = self.client.post(
            "/api/players/{}/round/score".format(other_player_id),
            json=request,
        )
        self.client.post("/api/players/{}/round/finish".format(leader_id))
        leader_as_winner = self.client.post(
            "/api/players/{}/round/score".format(leader_id),
            json={"artist_player_id": leader_id, "title_player_id": None},
        )
        scored = self.client.post(
            "/api/players/{}/round/score".format(leader_id),
            json=request,
        )
        duplicate = self.client.post(
            "/api/players/{}/round/score".format(leader_id),
            json=request,
        )

        self.assertEqual(not_finished.status_code, 409)
        self.assertEqual(unauthorized.status_code, 403)
        self.assertEqual(leader_as_winner.status_code, 409)
        self.assertEqual(scored.status_code, 200)
        self.assertEqual(
            scored.json()["last_round_result"]["points_by_player"],
            {other_player_id: 3},
        )
        self.assertEqual(scored.json()["phase"], "playing")
        self.assertEqual(scored.json()["round_number"], 2)
        self.assertEqual(scored.json()["round_status"], "waiting")
        self.assertEqual(scored.json()["current_leader_id"], other_player_id)
        self.assertEqual(
            next(
                player["score"]
                for player in scored.json()["players"]
                if player["id"] == other_player_id
            ),
            3,
        )
        self.assertEqual(duplicate.status_code, 403)
        self.assertEqual(
            self.client.post(
                "/api/players/{}/round/finish".format(other_player_id)
            ).status_code,
            200,
        )
        final_response = self.client.post(
            "/api/players/{}/round/score".format(other_player_id),
            json={"artist_player_id": None, "title_player_id": None},
        )
        self.assertEqual(final_response.status_code, 200)
        self.assertEqual(final_response.json()["phase"], "finished")
        self.assertEqual(final_response.json()["current_leader_id"], None)
        self.assertEqual(final_response.json()["winner_ids"], [other_player_id])

    def test_finishing_active_round_pauses_spotify(self):
        leader_id = self._start_one_song_game()
        app_module.selected_device_id = "computer-device"
        with patch.object(app_module.spotify, "play"):
            self.client.post("/api/players/{}/round/start".format(leader_id))
        with (
            patch.object(app_module.spotify, "is_playing", return_value=True),
            patch.object(app_module.spotify, "pause") as pause,
        ):
            response = self.client.post(
                "/api/players/{}/round/finish".format(leader_id)
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["round_status"], "finished")
        pause.assert_called_once_with("computer-device")

    def test_finishing_paused_round_does_not_send_another_pause(self):
        leader_id = self._start_one_song_game()
        app_module.selected_device_id = "computer-device"
        with patch.object(app_module.spotify, "play"):
            self.client.post("/api/players/{}/round/start".format(leader_id))
        with (
            patch.object(app_module.spotify, "is_playing", return_value=False),
            patch.object(app_module.spotify, "pause") as pause,
        ):
            response = self.client.post(
                "/api/players/{}/round/finish".format(leader_id)
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["round_status"], "finished")
        pause.assert_not_called()

    def test_round_remains_active_if_spotify_cannot_pause(self):
        leader_id = self._start_one_song_game()
        app_module.selected_device_id = "computer-device"
        with patch.object(app_module.spotify, "play"):
            self.client.post("/api/players/{}/round/start".format(leader_id))
        with patch.object(
            app_module.spotify,
            "is_playing",
            return_value=True,
        ), patch.object(
            app_module.spotify,
            "pause",
            side_effect=RuntimeError("Spotify indisponível."),
        ):
            response = self.client.post(
                "/api/players/{}/round/finish".format(leader_id)
            )

        self.assertEqual(response.status_code, 502)
        self.assertEqual(app_module.lobby.snapshot(set())["round_status"], "playing")

    def test_finished_round_cannot_restart_music(self):
        leader_id = self._start_one_song_game()
        app_module.selected_device_id = "computer-device"
        with patch.object(app_module.spotify, "play"):
            self.client.post("/api/players/{}/round/start".format(leader_id))
        with patch.object(app_module.spotify, "pause"):
            with patch.object(app_module.spotify, "is_playing", return_value=False):
                self.client.post("/api/players/{}/round/finish".format(leader_id))
        with patch.object(app_module.spotify, "play") as play:
            response = self.client.post(
                "/api/players/{}/round/start".format(leader_id)
            )

        self.assertEqual(response.status_code, 409)
        play.assert_not_called()

    def test_remote_device_list_is_forbidden(self):
        remote_client = TestClient(
            app_module.app,
            client=("192.168.1.50", 12345),
        )

        response = remote_client.get("/api/spotify/devices")

        self.assertEqual(response.status_code, 403)

    def test_spotify_client_id_config_is_local_only(self):
        remote_client = TestClient(
            app_module.app,
            client=("192.168.1.50", 12345),
        )

        get_response = remote_client.get("/api/spotify/config")
        put_response = remote_client.put(
            "/api/spotify/config",
            json={"client_id": "untrusted"},
        )

        self.assertEqual(get_response.status_code, 403)
        self.assertEqual(put_response.status_code, 403)
        self.assertEqual(app_module.spotify.client_id, "test-client")

    def test_host_can_persist_and_reload_spotify_client_id(self):
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / ".spotify_client_id"
            with patch.object(app_module, "SPOTIFY_CLIENT_ID_PATH", config_path):
                response = self.client.put(
                    "/api/spotify/config",
                    json={"client_id": "  local-client-id  "},
                )
                restored = SpotifyPlayback(app_module.load_saved_spotify_client_id())
                current = self.client.get("/api/spotify/config").json()
                state = self.client.get("/api/state").json()

            self.assertEqual(response.status_code, 200)
            self.assertEqual(config_path.read_text(encoding="utf-8").strip(), "local-client-id")
            self.assertEqual(restored.client_id, "local-client-id")
            self.assertEqual(current["client_id"], "local-client-id")
            self.assertNotIn("local-client-id", str(state))
            self.assertTrue(response.json()["persisted"])

    def test_clearing_persisted_client_id_uses_environment_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / ".spotify_client_id"
            config_path.write_text("saved-client-id", encoding="utf-8")
            with (
                patch.object(app_module, "SPOTIFY_CLIENT_ID_PATH", config_path),
                patch.dict(os.environ, {"SPOTIFY_CLIENT_ID": "environment-client-id"}),
            ):
                app_module.spotify.set_client_id("saved-client-id")
                response = self.client.put(
                    "/api/spotify/config",
                    json={"client_id": ""},
                )

            self.assertEqual(response.status_code, 200)
            self.assertFalse(config_path.exists())
            self.assertEqual(app_module.spotify.client_id, "environment-client-id")
            self.assertFalse(response.json()["persisted"])

    def test_changing_client_id_clears_spotify_authorization_and_device(self):
        app_module.spotify.tokens = {
            "access_token": "old-token",
            "expires_at": 9999999999,
        }
        app_module.selected_device_id = "old-device"
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / ".spotify_client_id"
            with patch.object(app_module, "SPOTIFY_CLIENT_ID_PATH", config_path):
                response = self.client.put(
                    "/api/spotify/config",
                    json={"client_id": "new-client-id"},
                )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(app_module.spotify.authorized)
        self.assertEqual(app_module.selected_device_id, "")

    def test_client_id_save_failure_is_reported_without_changing_active_id(self):
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory)
            with patch.object(app_module, "SPOTIFY_CLIENT_ID_PATH", config_path):
                response = self.client.put(
                    "/api/spotify/config",
                    json={"client_id": "new-client-id"},
                )

        self.assertEqual(response.status_code, 500)
        self.assertEqual(app_module.spotify.client_id, "test-client")

    def test_computer_can_select_a_computer_spotify_device(self):
        app_module.spotify.tokens = {
            "access_token": "test-token",
            "expires_at": 9999999999,
        }
        with patch.object(
            app_module.spotify,
            "devices",
            return_value=[
                {"id": "device-id", "type": "Computer", "is_restricted": False}
            ],
        ):
            response = self.client.put(
                "/api/spotify/device",
                json={"device_id": "device-id"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(app_module.selected_device_id, "device-id")
        self.assertTrue(self.client.get("/api/state").json()["spotify_device_selected"])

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
                    self.assertFalse(player_state["setup_confirmed"])

                    confirmed = self._confirm_setup()
                    player_setup_state = player_socket.receive_json()
                    host_setup_state = host_socket.receive_json()
                    self.assertEqual(confirmed.status_code, 200)
                    self.assertTrue(player_setup_state["setup_confirmed"])
                    self.assertTrue(host_setup_state["setup_confirmed"])

                after_disconnect = host_socket.receive_json()
                self.assertFalse(after_disconnect["players"][0]["connected"])

    def _start_one_song_game(self, playback_start="beginning"):
        app_module.spotify.tokens = {
            "access_token": "test-token",
            "expires_at": 9999999999,
        }
        first = self.client.post("/api/players", json={"name": "Rafa"}).json()
        second = self.client.post("/api/players", json={"name": "Bia"}).json()
        self.player_ids = [first["id"], second["id"]]
        self.client.put(
            "/api/settings",
            json={
                "songs_per_player": 1,
                "playback_start": playback_start,
            },
        )
        self.assertEqual(self._confirm_setup().status_code, 200)
        link = "spotify:track:4iV5W9uYEdYUVa79Axb7Rh"
        with patch.object(
            app_module.spotify,
            "track_details",
            return_value={"artist": "Artist A", "title": "Song A"},
        ):
            self.client.post("/api/players/{}/songs".format(first["id"]), json={"link": link})
            self.client.post("/api/players/{}/songs".format(second["id"]), json={"link": link})
        return self.client.post("/api/start").json()["first_leader_id"]

    def _confirm_setup(self):
        app_module.spotify.tokens = {
            "access_token": "test-token",
            "expires_at": 9999999999,
        }
        app_module.selected_device_id = "computer-device"
        with patch.object(
            app_module.spotify,
            "devices",
            return_value=[{
                "id": "computer-device",
                "type": "Computer",
                "is_restricted": False,
            }],
        ):
            return self.client.post("/api/setup/confirm")


if __name__ == "__main__":
    unittest.main()
