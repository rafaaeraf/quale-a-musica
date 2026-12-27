from io import BytesIO
import ipaddress
import socket
from pathlib import Path

import qrcode
import uvicorn
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field, StrictInt
from qrcode.image.svg import SvgPathImage

from .game import GameLobby
from .spotify import InvalidTrackLink


STATIC_DIR = Path(__file__).parent / "static"
PORT = 8000

app = FastAPI(title="Qual é a música?")
lobby = GameLobby()


class JoinRequest(BaseModel):
    name: str = Field(min_length=1, max_length=32)


class SettingsRequest(BaseModel):
    songs_per_player: StrictInt = Field(ge=1)


class SongRequest(BaseModel):
    link: str = Field(min_length=1, max_length=512)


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
            await websocket.send_json(snapshot)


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
    snapshot["phone_urls"] = [
        "http://{}:{}/play".format(address, PORT)
        for address in local_ipv4_addresses()
    ]
    return snapshot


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


@app.post("/api/players", status_code=201)
async def add_player(request: JoinRequest) -> dict[str, str]:
    try:
        player = lobby.add_player(request.name)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    await connections.broadcast()
    return {"id": player.id, "name": player.name}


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


@app.post("/api/players/{player_id}/songs", status_code=201)
async def submit_song(player_id: str, request: SongRequest) -> dict[str, int]:
    try:
        submission = lobby.submit_song(player_id, request.link)
    except InvalidTrackLink as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    await connections.broadcast()
    player = lobby.players[submission.player_id]
    return {"songs_submitted": player.songs_submitted}


@app.put("/api/settings")
async def update_settings(settings: SettingsRequest, request: Request) -> dict:
    if request.client is None or request.client.host not in ("127.0.0.1", "::1"):
        raise HTTPException(
            status_code=403,
            detail="As configurações só podem ser alteradas pelo navegador do notebook.",
        )
    try:
        lobby.set_songs_per_player(settings.songs_per_player)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    await connections.broadcast()
    return public_snapshot()


@app.post("/api/start")
async def start_game(request: Request) -> dict[str, str]:
    if request.client is None or request.client.host not in ("127.0.0.1", "::1"):
        raise HTTPException(
            status_code=403,
            detail="A partida só pode ser iniciada pelo navegador do notebook.",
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
    print("Painel do notebook: http://127.0.0.1:{}/".format(PORT))
    for address in local_ipv4_addresses():
        print("Acesso para os celulares: http://{}:{}/play".format(address, PORT))
    if not local_ipv4_addresses():
        print("Nao detectei o IP da rede. Consulte ipconfig para encontra-lo.")
    print("Pressione Ctrl+C para encerrar.")
    uvicorn.run(app, host="0.0.0.0", port=PORT)


if __name__ == "__main__":
    main()
