import base64
import hashlib
import json
import os
import re
import secrets
import socket
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen


HOST = "0.0.0.0"
PORT = 8765
REDIRECT_URI = "http://127.0.0.1:8765/callback"
SPOTIFY_AUTHORIZE_URL = "https://accounts.spotify.com/authorize"
SPOTIFY_TOKEN_URL = "https://accounts.spotify.com/api/token"
SPOTIFY_API_URL = "https://api.spotify.com/v1"
SCOPES = "user-read-playback-state user-modify-playback-state"
CLIENT_ID = os.environ.get("SPOTIFY_CLIENT_ID", "").strip()
ACCESS_CODE = str(secrets.randbelow(900000) + 100000)
pending_auth = {}
tokens = {}


def extract_track_uri(value):
    if not isinstance(value, str):
        raise ValueError("Envie um link de faixa do Spotify.")
    value = value.strip()
    if value.startswith("spotify:track:"):
        track_id = value[len("spotify:track:"):]
    else:
        parsed = urlparse(value)
        if parsed.scheme not in ("https", "http") or parsed.hostname not in (
            "open.spotify.com",
            "www.open.spotify.com",
        ):
            raise ValueError("Use um link de faixa open.spotify.com ou um URI spotify:track.")
        parts = [part for part in parsed.path.split("/") if part]
        try:
            track_index = parts.index("track")
            track_id = parts[track_index + 1]
        except (ValueError, IndexError):
            raise ValueError("O link precisa apontar para uma faixa do Spotify.")

    if not re.fullmatch(r"[A-Za-z0-9]{22}", track_id):
        raise ValueError("O identificador da faixa no link não parece válido.")
    return "spotify:track:" + track_id


def spotify_request(method, path, body=None, token=None):
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = Request(
        SPOTIFY_API_URL + path,
        data=data,
        method=method,
        headers={
            "Authorization": "Bearer " + (token or get_access_token()),
            "Content-Type": "application/json",
        },
    )
    try:
        with urlopen(request, timeout=15) as response:
            response_body = response.read()
            return json.loads(response_body) if response_body else None
    except HTTPError as error:
        details = error.read().decode("utf-8", errors="replace")
        if error.code == 401:
            tokens.clear()
            raise RuntimeError("A autorização do Spotify expirou. Conecte o Spotify novamente.")
        if error.code == 403:
            raise RuntimeError(
                "O Spotify recusou o comando. Confirme que a conta tem Premium "
                "e que a faixa/dispositivo podem ser controlados."
            )
        if error.code == 404:
            raise RuntimeError(
                "O dispositivo não está disponível para reprodução. Abra o Spotify "
                "no notebook e atualize a lista de dispositivos."
            )
        raise RuntimeError("Spotify respondeu HTTP {}: {}".format(error.code, details))
    except URLError as error:
        raise RuntimeError("Não foi possível acessar a Web API do Spotify: {}".format(error.reason))


def get_access_token():
    if not tokens.get("access_token"):
        raise RuntimeError("Conecte primeiro a conta Spotify pelo navegador do notebook.")
    if time.time() < tokens["expires_at"] - 30:
        return tokens["access_token"]

    refresh_token = tokens.get("refresh_token")
    if not refresh_token:
        tokens.clear()
        raise RuntimeError("A autorização expirou. Conecte o Spotify novamente.")

    form = urlencode({
        "client_id": CLIENT_ID,
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
    }).encode("ascii")
    request = Request(
        SPOTIFY_TOKEN_URL,
        data=form,
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urlopen(request, timeout=15) as response:
            result = json.loads(response.read())
    except (HTTPError, URLError) as error:
        tokens.clear()
        raise RuntimeError("Não foi possível renovar a autorização do Spotify: {}".format(error))

    tokens["access_token"] = result["access_token"]
    tokens["expires_at"] = time.time() + result.get("expires_in", 3600)
    if result.get("refresh_token"):
        tokens["refresh_token"] = result["refresh_token"]
    return tokens["access_token"]


PAGE = r"""<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Spotify Playback POC</title>
  <style>
    body { font: 16px system-ui, sans-serif; max-width: 38rem; margin: 2rem auto; padding: 0 1rem; }
    h1 { font-size: 1.5rem; }
    label { display: block; margin-top: 1rem; font-weight: 600; }
    input, select, button { box-sizing: border-box; font: inherit; padding: .7rem; width: 100%; }
    button { margin-top: .75rem; cursor: pointer; }
    #message { min-height: 3rem; padding: .75rem; background: #f1f3f5; white-space: pre-wrap; }
    .hint { color: #555; font-size: .9rem; }
  </style>
</head>
<body>
  <h1>Spotify Playback POC</h1>
  <p id="status">Verificando conexão...</p>
  <div id="hostAuth" hidden>
    <p class="hint">No notebook, conecte a conta Spotify antes de usar o celular.</p>
    <button id="connect">Conectar Spotify neste notebook</button>
  </div>
  <label for="code">Código de acesso mostrado no terminal do notebook</label>
  <input id="code" inputmode="numeric" autocomplete="one-time-code" maxlength="6">
  <label for="device">Dispositivo Spotify para tocar</label>
  <select id="device"><option value="">Carregue dispositivos</option></select>
  <button id="refresh">Atualizar dispositivos</button>
  <label for="link">Link da faixa do Spotify</label>
  <input id="link" type="url" placeholder="https://open.spotify.com/track/...">
  <button id="play">Tocar no dispositivo selecionado</button>
  <p id="message" role="status"></p>
  <p class="hint">Use somente em uma rede Wi-Fi confiável. O código de acesso é válido até o servidor ser reiniciado.</p>
<script>
const $ = id => document.getElementById(id);
const isLoopback = location.hostname === "127.0.0.1";
if (isLoopback) $("hostAuth").hidden = false;

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...(options.headers || {}) }
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "Erro no servidor.");
  return data;
}

async function refreshDevices() {
  try {
    const data = await api("/api/devices");
    $("status").textContent = data.authorized
      ? "Spotify conectado. Escolha o dispositivo de reprodução."
      : "Spotify ainda não está conectado pelo notebook.";
    $("device").replaceChildren();
    for (const device of data.devices) {
      const option = document.createElement("option");
      option.value = device.id;
      option.disabled = device.is_restricted || !device.id;
      option.textContent = `${device.name} (${device.type})${device.is_active ? " — ativo" : ""}${device.is_restricted ? " — não controlável" : ""}`;
      if (device.type === "computer" && device.is_active && !device.is_restricted) option.selected = true;
      $("device").append(option);
    }
    if (!data.devices.length) {
      $("device").add(new Option("Nenhum dispositivo encontrado — abra o Spotify", ""));
    }
  } catch (error) {
    $("status").textContent = error.message;
  }
}

$("connect").addEventListener("click", () => { location.href = "/auth"; });
$("refresh").addEventListener("click", refreshDevices);
$("play").addEventListener("click", async () => {
  $("message").textContent = "Enviando comando...";
  try {
    const result = await api("/api/play", {
      method: "POST",
      body: JSON.stringify({
        code: $("code").value,
        link: $("link").value,
        device_id: $("device").value
      })
    });
    $("message").textContent = result.message;
  } catch (error) {
    $("message").textContent = error.message;
  }
});
refreshDevices();
</script>
</body>
</html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format_string, *args):
        print("{} - {}".format(self.address_string(), format_string % args))

    def send_json(self, status, value):
        payload = json.dumps(value).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def read_json(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 8192:
                raise ValueError("Corpo da requisição ausente ou muito grande.")
            return json.loads(self.rfile.read(length))
        except (ValueError, json.JSONDecodeError):
            raise ValueError("Envie um JSON válido.")

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/":
            payload = PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return

        if parsed.path == "/auth":
            if self.client_address[0] != "127.0.0.1":
                self.send_json(403, {"error": "Conecte a conta Spotify pelo navegador do notebook."})
                return
            if not CLIENT_ID:
                self.send_json(500, {"error": "Configure a variável SPOTIFY_CLIENT_ID no notebook."})
                return
            verifier = secrets.token_urlsafe(64)
            state = secrets.token_urlsafe(24)
            challenge = base64.urlsafe_b64encode(
                hashlib.sha256(verifier.encode("ascii")).digest()
            ).decode("ascii").rstrip("=")
            pending_auth.clear()
            pending_auth.update({"verifier": verifier, "state": state})
            query = urlencode({
                "client_id": CLIENT_ID,
                "response_type": "code",
                "redirect_uri": REDIRECT_URI,
                "scope": SCOPES,
                "state": state,
                "code_challenge_method": "S256",
                "code_challenge": challenge,
            })
            self.send_response(302)
            self.send_header("Location", SPOTIFY_AUTHORIZE_URL + "?" + query)
            self.end_headers()
            return

        if parsed.path == "/callback":
            if self.client_address[0] != "127.0.0.1":
                self.send_json(403, {"error": "Callback OAuth permitido somente no notebook."})
                return
            query = parse_qs(parsed.query)
            if query.get("error"):
                self.send_json(400, {"error": "A autorização foi recusada: " + query["error"][0]})
                return
            if not pending_auth or query.get("state", [None])[0] != pending_auth.get("state"):
                self.send_json(400, {"error": "Estado OAuth inválido ou expirado. Tente conectar novamente."})
                return
            code = query.get("code", [None])[0]
            form = urlencode({
                "client_id": CLIENT_ID,
                "grant_type": "authorization_code",
                "code": code or "",
                "redirect_uri": REDIRECT_URI,
                "code_verifier": pending_auth["verifier"],
            }).encode("ascii")
            request = Request(
                SPOTIFY_TOKEN_URL,
                data=form,
                method="POST",
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            try:
                with urlopen(request, timeout=15) as response:
                    result = json.loads(response.read())
            except (HTTPError, URLError) as error:
                pending_auth.clear()
                self.send_json(502, {"error": "Falha ao trocar o código OAuth: {}".format(error)})
                return
            tokens.clear()
            tokens.update({
                "access_token": result["access_token"],
                "refresh_token": result.get("refresh_token"),
                "expires_at": time.time() + result.get("expires_in", 3600),
            })
            pending_auth.clear()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(
                b"<meta charset='utf-8'><p>Spotify conectado. Volte para a tela do POC.</p>"
            )
            return

        if parsed.path == "/api/devices":
            if not tokens.get("access_token"):
                self.send_json(200, {"authorized": False, "devices": []})
                return
            try:
                result = spotify_request("GET", "/me/player/devices")
                devices = [
                    device for device in result.get("devices", [])
                    if device.get("id")
                ]
                self.send_json(200, {"authorized": True, "devices": devices})
            except RuntimeError as error:
                self.send_json(502, {"error": str(error)})
            return

        self.send_json(404, {"error": "Rota não encontrada."})

    def do_POST(self):
        if urlparse(self.path).path != "/api/play":
            self.send_json(404, {"error": "Rota não encontrada."})
            return
        try:
            payload = self.read_json()
            if not isinstance(payload, dict):
                raise ValueError("Envie um objeto JSON com código e link.")
            code = str(payload.get("code", ""))
            if not re.fullmatch(r"\d{6}", code) or not secrets.compare_digest(code, ACCESS_CODE):
                self.send_json(403, {"error": "Código de acesso incorreto."})
                return
            track_uri = extract_track_uri(payload.get("link", ""))
            device_id = payload.get("device_id", "")
            if not isinstance(device_id, str) or not device_id or len(device_id) > 256:
                raise ValueError("Selecione um dispositivo Spotify.")
            spotify_request(
                "PUT",
                "/me/player/play?" + urlencode({"device_id": device_id}),
                {"uris": [track_uri]},
            )
            self.send_json(200, {"message": "Comando enviado ao Spotify."})
        except ValueError as error:
            self.send_json(400, {"error": str(error)})
        except RuntimeError as error:
            self.send_json(502, {"error": str(error)})


def local_addresses():
    addresses = set()
    try:
        for result in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            address = result[4][0]
            if not address.startswith("127.") and not address.startswith("169.254."):
                addresses.add(address)
    except OSError:
        pass
    return sorted(addresses)


def main():
    if not CLIENT_ID:
        print("Defina SPOTIFY_CLIENT_ID antes de iniciar.")
        print("PowerShell: $env:SPOTIFY_CLIENT_ID = \"seu-client-id\"")
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print("POC disponível no notebook: http://127.0.0.1:{}/".format(PORT))
    for address in local_addresses():
        print("Acesso pelo celular: http://{}:{}/".format(address, PORT))
    print("Código de acesso para o celular: {}".format(ACCESS_CODE))
    print("Spotify redirect URI: {}".format(REDIRECT_URI))
    print("Pressione Ctrl+C para encerrar.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrando servidor.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
