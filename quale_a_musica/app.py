from io import BytesIO
import ipaddress
import logging
import os
import socket
from pathlib import Path
from typing import Literal

import qrcode
import uvicorn
from fastapi import (
    FastAPI,
    HTTPException,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from pydantic import BaseModel, Field, StrictInt
from qrcode.image.svg import SvgPathImage

from .game import GameLobby, Player
from .spotify import InvalidTrackLink
from .spotify_playback import SpotifyPlayback


STATIC_DIR = Path(__file__).parent / "static"
SPOTIFY_CLIENT_ID_PATH = Path(__file__).resolve().parent.parent / ".spotify_client_id"
LOG_FILE_NAME = "quale_a_musica.log"
PORT = 8000
GAME_TITLE = "Qualé a Música? 🎵"
logger = logging.getLogger(__name__)


def server_log_config(log_path: Path) -> dict:
    file_handler = {
        "class": "logging.FileHandler",
        "filename": str(log_path),
        "mode": "w",
        "encoding": "utf-8",
        "formatter": "default",
        "level": "INFO",
    }
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "default": {
                "format": "%(asctime)s %(levelname)s %(name)s: %(message)s",
            },
        },
        "handlers": {"file": file_handler},
        "root": {"handlers": ["file"], "level": "INFO"},
        "loggers": {
            "uvicorn": {"handlers": ["file"], "level": "INFO", "propagate": False},
            "uvicorn.error": {
                "handlers": ["file"],
                "level": "INFO",
                "propagate": False,
            },
            "uvicorn.access": {
                "handlers": ["file"],
                "level": "INFO",
                "propagate": False,
            },
        },
    }


def load_saved_spotify_client_id() -> str:
    try:
        saved_client_id = SPOTIFY_CLIENT_ID_PATH.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        saved_client_id = ""
    return saved_client_id or os.environ.get("SPOTIFY_CLIENT_ID", "").strip()


app = FastAPI(title=GAME_TITLE)
lobby = GameLobby()
spotify = SpotifyPlayback(load_saved_spotify_client_id())
selected_device_id = ""


class JoinRequest(BaseModel):
    name: str = Field(min_length=1, max_length=32)


class SettingsRequest(BaseModel):
    songs_per_player: StrictInt = Field(ge=1)
    points_artist: StrictInt | None = Field(default=None, ge=0)
    points_title: StrictInt | None = Field(default=None, ge=0)
    points_both: StrictInt | None = Field(default=None, ge=0)
    playback_start: Literal["beginning", "random"] | None = None


class SongRequest(BaseModel):
    link: str = Field(min_length=1, max_length=512)


class RoundScoreRequest(BaseModel):
    artist_player_id: str | None
    title_player_id: str | None


class SpotifyDeviceRequest(BaseModel):
    device_id: str = Field(min_length=1, max_length=256)


class SpotifyClientIdRequest(BaseModel):
    client_id: str = Field(max_length=256)


class OAuthCallbackAccessLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        arguments = record.args
        if isinstance(arguments, tuple) and len(arguments) >= 3:
            request_path = arguments[2]
            if (
                isinstance(request_path, str)
                and request_path.partition("?")[0] == "/spotify/callback"
            ):
                record.args = arguments[:2] + ("/spotify/callback",) + arguments[3:]
        return True


class ConnectionManager:
    def __init__(self) -> None:
        self.connections: dict[WebSocket, str | None] = {}

    async def connect(self, websocket: WebSocket, player_id: str | None) -> None:
        await websocket.accept()
        self.connections[websocket] = player_id

    def disconnect(self, websocket: WebSocket) -> None:
        self.connections.pop(websocket, None)

    def connected_player_ids(self) -> set[str]:
        return {
            player_id
            for player_id in self.connections.values()
            if player_id is not None
        }

    async def broadcast(self) -> None:
        snapshot = public_snapshot()
        for websocket in tuple(self.connections):
            try:
                await websocket.send_json(snapshot)
            except WebSocketDisconnect:
                self.disconnect(websocket)


connections = ConnectionManager()


def local_ipv4_addresses() -> list[str]:
    addresses = set()
    try:
        for result in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            address = result[4][0]
            parsed_address = ipaddress.ip_address(address)
            if parsed_address.is_private and not parsed_address.is_loopback:
                addresses.add(address)
    except OSError:
        return []
    return sorted(addresses)


def public_snapshot() -> dict:
    snapshot = lobby.snapshot(connections.connected_player_ids())
    snapshot["spotify_authorized"] = spotify.authorized
    snapshot["spotify_device_selected"] = bool(selected_device_id)
    snapshot["phone_urls"] = [
        "http://{}:{}/play".format(address, PORT)
        for address in local_ipv4_addresses()
    ]
    return snapshot


def serialize_player_songs(player: Player) -> list[dict[str, str]]:
    return [
        {
            "id": submission.id,
            "artist": submission.artist,
            "title": submission.title,
        }
        for submission in player.songs
    ]


def load_page(name: str) -> HTMLResponse:
    page_path = STATIC_DIR / name
    return HTMLResponse(page_path.read_text(encoding="utf-8"))


def player_qr_svg() -> bytes:
    phone_urls = public_snapshot()["phone_urls"]
    if not phone_urls:
        raise HTTPException(
            status_code=503,
            detail="Não foi possível detectar um endereço privado da rede.",
        )

    qr_code = qrcode.QRCode(
        border=4,
        box_size=8,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
    )
    qr_code.add_data(phone_urls[0])
    qr_code.make(fit=True)
    image = qr_code.make_image(image_factory=SvgPathImage)
    output = BytesIO()
    image.save(output)
    return output.getvalue()


@app.get("/", response_class=HTMLResponse)
async def host_page() -> HTMLResponse:
    return load_page("host.html")


@app.get("/play", response_class=HTMLResponse)
async def player_page() -> HTMLResponse:
    return load_page("player.html")


@app.get("/spotify/help", response_class=HTMLResponse)
async def spotify_help_page() -> HTMLResponse:
    return load_page("spotify-help.html")


@app.get("/favicon.ico")
async def favicon() -> Response:
    return Response(status_code=204)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/state")
async def get_state() -> dict:
    return public_snapshot()


@app.get("/api/qr.svg")
async def player_qr_code() -> Response:
    return Response(
        content=player_qr_svg(),
        media_type="image/svg+xml",
        headers={"Cache-Control": "no-store"},
    )


def is_loopback_request(request: Request) -> bool:
    return request.client is not None and request.client.host in ("127.0.0.1", "::1")


def is_controllable_computer_device(devices: list[dict], device_id: str) -> bool:
    return any(
        candidate.get("id") == device_id
        and str(candidate.get("type", "")).casefold() == "computer"
        and not candidate.get("is_restricted", False)
        for candidate in devices
    )


@app.get("/api/spotify/config")
async def get_spotify_config(request: Request) -> dict[str, str]:
    if not is_loopback_request(request):
        raise HTTPException(
            status_code=403,
            detail="A configuração Spotify só pode ser consultada no computador.",
        )
    return {"client_id": spotify.client_id}


@app.put("/api/spotify/config")
async def update_spotify_config(
    config: SpotifyClientIdRequest,
    request: Request,
) -> dict[str, bool]:
    global selected_device_id
    if not is_loopback_request(request):
        raise HTTPException(
            status_code=403,
            detail="A configuração Spotify só pode ser alterada no computador.",
        )
    client_id = config.client_id.strip()
    try:
        if client_id:
            SPOTIFY_CLIENT_ID_PATH.write_text(client_id + "\n", encoding="utf-8")
        else:
            SPOTIFY_CLIENT_ID_PATH.unlink(missing_ok=True)
    except OSError as error:
        raise HTTPException(
            status_code=500,
            detail="Não foi possível salvar o Client ID localmente.",
        ) from error

    previous_client_id = spotify.client_id
    spotify.set_client_id(client_id or os.environ.get("SPOTIFY_CLIENT_ID", ""))
    if spotify.client_id != previous_client_id:
        selected_device_id = ""
        lobby.invalidate_setup()
    await connections.broadcast()
    return {
        "configured": bool(spotify.client_id),
        "persisted": bool(client_id),
        "authorized": spotify.authorized,
    }


@app.get("/spotify/connect")
async def connect_spotify(request: Request) -> RedirectResponse:
    if not is_loopback_request(request):
        raise HTTPException(
            status_code=403,
            detail="Conecte a conta Spotify pelo navegador do computador.",
        )
    try:
        authorization_url = spotify.authorization_url()
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    return RedirectResponse(authorization_url)


@app.get("/spotify/callback", response_class=HTMLResponse)
async def spotify_callback(request: Request) -> HTMLResponse:
    if not is_loopback_request(request):
        raise HTTPException(
            status_code=403,
            detail="Callback OAuth permitido somente no computador.",
        )
    query = request.query_params
    if query.get("error"):
        raise HTTPException(status_code=400, detail="A autorização Spotify foi recusada.")
    try:
        spotify.complete_authorization(query.get("code", ""), query.get("state", ""))
    except (RuntimeError, ValueError) as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    await connections.broadcast()
    return HTMLResponse(
        "<meta charset='utf-8'><p>Spotify conectado. Volte ao painel do computador.</p>"
    )


@app.get("/api/spotify/devices")
async def get_spotify_devices(request: Request) -> dict:
    if not is_loopback_request(request):
        raise HTTPException(
            status_code=403,
            detail="Consulte os dispositivos Spotify pelo painel do computador.",
        )
    if not spotify.authorized:
        return {
            "authorized": False,
            "devices": [],
            "selected_device_id": selected_device_id,
        }
    try:
        devices = spotify.devices()
    except RuntimeError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    return {
        "authorized": True,
        "devices": devices,
        "selected_device_id": selected_device_id,
    }


@app.put("/api/spotify/device")
async def select_spotify_device(
    device: SpotifyDeviceRequest,
    request: Request,
) -> dict[str, str]:
    global selected_device_id
    if not is_loopback_request(request):
        raise HTTPException(
            status_code=403,
            detail="Selecione o dispositivo Spotify pelo painel do computador.",
        )
    if not spotify.authorized:
        raise HTTPException(status_code=409, detail="Conecte primeiro a conta Spotify.")
    try:
        devices = spotify.devices()
    except RuntimeError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    if not is_controllable_computer_device(devices, device.device_id):
        raise HTTPException(
            status_code=422,
            detail="Selecione um dispositivo de computador Spotify controlável.",
        )
    if selected_device_id != device.device_id:
        lobby.invalidate_setup()
    selected_device_id = device.device_id
    await connections.broadcast()
    return {"selected_device_id": selected_device_id}


@app.post("/api/players", status_code=201)
async def add_player(request: JoinRequest) -> dict[str, str]:
    existing_player = lobby.find_player_by_name(request.name)
    if existing_player is not None:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "player_name_exists",
                "message": (
                    "O nome {} já foi usado. Deseja continuar como esse jogador "
                    "e recuperar seus dados?".format(existing_player.name)
                ),
            },
        )
    try:
        player = lobby.add_player(request.name)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    await connections.broadcast()
    return {"id": player.id, "name": player.name}


@app.post("/api/players/rejoin")
async def rejoin_player(request: JoinRequest) -> dict[str, str | int]:
    player = lobby.find_player_by_name(request.name)
    if player is None:
        raise HTTPException(
            status_code=404,
            detail="Não encontrei um jogador com esse nome para recuperar.",
        )
    return {
        "id": player.id,
        "name": player.name,
        "songs_submitted": player.songs_submitted,
    }


@app.get("/api/players/{player_id}")
async def get_player(player_id: str) -> dict[str, str | int]:
    player = lobby.players.get(player_id)
    if player is None:
        raise HTTPException(status_code=404, detail="Jogador não encontrado.")
    return {
        "id": player.id,
        "name": player.name,
        "songs_submitted": player.songs_submitted,
    }


@app.delete("/api/players/{player_id}")
async def delete_player(player_id: str, request: Request) -> dict:
    if not is_loopback_request(request):
        raise HTTPException(
            status_code=403,
            detail="Jogadores só podem ser excluídos pelo computador.",
        )
    player = lobby.players.get(player_id)
    if player is None:
        raise HTTPException(status_code=404, detail="Jogador não encontrado.")

    should_pause_removed_leader_track = (
        lobby.phase == "playing"
        and lobby.round_status == "playing"
        and lobby.current_submission is not None
        and lobby.current_submission.player_id == player_id
        and spotify.authorized
        and bool(selected_device_id)
    )
    warning = ""
    if should_pause_removed_leader_track:
        try:
            if spotify.is_playing(selected_device_id):
                spotify.pause(selected_device_id)
        except RuntimeError as error:
            warning = "O jogador foi excluído, mas a música pode continuar tocando: {}".format(
                error
            )
            logger.warning(warning)

    try:
        removed_player = lobby.remove_player(player_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    await connections.broadcast()
    result = public_snapshot()
    result["removed_player"] = removed_player.name
    result["removal_warning"] = warning
    return result


@app.post("/api/players/{player_id}/songs", status_code=201)
async def submit_song(
    player_id: str,
    request: SongRequest,
) -> dict[str, int | list[dict[str, str]]]:
    try:
        submission = lobby.submit_song(player_id, request.link)
    except InvalidTrackLink as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    if not spotify.authorized:
        lobby.remove_song(player_id, submission.id)
        raise HTTPException(
            status_code=409,
            detail=(
                "Conecte o Spotify pelo painel do computador para verificar "
                "o artista e o nome da música antes de enviar."
            ),
        )
    try:
        details = spotify.track_details(submission.track_uri)
    except RuntimeError as error:
        lobby.remove_song(player_id, submission.id)
        raise HTTPException(
            status_code=502,
            detail="Não foi possível verificar os dados da faixa no Spotify: {}".format(error),
        ) from error
    submission.artist = details["artist"]
    submission.title = details["title"]
    await connections.broadcast()
    player = lobby.players[submission.player_id]
    return {
        "songs_submitted": player.songs_submitted,
        "songs": serialize_player_songs(player),
    }


@app.get("/api/players/{player_id}/songs/search")
async def search_player_songs(
    player_id: str,
    q: str = Query(min_length=2, max_length=100),
) -> dict[str, list[dict[str, str]]]:
    if lobby.phase != "collecting":
        raise HTTPException(status_code=409, detail="O envio de músicas foi encerrado.")
    if not lobby.setup_confirmed:
        raise HTTPException(
            status_code=409,
            detail="O computador ainda não confirmou as configurações da partida.",
        )
    player = lobby.players.get(player_id)
    if player is None:
        raise HTTPException(status_code=404, detail="Jogador não encontrado.")
    if player.songs_submitted >= lobby.songs_per_player:
        raise HTTPException(
            status_code=409,
            detail="Você já enviou todas as músicas desta partida.",
        )
    if not spotify.authorized:
        raise HTTPException(
            status_code=409,
            detail=(
                "Conecte o Spotify pelo painel do computador para buscar "
                "faixas e verificar os dados antes de enviar."
            ),
        )
    if len(q.strip()) < 2:
        raise HTTPException(
            status_code=422,
            detail="Digite pelo menos dois caracteres para pesquisar.",
        )
    try:
        results = spotify.search_tracks(q)
    except RuntimeError as error:
        raise HTTPException(
            status_code=502,
            detail="Não foi possível buscar faixas no Spotify: {}".format(error),
        ) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {"results": results}


@app.get("/api/players/{player_id}/songs")
async def get_player_songs(
    player_id: str,
) -> dict[str, int | list[dict[str, str]]]:
    player = lobby.players.get(player_id)
    if player is None:
        raise HTTPException(status_code=404, detail="Jogador não encontrado.")
    return {
        "songs_submitted": player.songs_submitted,
        "songs": serialize_player_songs(player),
    }


@app.delete("/api/players/{player_id}/songs/{song_id}")
async def remove_player_song(
    player_id: str,
    song_id: str,
) -> dict[str, int | list[dict[str, str]]]:
    player = lobby.players.get(player_id)
    if player is None:
        raise HTTPException(status_code=404, detail="Jogador não encontrado.")
    if lobby.phase != "collecting":
        raise HTTPException(
            status_code=409,
            detail="As músicas não podem ser removidas depois do início.",
        )
    try:
        lobby.remove_song(player_id, song_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    await connections.broadcast()
    return {
        "songs_submitted": player.songs_submitted,
        "songs": serialize_player_songs(player),
    }


@app.put("/api/settings")
async def update_settings(settings: SettingsRequest, request: Request) -> dict:
    if request.client is None or request.client.host not in ("127.0.0.1", "::1"):
        raise HTTPException(
            status_code=403,
            detail="As configurações só podem ser alteradas pelo navegador do computador.",
        )
    try:
        lobby.set_songs_per_player(settings.songs_per_player)
        if any((
            settings.points_artist is not None,
            settings.points_title is not None,
            settings.points_both is not None,
        )):
            lobby.set_scoring_points(
                points_artist=(
                    settings.points_artist
                    if settings.points_artist is not None
                    else lobby.points_artist
                ),
                points_title=(
                    settings.points_title
                    if settings.points_title is not None
                    else lobby.points_title
                ),
                points_both=(
                    settings.points_both
                    if settings.points_both is not None
                    else lobby.points_both
                ),
            )
        if settings.playback_start is not None:
            lobby.set_playback_start(settings.playback_start)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    await connections.broadcast()
    return public_snapshot()


@app.post("/api/setup/confirm")
async def confirm_setup(request: Request) -> dict:
    if not is_loopback_request(request):
        raise HTTPException(
            status_code=403,
            detail="As configurações só podem ser confirmadas no computador.",
        )
    if not spotify.authorized:
        raise HTTPException(status_code=409, detail="Conecte primeiro a conta Spotify.")
    if not selected_device_id:
        raise HTTPException(
            status_code=409,
            detail="Selecione o dispositivo Spotify que tocará as músicas.",
        )
    try:
        devices = spotify.devices()
    except RuntimeError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    if not is_controllable_computer_device(devices, selected_device_id):
        raise HTTPException(
            status_code=409,
            detail=(
                "O dispositivo Spotify selecionado não está disponível. "
                "Atualize a lista e selecione um computador controlável."
            ),
        )
    try:
        lobby.confirm_setup()
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    await connections.broadcast()
    return public_snapshot()


@app.post("/api/start")
async def start_game(request: Request) -> dict[str, str]:
    if not is_loopback_request(request):
        raise HTTPException(
            status_code=403,
            detail="A partida só pode ser iniciada pelo navegador do computador.",
        )
    try:
        first_submission = lobby.start_game()
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    await connections.broadcast()
    return {
        "phase": lobby.phase,
        "first_leader_id": first_submission.player_id,
    }


@app.post("/api/end")
async def end_game(request: Request) -> dict:
    if not is_loopback_request(request):
        raise HTTPException(
            status_code=403,
            detail="A partida só pode ser encerrada pelo painel do computador.",
        )
    try:
        lobby.end_game()
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    await connections.broadcast()
    return public_snapshot()


@app.post("/api/new-game")
async def start_new_game(request: Request) -> dict:
    global lobby
    if not is_loopback_request(request):
        raise HTTPException(
            status_code=403,
            detail="Uma nova partida só pode ser iniciada pelo painel do computador.",
        )
    playback_warning = None
    if (
        lobby.phase == "playing"
        and lobby.round_status == "playing"
        and spotify.authorized
        and selected_device_id
    ):
        try:
            spotify.pause(selected_device_id)
        except RuntimeError as error:
            playback_warning = (
                "A partida foi reiniciada, mas não foi possível pausar o Spotify: "
                "{}".format(error)
            )
    lobby = GameLobby()
    await connections.broadcast()
    state = public_snapshot()
    if playback_warning:
        state["restart_warning"] = playback_warning
    return state


@app.get("/api/players/{player_id}/current-song")
async def get_current_song(player_id: str) -> dict[str, str]:
    submission = lobby.current_submission
    if submission is None or submission.player_id != player_id:
        raise HTTPException(
            status_code=403,
            detail="Somente o líder desta rodada pode consultar a faixa.",
        )
    try:
        return spotify.track_details(submission.track_uri)
    except RuntimeError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error


@app.post("/api/players/{player_id}/round/start")
async def start_round(player_id: str) -> dict:
    submission = lobby.current_submission
    if submission is None or submission.player_id != player_id:
        raise HTTPException(
            status_code=403,
            detail="Somente o líder desta rodada pode iniciar a música.",
        )
    if lobby.round_status == "finished":
        raise HTTPException(status_code=409, detail="Esta rodada já foi encerrada.")
    if not spotify.authorized:
        raise HTTPException(
            status_code=409,
            detail="Conecte primeiro a conta Spotify pelo navegador do computador.",
        )
    if not selected_device_id:
        raise HTTPException(
            status_code=409,
            detail="Selecione o dispositivo Spotify do computador no painel.",
        )
    try:
        if lobby.round_status == "playing":
            spotify.resume(selected_device_id)
        else:
            if lobby.playback_start == "random":
                position_ms = spotify.random_start_position_ms(submission.track_uri)
                logger.info(
                    "Starting round playback with mode=random, position_ms=%d",
                    position_ms,
                )
                spotify.play_at_position(
                    submission.track_uri,
                    selected_device_id,
                    position_ms,
                )
                logger.info(
                    "Applied random playback seek at position_ms=%d",
                    position_ms,
                )
            else:
                logger.info("Starting round playback with mode=beginning")
                spotify.play(submission.track_uri, selected_device_id)
            lobby.start_round(player_id)
    except RuntimeError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    await connections.broadcast()
    return public_snapshot()


@app.get("/api/players/{player_id}/round/playback")
async def get_round_playback(player_id: str) -> dict[str, bool]:
    submission = lobby.current_submission
    if submission is None or submission.player_id != player_id:
        raise HTTPException(
            status_code=403,
            detail="Somente o líder desta rodada pode consultar a reprodução.",
        )
    if lobby.round_status != "playing":
        return {"is_playing": False}
    if not spotify.authorized:
        raise HTTPException(status_code=409, detail="Conecte primeiro a conta Spotify.")
    if not selected_device_id:
        raise HTTPException(
            status_code=409,
            detail="Selecione o dispositivo Spotify do computador no painel.",
        )
    try:
        return {"is_playing": spotify.is_playing(selected_device_id)}
    except RuntimeError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error


@app.post("/api/players/{player_id}/round/finish")
async def finish_round(player_id: str) -> dict:
    submission = lobby.current_submission
    if submission is None or submission.player_id != player_id:
        raise HTTPException(
            status_code=403,
            detail="Somente o líder desta rodada pode encerrar a rodada.",
        )
    if lobby.round_status == "finished":
        raise HTTPException(status_code=409, detail="Esta rodada já foi encerrada.")
    try:
        if lobby.round_status == "playing" and spotify.is_playing(selected_device_id):
            spotify.pause(selected_device_id)
        lobby.finish_round(player_id)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except RuntimeError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error
    await connections.broadcast()
    return public_snapshot()


@app.post("/api/players/{player_id}/round/score")
async def score_round(player_id: str, request: RoundScoreRequest) -> dict:
    submission = lobby.current_submission
    if submission is None or submission.player_id != player_id:
        raise HTTPException(
            status_code=403,
            detail="Somente o líder desta rodada pode apurar os pontos.",
        )
    try:
        lobby.score_round(
            player_id,
            request.artist_player_id,
            request.title_player_id,
        )
        lobby.advance_after_scoring()
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    await connections.broadcast()
    return public_snapshot()


def validate_guessing_player(player_id: str) -> None:
    submission = lobby.current_submission
    if submission is None:
        raise HTTPException(status_code=409, detail="Não há uma rodada ativa.")
    if lobby.round_status != "playing":
        raise HTTPException(
            status_code=409,
            detail="A rodada não está aceitando ações; estado atual: {}.".format(
                lobby.round_status
            ),
        )
    if player_id not in lobby.players:
        raise HTTPException(status_code=404, detail="Jogador não encontrado.")
    if submission.player_id == player_id:
        raise HTTPException(
            status_code=403,
            detail="O líder não participa dos palpites desta rodada.",
        )


@app.post("/api/players/{player_id}/round/guess")
async def register_round_guess(player_id: str) -> dict:
    validate_guessing_player(player_id)
    try:
        lobby.register_guess(player_id)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    await connections.broadcast()
    try:
        if spotify.is_playing(selected_device_id):
            spotify.pause(selected_device_id)
    except RuntimeError as error:
        raise HTTPException(
            status_code=502,
            detail="Palpite registrado, mas não foi possível pausar a música: {}".format(
                error
            ),
        ) from error
    return public_snapshot()


@app.post("/api/players/{player_id}/round/withdraw")
async def withdraw_from_round(player_id: str) -> dict:
    validate_guessing_player(player_id)
    try:
        lobby.withdraw_from_round(player_id)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    await connections.broadcast()
    return public_snapshot()


@app.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    player_id: str | None = None,
) -> None:
    if player_id is not None and player_id not in lobby.players:
        await websocket.close(code=1008, reason="Jogador desconhecido.")
        return

    await connections.connect(websocket, player_id)
    await connections.broadcast()
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        connections.disconnect(websocket)
        await connections.broadcast()


def main() -> None:
    addresses = local_ipv4_addresses()
    print("Painel do computador: http://127.0.0.1:{}/".format(PORT))
    for address in addresses:
        print("Acesso para os celulares: http://{}:{}/play".format(address, PORT))
    print("Pressione Ctrl+C para encerrar.")
    config = uvicorn.Config(
        app,
        host="0.0.0.0",
        port=PORT,
        log_config=server_log_config(Path.cwd() / LOG_FILE_NAME),
    )
    if not addresses:
        logging.getLogger("uvicorn.error").warning(
            "Nao detectei o IP da rede. Consulte ipconfig para encontra-lo."
        )
    logging.getLogger("uvicorn.access").addFilter(OAuthCallbackAccessLogFilter())
    uvicorn.Server(config).run()


if __name__ == "__main__":
    main()
