import base64
import hashlib
import json
import os
import random
import secrets
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


AUTHORIZE_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"
API_URL = "https://api.spotify.com/v1"
REDIRECT_URI = "http://127.0.0.1:8000/spotify/callback"
SCOPES = "user-read-playback-state user-modify-playback-state"
PLAYBACK_START_TIMEOUT_SECONDS = 5
PLAYBACK_POLL_INTERVAL_SECONDS = 0.2


class SpotifyPlayback:
    def __init__(self, client_id: str | None = None) -> None:
        self.client_id = (client_id or os.environ.get("SPOTIFY_CLIENT_ID", "")).strip()
        self.pending_auth: dict[str, str] = {}
        self.tokens: dict[str, str | float] = {}

    def set_client_id(self, client_id: str) -> None:
        normalized_client_id = client_id.strip()
        if normalized_client_id == self.client_id:
            return
        self.client_id = normalized_client_id
        self.pending_auth.clear()
        self.tokens.clear()

    @property
    def authorized(self) -> bool:
        return bool(self.tokens.get("access_token"))

    def authorization_url(self) -> str:
        if not self.client_id:
            raise RuntimeError("Informe o Spotify Client ID no painel do computador.")
        verifier = secrets.token_urlsafe(64)
        state = secrets.token_urlsafe(24)
        challenge = base64.urlsafe_b64encode(
            hashlib.sha256(verifier.encode("ascii")).digest()
        ).decode("ascii").rstrip("=")
        self.pending_auth = {"verifier": verifier, "state": state}
        query = urlencode({
            "client_id": self.client_id,
            "response_type": "code",
            "redirect_uri": REDIRECT_URI,
            "scope": SCOPES,
            "state": state,
            "code_challenge_method": "S256",
            "code_challenge": challenge,
        })
        return AUTHORIZE_URL + "?" + query

    def complete_authorization(self, code: str, state: str) -> None:
        expected_state = self.pending_auth.get("state")
        verifier = self.pending_auth.get("verifier")
        if not expected_state or not verifier or not secrets.compare_digest(state, expected_state):
            self.pending_auth.clear()
            raise ValueError("Estado OAuth inválido ou expirado. Tente conectar novamente.")

        result = self._token_request({
            "client_id": self.client_id,
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": REDIRECT_URI,
            "code_verifier": verifier,
        })
        self.tokens = {
            "access_token": result["access_token"],
            "refresh_token": result.get("refresh_token", ""),
            "expires_at": time.time() + result.get("expires_in", 3600),
        }
        self.pending_auth.clear()

    def devices(self) -> list[dict]:
        if not self.authorized:
            return []
        result = self._api_request("GET", "/me/player/devices")
        return [
            device
            for device in result.get("devices", [])
            if device.get("id")
        ]

    def play(
        self,
        track_uri: str,
        device_id: str,
        position_ms: int | None = None,
    ) -> None:
        if not device_id:
            raise RuntimeError("Selecione o dispositivo Spotify do computador no painel.")
        if position_ms is not None and (
            isinstance(position_ms, bool)
            or not isinstance(position_ms, int)
            or position_ms < 0
        ):
            raise ValueError("A posição inicial deve ser um inteiro não negativo.")
        body: dict[str, str | int | list[str]] = {"uris": [track_uri]}
        if position_ms is not None:
            body["position_ms"] = position_ms
        self._api_request(
            "PUT",
            "/me/player/play?" + urlencode({"device_id": device_id}),
            body,
            expect_json=False,
        )

    def track_duration_ms(self, track_uri: str) -> int:
        track_id = track_uri.rsplit(":", 1)[-1]
        result = self._api_request("GET", "/tracks/" + track_id)
        duration_ms = result.get("duration_ms") if isinstance(result, dict) else None
        if (
            isinstance(duration_ms, bool)
            or not isinstance(duration_ms, int)
            or duration_ms < 1
        ):
            raise RuntimeError("Não foi possível obter a duração da música no Spotify.")
        return duration_ms

    def random_start_position_ms(self, track_uri: str) -> int:
        duration_ms = self.track_duration_ms(track_uri)
        if duration_ms < 4:
            raise RuntimeError("A música é curta demais para escolher um início aleatório.")
        return random.randrange(1, duration_ms // 2)

    def play_at_position(
        self,
        track_uri: str,
        device_id: str,
        position_ms: int,
    ) -> None:
        if (
            isinstance(position_ms, bool)
            or not isinstance(position_ms, int)
            or position_ms <= 0
        ):
            raise ValueError("A posição inicial deve ser um inteiro positivo.")
        self.play(track_uri, device_id, position_ms=position_ms)
        try:
            self._wait_for_track(track_uri, device_id)
            self.seek(position_ms, device_id)
        except RuntimeError as error:
            try:
                self.pause(device_id)
            except RuntimeError as pause_error:
                raise RuntimeError(
                    "Não foi possível aplicar o início aleatório: {} "
                    "Também não foi possível pausar a faixa: {}".format(
                        error,
                        pause_error,
                    )
                ) from pause_error
            raise RuntimeError(
                "Não foi possível aplicar o início aleatório: {}".format(error)
            ) from error

    def seek(self, position_ms: int, device_id: str) -> None:
        if not device_id:
            raise RuntimeError("Selecione o dispositivo Spotify do computador no painel.")
        if (
            isinstance(position_ms, bool)
            or not isinstance(position_ms, int)
            or position_ms <= 0
        ):
            raise ValueError("A posição de busca deve ser um inteiro positivo.")
        self._api_request(
            "PUT",
            "/me/player/seek?"
            + urlencode({"position_ms": position_ms, "device_id": device_id}),
            expect_json=False,
        )

    def _wait_for_track(self, track_uri: str, device_id: str) -> None:
        deadline = time.monotonic() + PLAYBACK_START_TIMEOUT_SECONDS
        while True:
            playback = self._api_request("GET", "/me/player")
            if isinstance(playback, dict):
                item = playback.get("item")
                device = playback.get("device")
                if (
                    playback.get("is_playing")
                    and isinstance(item, dict)
                    and item.get("uri") == track_uri
                    and isinstance(device, dict)
                    and device.get("id") == device_id
                ):
                    return
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RuntimeError(
                    "O Spotify não confirmou o início da faixa no dispositivo selecionado."
                )
            time.sleep(min(PLAYBACK_POLL_INTERVAL_SECONDS, remaining))

    def resume(self, device_id: str) -> None:
        if not device_id:
            raise RuntimeError("Selecione o dispositivo Spotify do computador no painel.")
        self._api_request(
            "PUT",
            "/me/player/play?" + urlencode({"device_id": device_id}),
            expect_json=False,
        )

    def pause(self, device_id: str) -> None:
        if not device_id:
            raise RuntimeError("Selecione o dispositivo Spotify do computador no painel.")
        self._api_request(
            "PUT",
            "/me/player/pause?" + urlencode({"device_id": device_id}),
            expect_json=False,
        )

    def is_playing(self, device_id: str) -> bool:
        if not device_id:
            raise RuntimeError("Selecione o dispositivo Spotify do computador no painel.")
        playback = self._api_request("GET", "/me/player")
        if not isinstance(playback, dict):
            return False
        device = playback.get("device")
        return (
            bool(playback.get("is_playing"))
            and isinstance(device, dict)
            and device.get("id") == device_id
        )

    def track_details(self, track_uri: str) -> dict[str, str]:
        track_id = track_uri.rsplit(":", 1)[-1]
        result = self._api_request("GET", "/tracks/" + track_id)
        artists = ", ".join(artist["name"] for artist in result.get("artists", []))
        return {"title": result["name"], "artist": artists}

    def search_tracks(self, query: str) -> list[dict[str, str]]:
        normalized_query = query.strip()
        if len(normalized_query) < 2:
            raise ValueError("Digite pelo menos dois caracteres para pesquisar.")

        params = urlencode({"q": normalized_query, "type": "track", "limit": 5})
        result = self._api_request("GET", "/search?" + params)
        tracks = result.get("tracks") if isinstance(result, dict) else None
        items = tracks.get("items") if isinstance(tracks, dict) else None
        if not isinstance(items, list):
            raise RuntimeError("O Spotify retornou uma resposta de busca inválida.")

        matches = []
        for item in items[:5]:
            if not isinstance(item, dict) or item.get("is_playable") is False:
                continue
            uri = item.get("uri")
            title = item.get("name")
            artists = item.get("artists")
            if (
                not isinstance(uri, str)
                or not uri.startswith("spotify:track:")
                or not isinstance(title, str)
                or not isinstance(artists, list)
            ):
                continue
            artist_names = [
                artist["name"]
                for artist in artists
                if isinstance(artist, dict) and isinstance(artist.get("name"), str)
            ]
            if not artist_names:
                continue
            album = item.get("album")
            album_name = album.get("name", "") if isinstance(album, dict) else ""
            matches.append(
                {
                    "uri": uri,
                    "title": title,
                    "artist": ", ".join(artist_names),
                    "album": album_name if isinstance(album_name, str) else "",
                }
            )
        return matches

    def _api_request(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        expect_json: bool = True,
    ):
        data = None if body is None else json.dumps(body).encode("utf-8")
        request = Request(
            API_URL + path,
            data=data,
            method=method,
            headers={
                "Authorization": "Bearer " + self._access_token(),
                "Content-Type": "application/json",
            },
        )
        try:
            with urlopen(request, timeout=15) as response:
                response_body = response.read()
                if not response_body or not expect_json:
                    return None
                try:
                    return json.loads(response_body)
                except (json.JSONDecodeError, UnicodeDecodeError) as error:
                    raise RuntimeError(
                        "O Spotify retornou uma resposta inválida (HTTP {}).".format(
                            response.status
                        )
                    ) from error
        except HTTPError as error:
            details = error.read().decode("utf-8", errors="replace")
            if error.code == 401:
                self.tokens.clear()
                raise RuntimeError("A autorização do Spotify expirou. Conecte novamente.") from error
            if error.code == 403:
                raise RuntimeError(
                    "O Spotify recusou o comando. Confirme a conta Premium e o dispositivo."
                ) from error
            if error.code == 404:
                raise RuntimeError(
                    "A faixa ou o dispositivo não está disponível no Spotify."
                ) from error
            raise RuntimeError("Spotify respondeu HTTP {}: {}".format(error.code, details)) from error
        except URLError as error:
            raise RuntimeError(
                "Não foi possível acessar a Web API do Spotify: {}".format(error.reason)
            ) from error

    def _access_token(self) -> str:
        access_token = self.tokens.get("access_token")
        if not isinstance(access_token, str):
            raise RuntimeError("Conecte primeiro a conta Spotify pelo navegador do computador.")
        expires_at = self.tokens.get("expires_at", 0)
        if isinstance(expires_at, (int, float)) and time.time() < expires_at - 30:
            return access_token

        refresh_token = self.tokens.get("refresh_token")
        if not isinstance(refresh_token, str) or not refresh_token:
            self.tokens.clear()
            raise RuntimeError("A autorização expirou. Conecte o Spotify novamente.")
        try:
            result = self._token_request({
                "client_id": self.client_id,
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            })
        except RuntimeError:
            self.tokens.clear()
            raise
        self.tokens["access_token"] = result["access_token"]
        self.tokens["expires_at"] = time.time() + result.get("expires_in", 3600)
        if result.get("refresh_token"):
            self.tokens["refresh_token"] = result["refresh_token"]
        return result["access_token"]

    def _token_request(self, form: dict[str, str]) -> dict:
        request = Request(
            TOKEN_URL,
            data=urlencode(form).encode("ascii"),
            method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        try:
            with urlopen(request, timeout=15) as response:
                return json.loads(response.read())
        except (HTTPError, URLError) as error:
            raise RuntimeError("Não foi possível autorizar a conta Spotify: {}".format(error)) from error
