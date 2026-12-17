"""
tunel.py — URL pública TEMPORAL para un solo vídeo, servida desde tu PC.

Cómo funciona:
  1. Arranca un mini servidor web en 127.0.0.1 (solo tu PC) que sirve ÚNICAMENTE
     ese .mp4, en una ruta aleatoria imposible de adivinar.
  2. Lanza "cloudflared tunnel --url ..." (Cloudflare Quick Tunnel: gratis, sin
     cuenta), que da una URL https://xxxx.trycloudflare.com aleatoria.
  3. Instagram descarga el vídeo desde esa URL.
  4. Al salir del bloque "with", se cierran el túnel y el servidor: la URL deja
     de existir. El vídeo nunca se guarda en servidores de terceros.

Uso:
    with TunelTemporal(ruta_video) as url:
        ...  # crear contenedor con video_url=url y esperar a FINISHED
"""

import re
import secrets
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote

import requests

import config
from utils import InstagramError, info

PATRON_URL = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
ESPERA_URL_SEC = 45        # máximo esperando a que cloudflared dé la URL
ESPERA_DNS_SEC = 90        # máximo esperando a que la URL responda
BLOQUE = 1024 * 1024


def _crear_handler(ruta_publica, video):
    tamano = video.stat().st_size
    # Sirve el .mp4 del Reel o, para la portada, un .jpg
    tipo = "image/jpeg" if video.suffix.lower() in (".jpg", ".jpeg") else "video/mp4"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # silencioso
            pass

        def _rango(self):
            """Soporta 'Range: bytes=inicio-fin' (un solo rango)."""
            m = re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range", ""))
            if not m or (not m.group(1) and not m.group(2)):
                return None
            if m.group(1):
                inicio = int(m.group(1))
                fin = int(m.group(2)) if m.group(2) else tamano - 1
            else:  # sufijo: últimos N bytes
                inicio, fin = max(0, tamano - int(m.group(2))), tamano - 1
            if inicio >= tamano or inicio > fin:
                return "invalido"
            return inicio, min(fin, tamano - 1)

        def _responder(self, con_cuerpo):
            if self.path.split("?", 1)[0] != ruta_publica:
                self.send_error(404)
                return
            rango = self._rango()
            if rango == "invalido":
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{tamano}")
                self.end_headers()
                return
            inicio, fin = rango if rango else (0, tamano - 1)
            self.send_response(206 if rango else 200)
            self.send_header("Content-Type", tipo)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(fin - inicio + 1))
            if rango:
                self.send_header("Content-Range", f"bytes {inicio}-{fin}/{tamano}")
            self.end_headers()
            if not con_cuerpo:
                return
            try:
                with open(video, "rb") as f:
                    f.seek(inicio)
                    restante = fin - inicio + 1
                    while restante > 0:
                        datos = f.read(min(BLOQUE, restante))
                        if not datos:
                            break
                        self.wfile.write(datos)
                        restante -= len(datos)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_GET(self):
            self._responder(True)

        def do_HEAD(self):
            self._responder(False)

    return Handler


class TunelTemporal:
    def __init__(self, video):
        self.video = video
        self.servidor = None
        self.proceso = None
        self._url_base = None
        self._salida = []

    def __enter__(self):
        exe = config.cloudflared_disponible()
        if not exe:
            raise InstagramError("No se encuentra cloudflared, necesario para la URL "
                                 "temporal. Instálalo (mira el README) o pon su ruta "
                                 "en CLOUDFLARED_PATH del .env.")

        # 1) Servidor local solo para este archivo, en una ruta aleatoria
        ruta_publica = f"/{secrets.token_urlsafe(24)}/{quote(self.video.name)}"
        self.servidor = ThreadingHTTPServer(
            ("127.0.0.1", 0), _crear_handler(ruta_publica, self.video))
        puerto = self.servidor.server_address[1]
        threading.Thread(target=self.servidor.serve_forever, daemon=True).start()

        # 2) Túnel de Cloudflare hacia ese puerto
        try:
            self.proceso = subprocess.Popen(
                [exe, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{puerto}"],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as e:
            self.__exit__(None, None, None)
            raise InstagramError(f"No se pudo ejecutar cloudflared: {e}")
        threading.Thread(target=self._leer_salida, daemon=True).start()

        limite = time.time() + ESPERA_URL_SEC
        while not self._url_base and time.time() < limite:
            if self.proceso.poll() is not None:
                break
            time.sleep(0.5)
        if not self._url_base:
            ultimas = " | ".join(self._salida[-3:])
            self.__exit__(None, None, None)
            raise InstagramError("cloudflared no devolvió una URL temporal. "
                                 f"Últimos mensajes: {ultimas}", temporal=True)

        url = self._url_base + ruta_publica
        info("Túnel temporal abierto (se cerrará al terminar este vídeo).")

        # 3) Esperamos a que la URL nueva sea accesible desde Internet
        limite = time.time() + ESPERA_DNS_SEC
        while True:
            try:
                r = requests.head(url, timeout=10)
                if r.status_code == 200:
                    break
            except requests.RequestException:
                pass
            if time.time() > limite:
                self.__exit__(None, None, None)
                raise InstagramError("La URL temporal no respondió a tiempo.",
                                     temporal=True)
            time.sleep(3)
        return url

    def _leer_salida(self):
        for linea in self.proceso.stdout:
            linea = linea.strip()
            self._salida.append(linea)
            if not self._url_base:
                m = PATRON_URL.search(linea)
                if m and "api.trycloudflare.com" not in m.group(0):
                    self._url_base = m.group(0)

    def __exit__(self, *exc):
        if self.proceso and self.proceso.poll() is None:
            self.proceso.terminate()
            try:
                self.proceso.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proceso.kill()
        if self.servidor:
            self.servidor.shutdown()
            self.servidor.server_close()
        self.proceso = self.servidor = None
        return False
