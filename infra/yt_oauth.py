#!/usr/bin/env python3
"""Autoriza (una sola vez) la lectura de métricas del canal y guarda el refresh token en el .env del VPS.

Solo biblioteca estándar. El token nunca se imprime: va directo al .env.

Uso, desde tu computadora:
  1. ssh -L 8765:127.0.0.1:8765 root@<VPS>
  2. en el VPS: python3 /opt/dichoyhecho/infra/yt_oauth.py            (métricas, solo lectura)
              python3 /opt/dichoyhecho/infra/yt_oauth.py --upload   (publicador, solo subir videos)
  3. abrir en tu navegador el enlace que imprime, elegir la cuenta/canal Dicho y Hecho y aceptar.

Requiere YOUTUBE_OAUTH_CLIENT_ID y YOUTUBE_OAUTH_CLIENT_SECRET en el .env (cliente OAuth "App de escritorio").
"""

import http.server
import json
import secrets
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ENV = Path(__file__).resolve().parent.parent / ".env"
PORT = 8765
REDIRECT = f"http://127.0.0.1:{PORT}/"
UPLOAD = "--upload" in sys.argv
# Métricas: solo lectura. Con --upload: token aparte, solo para subir videos (publicador).
SCOPES = ("https://www.googleapis.com/auth/youtube.upload" if UPLOAD else
          "https://www.googleapis.com/auth/youtube.readonly https://www.googleapis.com/auth/yt-analytics.readonly")
KEY = "YT_UPLOAD_REFRESH_TOKEN" if UPLOAD else "YT_ANALYTICS_REFRESH_TOKEN"


def read_env() -> dict:
    out = {}
    for line in ENV.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def write_token(token: str) -> None:
    lines = [ln for ln in ENV.read_text().splitlines() if not ln.startswith(f"{KEY}=")]
    lines.append(f"{KEY}={token}")
    ENV.write_text("\n".join(lines) + "\n")


def main() -> None:
    env = read_env()
    cid, secret = env.get("YOUTUBE_OAUTH_CLIENT_ID"), env.get("YOUTUBE_OAUTH_CLIENT_SECRET")
    if not cid or not secret:
        sys.exit(f"Faltan YOUTUBE_OAUTH_CLIENT_ID / YOUTUBE_OAUTH_CLIENT_SECRET en {ENV}")
    state = secrets.token_urlsafe(16)
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": cid, "redirect_uri": REDIRECT, "response_type": "code", "scope": SCOPES,
        "access_type": "offline", "prompt": "consent", "state": state})
    print("Abrí este enlace en tu navegador (con el túnel ssh -L 8765 abierto):\n\n" + url + "\n")
    result = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
            ok = q.get("state", [""])[0] == state and "code" in q
            result["code"] = q["code"][0] if ok else None
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write("Listo, podés cerrar esta pestaña.".encode() if ok else b"Error: estado invalido")

        def log_message(self, *args):  # no registrar la URL con el código
            pass

    with http.server.HTTPServer(("127.0.0.1", PORT), Handler) as srv:
        srv.handle_request()
    if not result.get("code"):
        sys.exit("No llegó un código válido. Volvé a correr el script.")
    body = urllib.parse.urlencode({"code": result["code"], "client_id": cid, "client_secret": secret,
                                   "redirect_uri": REDIRECT, "grant_type": "authorization_code"}).encode()
    with urllib.request.urlopen("https://oauth2.googleapis.com/token", body) as r:
        token = json.load(r).get("refresh_token")
    if not token:
        sys.exit("Google no devolvió refresh token. Revocá el acceso en myaccount.google.com/permissions y reintentá.")
    write_token(token)
    print(f"Refresh token guardado en {ENV} ({KEY}). Recreá los contenedores: docker compose up -d")


if __name__ == "__main__":
    main()
