"""
uploader.py — Publicación de Reels con la API de Instagram (Instagram Login).

Flujo de un Reel:
  1. Crear un contenedor (POST /{IG_ID}/media con media_type=REELS).
     - Subida directa: upload_type=resumable y luego se envía el archivo a
       rupload.facebook.com (el vídeo no pasa por ninguna URL pública).
     - Túnel: video_url = URL temporal servida desde tu PC (ver tunel.py).
  2. Esperar a que Instagram lo procese (GET /{CONTAINER_ID}?fields=status_code
     hasta FINISHED).
  3. Publicar (POST /{IG_ID}/media_publish con creation_id).

También se puede ejecutar suelto (hace llamadas REALES de solo lectura):
    python uploader.py --cuenta    # comprueba el identificador y muestra tu username
    python uploader.py --limite    # publicaciones usadas en las últimas 24 h

El identificador de acceso se envía siempre en cabeceras HTTP (nunca en la
URL) y nunca se imprime.
"""

import argparse
import json
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager

import requests

import config
from utils import (InstagramError, comprobar_respuesta, info, ok, aviso, error,
                   cabecera, barra_progreso, formato_bytes, formato_duracion,
                   es_error_token, guia_renovar_token)


# --- Peticiones con reintentos -------------------------------------------------

def _cabeceras():
    return {"Authorization": f"Bearer {config.ACCESS_TOKEN}"}


def _peticion(metodo, ruta, params=None, data=None, reintentar=True):
    """Llama a la Graph API. Reintenta ante fallos temporales o de red."""
    url = f"{config.API_BASE}/{ruta.lstrip('/')}"
    intentos = config.REINTENTOS + 1 if reintentar else 1
    for intento in range(1, intentos + 1):
        try:
            resp = requests.request(metodo, url, params=params, data=data,
                                    headers=_cabeceras(), timeout=config.TIMEOUT_HTTP)
            return comprobar_respuesta(resp)
        except requests.RequestException as e:
            fallo = InstagramError(f"Fallo de conexión con Instagram: "
                                   f"{type(e).__name__}", temporal=True)
        except InstagramError as e:
            fallo = e
        if not fallo.temporal or intento == intentos:
            raise fallo
        espera = 5 * 3 ** (intento - 1)  # 5 s, 15 s, 45 s
        aviso(f"Fallo temporal ({fallo}). Reintento {intento}/{intentos - 1} "
              f"en {espera} s...")
        time.sleep(espera)


# --- Cuenta y límites -----------------------------------------------------------

def obtener_cuenta():
    """
    GET /me -> {'user_id': ..., 'username': ...}. SOLO funciona con
    graph.instagram.com (identificadores de Instagram Login); con
    graph.facebook.com el campo user_id no existe.
    """
    return _peticion("GET", "me", params={"fields": "user_id,username"})


def comprobar_cuenta(ig_id):
    """
    GET /{IG_ID}?fields=username. Válido en graph.instagram.com y en
    graph.facebook.com: comprueba que el identificador funciona y tiene acceso
    a esa cuenta. Devuelve el username.
    """
    r = _peticion("GET", str(ig_id), params={"fields": "username"})
    return r.get("username")


def consultar_limite(ig_id):
    """Devuelve (usadas, total) en las últimas 24 h, o (None, None) si falla."""
    try:
        r = _peticion("GET", f"{ig_id}/content_publishing_limit",
                      params={"fields": "config,quota_usage"})
    except InstagramError as e:
        aviso(f"No se pudo consultar el límite diario: {e}")
        return None, None
    datos = (r.get("data") or [{}])[0]
    return datos.get("quota_usage"), (datos.get("config") or {}).get("quota_total")


# --- Comprobación local del vídeo -------------------------------------------------

def analizar_con_ffprobe(video):
    """Si ffprobe está instalado, devuelve duración, fps, ancho, alto y códecs."""
    exe = shutil.which("ffprobe")
    if not exe:
        return None
    try:
        salida = subprocess.run(
            [exe, "-v", "error", "-print_format", "json", "-show_format",
             "-show_streams", str(video)],
            capture_output=True, text=True, timeout=60,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        d = json.loads(salida.stdout or "{}")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), {})
    a = next((s for s in d.get("streams", []) if s.get("codec_type") == "audio"), {})
    fps = None
    try:
        num, den = (v.get("avg_frame_rate") or "0/0").split("/")
        fps = float(num) / float(den) if float(den) else None
    except ValueError:
        pass
    try:
        duracion = float(d.get("format", {}).get("duration"))
    except (TypeError, ValueError):
        duracion = None
    return {"duracion": duracion, "fps": fps, "ancho": v.get("width"),
            "alto": v.get("height"), "vcodec": v.get("codec_name"),
            "acodec": a.get("codec_name")}


def validar_video(video):
    """
    Comprueba el vídeo según los requisitos de Reels.
    Devuelve (tamaño, avisos). Lanza InstagramError si no se puede subir.
    """
    if not video.is_file():
        raise InstagramError(f"No existe el vídeo: {video}")
    if video.suffix.lower() not in config.ALLOWED_EXTENSIONS:
        raise InstagramError(f"Formato no admitido ({video.suffix}). Usa .mp4 o .mov.")
    tamano = video.stat().st_size
    if tamano == 0:
        raise InstagramError(f"El vídeo está vacío: {video.name}")
    if tamano > config.MAX_VIDEO_BYTES:
        raise InstagramError(f"El vídeo pesa {formato_bytes(tamano)} y el máximo para "
                             f"Reels es {formato_bytes(config.MAX_VIDEO_BYTES)}.")

    avisos = []
    datos = analizar_con_ffprobe(video)
    if datos is None:  # sin ffprobe: Instagram lo validará al procesar
        return tamano, avisos, None
    dur = datos["duracion"]
    if dur is not None and dur < config.MIN_DURACION_SEC:
        raise InstagramError(f"El vídeo dura {dur:.1f} s y el mínimo son "
                             f"{config.MIN_DURACION_SEC} s.")
    if dur is not None and dur > config.MAX_DURACION_SEC:
        raise InstagramError(f"El vídeo dura {formato_duracion(dur)} y el máximo "
                             "son 15:00.")
    if datos["fps"] and not (config.MIN_FPS - 0.5 <= datos["fps"] <= config.MAX_FPS + 0.5):
        avisos.append(f"{datos['fps']:.1f} fps: Reels admite de 23 a 60 fps.")
    if datos["ancho"] and datos["ancho"] > config.MAX_ANCHO_PX:
        avisos.append(f"Ancho de {datos['ancho']} px: el máximo es 1920 px.")
    if datos["vcodec"] and datos["vcodec"] not in ("h264", "hevc"):
        avisos.append(f"Códec de vídeo {datos['vcodec']}: Reels pide H.264 o HEVC.")
    if datos["acodec"] and datos["acodec"] != "aac":
        avisos.append(f"Códec de audio {datos['acodec']}: Reels pide AAC.")
    return tamano, avisos, datos


# --- Contenedor -------------------------------------------------------------------

THUMB_OFFSET_MS = 1000      # si no se puede usar portada.jpg: fotograma de 1 s (gancho completo)
PORTADA_MAX_BYTES = 8 * 1024 * 1024   # límite de Meta para la portada de un Reel (JPEG)


def validar_portada(portada):
    """Comprobación local de portada.jpg. Devuelve (válida, motivo, detalle)."""
    try:
        tamano = portada.stat().st_size
        with open(portada, "rb") as f:
            cabecera_jpg = f.read(3)
    except OSError as e:
        return False, f"no se puede leer ({e})", ""
    if portada.suffix.lower() not in (".jpg", ".jpeg") or cabecera_jpg != b"\xff\xd8\xff":
        return False, "no es un JPEG", ""
    if tamano > PORTADA_MAX_BYTES:
        return False, f"pesa {formato_bytes(tamano)} (máx. 8 MB)", ""
    detalle = formato_bytes(tamano)
    if shutil.which("ffprobe"):
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                            "-show_entries", "stream=width,height", "-of", "csv=p=0",
                            str(portada)], capture_output=True, text=True)
        try:
            ancho, alto = (int(x) for x in r.stdout.strip().split(",")[:2])
            detalle += f", {ancho}x{alto}"
            if abs(ancho / alto - 9 / 16) > 0.02:
                detalle += " (no es 9:16: Instagram la recortará)"
        except ValueError:
            pass
    return True, "", detalle


def _params_reel(caption, prueba, portada_url=None, thumb_offset=None):
    params = {"media_type": "REELS", "caption": caption,
              "share_to_feed": "true" if config.SHARE_TO_FEED else "false"}
    # Sin música por script: no se envía audio_name.
    if prueba:
        params["trial_params"] = json.dumps(
            {"graduation_strategy": config.TRIAL_STRATEGY})
    # Portada: sin portada.jpg no se envía nada (igual que antes)
    if portada_url:
        params["cover_url"] = portada_url
    elif thumb_offset is not None:
        params["thumb_offset"] = str(int(thumb_offset))
    return params


def crear_contenedor_directo(ig_id, caption, prueba, portada_url=None, thumb_offset=None):
    """Contenedor para subida directa. Devuelve (container_id, uri_de_subida)."""
    params = _params_reel(caption, prueba, portada_url, thumb_offset)
    params["upload_type"] = "resumable"
    r = _peticion("POST", f"{ig_id}/media", data=params)
    if not r.get("id") or not r.get("uri"):
        raise InstagramError("Instagram no devolvió la dirección de subida directa "
                             f"(respuesta: {str(r)[:200]}).")
    return r["id"], r["uri"]


def crear_contenedor_url(ig_id, video_url, caption, prueba, portada_url=None,
                         thumb_offset=None):
    params = _params_reel(caption, prueba, portada_url, thumb_offset)
    params["video_url"] = video_url
    r = _peticion("POST", f"{ig_id}/media", data=params)
    if not r.get("id"):
        raise InstagramError(f"Instagram no devolvió el contenedor: {str(r)[:200]}")
    return r["id"]


class _LectorConProgreso:
    """Lee el archivo por bloques mostrando una barra de progreso."""

    def __init__(self, ruta, tamano):
        self.f = open(ruta, "rb")
        self.tamano = tamano
        self.leido = 0
        self.mostrado = -1

    def __len__(self):
        return self.tamano

    def read(self, n=-1):
        datos = self.f.read(n if n and n > 0 else 1024 * 1024)
        self.leido += len(datos)
        # Refrescamos la barra cada ~1 MB (y al final), no en cada bloque
        if self.leido != self.mostrado and (
                self.leido - self.mostrado >= 1024 * 1024 or self.leido >= self.tamano):
            self.mostrado = self.leido
            barra_progreso(min(self.leido, self.tamano), self.tamano)
        return datos

    def close(self):
        self.f.close()


def subir_archivo_directo(uri, video, tamano):
    """Envía el archivo a rupload.facebook.com (subida directa)."""
    cabeceras = {"Authorization": f"OAuth {config.ACCESS_TOKEN}",
                 "offset": "0", "file_size": str(tamano)}
    for intento in range(1, config.REINTENTOS + 2):
        lector = _LectorConProgreso(video, tamano)
        try:
            resp = requests.post(uri, data=lector, headers=cabeceras,
                                 timeout=config.TIMEOUT_SUBIDA)
            r = comprobar_respuesta(resp)
            if r.get("success") is False:
                raise InstagramError(f"La subida directa falló: {r.get('message', r)}")
            return
        except requests.RequestException as e:
            fallo = InstagramError(f"Fallo de conexión subiendo el vídeo: "
                                   f"{type(e).__name__}", temporal=True)
        except InstagramError as e:
            fallo = e
        finally:
            lector.close()
        print()
        if not fallo.temporal or intento > config.REINTENTOS:
            raise fallo
        aviso(f"{fallo} Reintentando la subida ({intento}/{config.REINTENTOS})...")
        time.sleep(10 * intento)


# --- Estado y publicación ----------------------------------------------------------

def consultar_estado(container_id):
    r = _peticion("GET", container_id, params={"fields": "status_code,status"})
    return r.get("status_code"), r.get("status")


def esperar_procesado(container_id):
    """Espera a que el contenedor esté FINISHED. Lanza InstagramError si no."""
    limite = time.time() + config.STATUS_TIMEOUT_SEC
    ultimo = None
    while True:
        estado, detalle = consultar_estado(container_id)
        if estado != ultimo:
            info(f"Estado: {estado}")
            ultimo = estado
        if estado in ("FINISHED", "PUBLISHED"):
            return estado
        if estado == "ERROR":
            raise InstagramError(f"Instagram no pudo procesar el vídeo: {detalle or 'sin detalle'}. "
                                 "Revisa formato (MP4 H.264 + AAC), duración y tamaño.")
        if estado == "EXPIRED":
            raise InstagramError("El contenedor ha caducado sin publicarse.")
        if time.time() > limite:
            raise InstagramError(
                f"Instagram no terminó de procesar el vídeo en "
                f"{config.STATUS_TIMEOUT_SEC // 60} min (último estado: {estado}). "
                "No se ha publicado.", temporal=True)
        time.sleep(config.STATUS_POLL_INTERVAL_SEC)


def publicar(ig_id, container_id):
    """
    POST /{IG_ID}/media_publish. Si falla, comprobamos si en realidad se publicó
    (para no publicar dos veces). Devuelve el ID de la publicación (o None).
    """
    for intento in range(1, config.REINTENTOS + 2):
        try:
            r = _peticion("POST", f"{ig_id}/media_publish",
                          data={"creation_id": container_id}, reintentar=False)
            return r.get("id")
        except InstagramError as e:
            fallo = e
        # ¿Se publicó pese al error?
        try:
            estado, _ = consultar_estado(container_id)
            if estado == "PUBLISHED":
                return None
        except InstagramError:
            pass
        if not fallo.temporal or intento > config.REINTENTOS:
            raise fallo
        aviso(f"Fallo temporal al publicar ({fallo}). Reintento en {15 * intento} s...")
        time.sleep(15 * intento)


def info_publicacion(media_id):
    try:
        return _peticion("GET", media_id,
                         params={"fields": "permalink,media_product_type"})
    except InstagramError:
        return {}


# --- Flujo completo ------------------------------------------------------------------

# Errores en los que NO tiene sentido probar el túnel (no es culpa del método)
_NO_REPETIR_CODIGOS = {190, 4, 17, 32, 613, 368}
_NO_REPETIR_SUBCODIGOS = {33, 2207042, 2207050}


def _es_definitivo(e):
    """Errores que no se arreglan cambiando de método ni quitando la portada."""
    return e.codigo in _NO_REPETIR_CODIGOS or e.subcodigo in _NO_REPETIR_SUBCODIGOS


@contextmanager
def _portada_publica(portada):
    """
    URL pública TEMPORAL de portada.jpg (túnel de cloudflared), porque Meta descarga
    cover_url de un servidor público. Da None (y avisa) si no hay portada o no se puede.
    """
    if not portada:
        yield None
        return
    if not config.cloudflared_disponible():
        aviso(f"Sin cloudflared no puedo dar una URL a la portada: se usará el fotograma "
              f"de {THUMB_OFFSET_MS} ms.")
        yield None
        return
    from tunel import TunelTemporal
    tunel = TunelTemporal(portada)
    try:
        url = tunel.__enter__()
    except InstagramError as e:
        aviso(f"No se pudo abrir la URL temporal de la portada ({e}): se usará el "
              f"fotograma de {THUMB_OFFSET_MS} ms.")
        yield None
        return
    try:
        info("Portada: URL temporal abierta (se cierra al terminar este vídeo).")
        yield url
    finally:
        tunel.__exit__(None, None, None)


def _crear_con_portada(crear, portada_url):
    """Crea el contenedor con cover_url; si Instagram lo rechaza, usa thumb_offset."""
    if portada_url:
        try:
            return crear(portada_url=portada_url)
        except InstagramError as e:
            if _es_definitivo(e):
                raise
            aviso(f"Instagram no aceptó la portada ({e}): se usará el fotograma de "
                  f"{THUMB_OFFSET_MS} ms.")
    return crear(thumb_offset=THUMB_OFFSET_MS)


def _via_directa(ig_id, video, tamano, caption, prueba, portada=None):
    """Devuelve (container_id, ya_procesado)."""
    info("Método: subida directa desde tu PC (sin URL pública).")
    if not portada:
        container_id, uri = crear_contenedor_directo(ig_id, caption, prueba)
        info(f"Contenedor creado: {container_id}")
        subir_archivo_directo(uri, video, tamano)
        ok("Archivo enviado. Esperando a que Instagram lo procese...")
        return container_id, False
    with _portada_publica(portada) as portada_url:
        container_id, uri = _crear_con_portada(
            lambda **k: crear_contenedor_directo(ig_id, caption, prueba, **k), portada_url)
        info(f"Contenedor creado: {container_id}")
        subir_archivo_directo(uri, video, tamano)
        ok("Archivo enviado. Esperando a que Instagram lo procese...")
        if portada_url:
            # La URL de la portada debe seguir viva hasta que Instagram termine
            esperar_procesado(container_id)
            return container_id, True
    return container_id, False


def _via_tunel(ig_id, video, caption, prueba, portada=None):
    from tunel import TunelTemporal
    info("Método: URL temporal con cloudflared (se cierra al terminar).")
    with TunelTemporal(video) as url, _portada_publica(portada) as portada_url:
        if portada:
            container_id = _crear_con_portada(
                lambda **k: crear_contenedor_url(ig_id, url, caption, prueba, **k),
                portada_url)
        else:
            container_id = crear_contenedor_url(ig_id, url, caption, prueba)
        info(f"Contenedor creado: {container_id}")
        info("Esperando a que Instagram descargue y procese el vídeo...")
        # El túnel debe seguir abierto hasta que Instagram termine de procesarlo
        esperar_procesado(container_id)
    ok("Túnel cerrado: la URL temporal ya no existe.")
    return container_id


def publicar_reel(ig_id, video, caption, prueba=False, portada=None):
    """
    Publica un Reel completo. Devuelve dict con media_id y permalink.
    Lanza InstagramError si algo falla (y en ese caso NO se ha publicado,
    salvo que el mensaje diga lo contrario).
    portada: ruta de portada.jpg o None. Sin portada, todo funciona como antes;
    si la portada da problemas, se avisa y se publica sin ella.
    """
    tamano, _, _ = validar_video(video)
    if portada:
        valida, motivo, _ = validar_portada(portada)
        if not valida:
            aviso(f"La portada {portada.name} no vale ({motivo}): se publica sin ella.")
            portada = None
    try:
        container_id = _contenedor_procesado(ig_id, video, tamano, caption, prueba, portada)
    except InstagramError as e:
        if not portada or _es_definitivo(e):
            raise
        aviso(f"Con portada no ha funcionado ({e}). Reintento SIN portada, como antes...")
        container_id = _contenedor_procesado(ig_id, video, tamano, caption, prueba, None)

    ok("Vídeo procesado. Publicando...")
    media_id = publicar(ig_id, container_id)
    datos = info_publicacion(media_id) if media_id else {}
    return {"media_id": media_id, "container_id": container_id,
            "permalink": datos.get("permalink"),
            "tipo": datos.get("media_product_type")}


def _contenedor_procesado(ig_id, video, tamano, caption, prueba, portada):
    """Crea el contenedor (directa y, si falla, túnel) y espera a FINISHED. Devuelve su id."""
    modo = config.UPLOAD_MODE
    container_id = None
    procesado = False

    if modo in ("auto", "directa"):
        try:
            container_id, procesado = _via_directa(ig_id, video, tamano, caption, prueba,
                                                   portada)
        except InstagramError as e:
            no_repetir = _es_definitivo(e)
            if modo == "directa" or no_repetir:
                raise
            if not config.cloudflared_disponible():
                raise InstagramError(
                    f"La subida directa falló ({e}) y no está instalado cloudflared "
                    "para usar la URL temporal. Mira el README.")
            aviso(f"La subida directa no funcionó: {e}")
            aviso("Probando con la URL temporal (túnel)...")
            container_id = None

    if container_id is None:
        container_id = _via_tunel(ig_id, video, caption, prueba, portada)
        procesado = True

    if not procesado:
        esperar_procesado(container_id)
    return container_id


# --- Uso suelto: comprobar cuenta y límite ---------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Utilidades de solo lectura de la API de Instagram.")
    parser.add_argument("--cuenta", action="store_true",
                        help="comprueba el identificador con INSTAGRAM_ACCOUNT_ID y muestra el username (sin ID en el .env y con graph.instagram.com, muestra el user_id)")
    parser.add_argument("--limite", action="store_true",
                        help="muestra las publicaciones por API usadas en las últimas 24 h")
    args = parser.parse_args()
    if not (args.cuenta or args.limite):
        parser.print_help()
        return 0

    # --cuenta funciona sin INSTAGRAM_ACCOUNT_ID solo con graph.instagram.com
    necesita_cuenta = args.limite or config.API_HOST != "graph.instagram.com"
    problemas = config.validate(necesita_cuenta=necesita_cuenta)
    if problemas:
        for p in problemas:
            error(p)
        if args.cuenta and not config.ACCOUNT_ID:
            info("Con graph.facebook.com el ID no se puede pedir a /me: cópialo del "
                 "panel de Meta (paso 'Genera identificadores de acceso', debajo de "
                 "tu cuenta) y ponlo en INSTAGRAM_ACCOUNT_ID.")
        return 1

    try:
        if args.cuenta:
            cabecera("Tu cuenta de Instagram")
            if config.ACCOUNT_ID:
                # Usamos el ID del .env y solo comprobamos que el identificador vale
                username = comprobar_cuenta(config.ACCOUNT_ID)
                ok(f"Identificador válido. Usuario: @{username or '?'}")
            else:
                r = obtener_cuenta()
                ok(f"Usuario: @{r.get('username', '?')}")
                info(f"user_id: {r.get('user_id', '?')}")
                info("Copia ese número en INSTAGRAM_ACCOUNT_ID del archivo .env.")
        if args.limite:
            cabecera("Límite de publicación (últimas 24 h)")
            usadas, total = consultar_limite(config.ACCOUNT_ID)
            if usadas is not None:
                info(f"Usadas: {usadas} de {total if total else '?'}")
        print()
        return 0
    except InstagramError as e:
        error(str(e))
        if es_error_token(e):
            guia_renovar_token()
        if e.codigo == 190 and config.API_HOST == "graph.instagram.com":
            info("Si tu identificador NO es del tipo 'Instagram Login', prueba "
                 "INSTAGRAM_API_HOST=graph.facebook.com en el .env (mira el README).")
        if e.fbtrace_id:
            info(f"fbtrace_id (útil para soporte de Meta): {e.fbtrace_id}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
