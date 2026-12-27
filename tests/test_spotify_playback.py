import json
import unittest
from urllib.parse import parse_qs, urlparse
from unittest.mock import MagicMock, patch

from quale_a_musica.spotify_playback import SpotifyPlayback


class SpotifyPlaybackTests(unittest.TestCase):
    def test_authorization_uses_pkce_and_registered_redirect_uri(self):
        spotify = SpotifyPlayback("client-id")

        authorization_url = spotify.authorization_url()
        query = parse_qs(urlparse(authorization_url).query)

        self.assertEqual(query["redirect_uri"], ["http://127.0.0.1:8000/spotify/callback"])
        self.assertEqual(query["code_challenge_method"], ["S256"])
        self.assertEqual(len(query["state"][0]), 32)
        self.assertIn("verifier", spotify.pending_auth)

    def test_callback_rejects_mismatched_oauth_state(self):
        spotify = SpotifyPlayback("client-id")
        spotify.authorization_url()

        with self.assertRaisesRegex(ValueError, "Estado OAuth inválido"):
            spotify.complete_authorization("code", "wrong-state")

        self.assertFalse(spotify.pending_auth)
        self.assertFalse(spotify.authorized)

    def test_callback_stores_access_and_refresh_tokens(self):
        spotify = SpotifyPlayback("client-id")
        query = parse_qs(urlparse(spotify.authorization_url()).query)
        with patch.object(
            spotify,
            "_token_request",
            return_value={
                "access_token": "access",
                "refresh_token": "refresh",
                "expires_in": 3600,
            },
        ) as token_request:
            spotify.complete_authorization("code", query["state"][0])

        self.assertTrue(spotify.authorized)
        self.assertEqual(spotify.tokens["access_token"], "access")
        self.assertEqual(spotify.tokens["refresh_token"], "refresh")
        token_request.assert_called_once()

    def test_play_targets_selected_device_and_track_uri(self):
        spotify = SpotifyPlayback("client-id")
        spotify.tokens = {"access_token": "access", "expires_at": 9999999999}
        with patch.object(spotify, "_api_request") as api_request:
            spotify.play("spotify:track:track-id", "device-id")

        args, kwargs = api_request.call_args
        self.assertEqual(args[0], "PUT")
        self.assertIn("device_id=device-id", args[1])
        self.assertEqual(args[2], {"uris": ["spotify:track:track-id"]})
        self.assertFalse(kwargs["expect_json"])

    def test_search_tracks_encodes_query_and_returns_playable_matches(self):
        spotify = SpotifyPlayback("client-id")
        with patch.object(
            spotify,
            "_api_request",
            return_value={
                "tracks": {
                    "items": [
                        {
                            "uri": "spotify:track:track-id",
                            "name": "Song title",
                            "artists": [{"name": "Artist A"}, {"name": "Artist B"}],
                            "album": {"name": "Album name"},
                        },
                        {
                            "uri": "spotify:track:unavailable",
                            "name": "Unavailable",
                            "artists": [{"name": "Artist C"}],
                            "is_playable": False,
                        },
                    ]
                }
            },
        ) as api_request:
            results = spotify.search_tracks(" Daft Punk & Justice ")

        self.assertEqual(
            results,
            [
                {
                    "uri": "spotify:track:track-id",
                    "title": "Song title",
                    "artist": "Artist A, Artist B",
                    "album": "Album name",
                }
            ],
        )
        method, path = api_request.call_args.args
        self.assertEqual(method, "GET")
        query = parse_qs(urlparse(path).query)
        self.assertEqual(
            query,
            {
                "q": ["Daft Punk & Justice"],
                "type": ["track"],
                "limit": ["5"],
            },
        )

    def test_search_tracks_rejects_malformed_spotify_response(self):
        spotify = SpotifyPlayback("client-id")
        with (
            patch.object(spotify, "_api_request", return_value={"tracks": {}}),
            self.assertRaisesRegex(RuntimeError, "resposta de busca inválida"),
        ):
            spotify.search_tracks("Song title")

    def test_play_can_start_at_a_given_position(self):
        spotify = SpotifyPlayback("client-id")
        spotify.tokens = {"access_token": "access", "expires_at": 9999999999}
        with patch.object(spotify, "_api_request") as api_request:
            spotify.play("spotify:track:track-id", "device-id", position_ms=42000)

        args, _ = api_request.call_args
        self.assertEqual(
            args[2],
            {"uris": ["spotify:track:track-id"], "position_ms": 42000},
        )

    def test_play_sends_position_ms_in_spotify_request_body(self):
        spotify = SpotifyPlayback("client-id")
        spotify.tokens = {"access_token": "access", "expires_at": 9999999999}
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = b""
        response.status = 204
        with patch(
            "quale_a_musica.spotify_playback.urlopen",
            return_value=response,
        ) as urlopen:
            spotify.play(
                "spotify:track:track-id",
                "device-id",
                position_ms=42000,
            )

        request = urlopen.call_args.args[0]
        self.assertEqual(
            json.loads(request.data),
            {"uris": ["spotify:track:track-id"], "position_ms": 42000},
        )

    def test_random_start_position_uses_a_point_before_half_duration(self):
        spotify = SpotifyPlayback("client-id")
        with (
            patch.object(
                spotify,
                "_api_request",
                return_value={"duration_ms": 200000},
            ) as api_request,
            patch("quale_a_musica.spotify_playback.random.randrange", return_value=42000) as randrange,
        ):
            position_ms = spotify.random_start_position_ms("spotify:track:track-id")

        self.assertEqual(position_ms, 42000)
        api_request.assert_called_once_with("GET", "/tracks/track-id")
        randrange.assert_called_once_with(1, 100000)

    def test_random_start_position_rejects_unusable_track_duration(self):
        spotify = SpotifyPlayback("client-id")
        with (
            patch.object(spotify, "_api_request", return_value={"duration_ms": 1}),
            self.assertRaisesRegex(RuntimeError, "curta demais"),
        ):
            spotify.random_start_position_ms("spotify:track:track-id")

    def test_play_at_position_seeks_after_selected_track_is_playing(self):
        spotify = SpotifyPlayback("client-id")
        playback_for_other_track = {
            "is_playing": True,
            "item": {"uri": "spotify:track:other-track"},
            "device": {"id": "device-id"},
        }
        playback_for_requested_track = {
            "is_playing": True,
            "item": {"uri": "spotify:track:track-id"},
            "device": {"id": "device-id"},
        }
        with (
            patch.object(
                spotify,
                "_api_request",
                side_effect=[
                    None,
                    playback_for_other_track,
                    playback_for_requested_track,
                    None,
                ],
            ) as api_request,
            patch("quale_a_musica.spotify_playback.time.sleep"),
        ):
            spotify.play_at_position(
                "spotify:track:track-id",
                "device-id",
                42000,
            )

        calls = api_request.call_args_list
        self.assertEqual(
            calls[0].args[2],
            {"uris": ["spotify:track:track-id"], "position_ms": 42000},
        )
        self.assertEqual(calls[1].args[:2], ("GET", "/me/player"))
        self.assertEqual(calls[2].args[:2], ("GET", "/me/player"))
        self.assertEqual(
            calls[3].args[:2],
            (
                "PUT",
                "/me/player/seek?position_ms=42000&device_id=device-id",
            ),
        )
        self.assertFalse(calls[3].kwargs["expect_json"])

    def test_play_at_position_pauses_when_seek_fails(self):
        spotify = SpotifyPlayback("client-id")
        with (
            patch.object(spotify, "play") as play,
            patch.object(spotify, "_wait_for_track"),
            patch.object(
                spotify,
                "seek",
                side_effect=RuntimeError("Spotify seek indisponível."),
            ),
            patch.object(spotify, "pause") as pause,
        ):
            with self.assertRaisesRegex(RuntimeError, "Spotify seek indisponível"):
                spotify.play_at_position(
                    "spotify:track:track-id",
                    "device-id",
                    42000,
                )

        play.assert_called_once_with(
            "spotify:track:track-id",
            "device-id",
            position_ms=42000,
        )
        pause.assert_called_once_with("device-id")

    def test_pause_targets_selected_device(self):
        spotify = SpotifyPlayback("client-id")
        spotify.tokens = {"access_token": "access", "expires_at": 9999999999}
        with patch.object(spotify, "_api_request") as api_request:
            spotify.pause("device-id")

        args, kwargs = api_request.call_args
        self.assertEqual(args[0], "PUT")
        self.assertIn("/me/player/pause?device_id=device-id", args[1])
        self.assertFalse(kwargs["expect_json"])

    def test_pause_accepts_non_json_body_when_spotify_returns_success(self):
        spotify = SpotifyPlayback("client-id")
        spotify.tokens = {"access_token": "access", "expires_at": 9999999999}
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = b"OK"
        response.status = 200

        with patch("quale_a_musica.spotify_playback.urlopen", return_value=response):
            spotify.pause("device-id")

    def test_resume_targets_selected_device_without_track_uri(self):
        spotify = SpotifyPlayback("client-id")
        spotify.tokens = {"access_token": "access", "expires_at": 9999999999}
        with patch.object(spotify, "_api_request") as api_request:
            spotify.resume("device-id")

        args, kwargs = api_request.call_args
        self.assertEqual(args[0], "PUT")
        self.assertIn("/me/player/play?device_id=device-id", args[1])
        self.assertEqual(len(args), 2)
        self.assertFalse(kwargs["expect_json"])

    def test_is_playing_only_reports_selected_active_device(self):
        spotify = SpotifyPlayback("client-id")
        spotify.tokens = {"access_token": "access", "expires_at": 9999999999}
        with patch.object(
            spotify,
            "_api_request",
            return_value={
                "is_playing": True,
                "device": {"id": "device-id"},
            },
        ) as api_request:
            self.assertTrue(spotify.is_playing("device-id"))
            self.assertFalse(spotify.is_playing("another-device"))

        api_request.assert_any_call("GET", "/me/player")

    def test_api_request_reports_non_json_success_body_as_spotify_error(self):
        spotify = SpotifyPlayback("client-id")
        spotify.tokens = {"access_token": "access", "expires_at": 9999999999}
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = b"Internal Server Error"
        response.status = 200

        with patch("quale_a_musica.spotify_playback.urlopen", return_value=response):
            with self.assertRaisesRegex(RuntimeError, "resposta inválida \\(HTTP 200\\)"):
                spotify._api_request("GET", "/me/player")

    def test_changing_client_id_clears_authorization_and_pending_auth(self):
        spotify = SpotifyPlayback("old-client")
        spotify.tokens = {"access_token": "old-token"}
        spotify.pending_auth = {"state": "old-state", "verifier": "old-verifier"}

        spotify.set_client_id(" new-client ")

        self.assertEqual(spotify.client_id, "new-client")
        self.assertFalse(spotify.tokens)
        self.assertFalse(spotify.pending_auth)


if __name__ == "__main__":
    unittest.main()
