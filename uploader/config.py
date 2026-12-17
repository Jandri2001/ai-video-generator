"""
config.py — Lectura de la configuración desde el archivo .env.

El identificador de acceso NUNCA se escribe en el código ni se imprime: se lee
de variables de entorno cargadas desde .env (que está excluido en .gitignore).
"""

import os
import shutil
from pathlib import Path

from dotenv import load_dotenv

# Carpeta raíz del proyecto (donde está este archivo)
BASE_DIR = Path(__file__).resolve().parent

# Cargamos el .env de la carpeta del proyecto, aunque se ejecute desde otro sitio
load_dotenv(BASE_DIR / ".env")


def _bool(nombre, defecto):
    valor = os.getenv(nombre, "").strip().lower()
    if not valor:
        return defecto
    return valor in ("1", "true", "si", "sí", "yes", "on")


def _int(nombre, defecto):
    try:
        return int(os.getenv(nombre, "").strip() or defecto)
    except ValueError:
        return defecto


# --- Credenciales (las pones TÚ a mano en el .env) ----------------------------
ACCESS_TOKEN = os.getenv("INSTAGRAM_ACCESS_TOKEN", "").strip()
ACCOUNT_ID = os.getenv("INSTAGRAM_ACCOUNT_ID", "").strip()

# --- API ---------------------------------------------------------------------
# Con "Instagram API with Instagram Login" (configuración unificada) Meta indica
# que todos los endpoints van por graph.instagram.com.
API_HOST = (os.getenv("INSTAGRAM_API_HOST", "").strip()
            or "graph.instagram.com").replace("https://", "").strip("/")
API_VERSION = os.getenv("INSTAGRAM_API_VERSION", "").strip() or "v27.0"
API_BASE = f"https://{API_HOST}/{API_VERSION}"

# --- Cómo llega el vídeo a Instagram -----------------------------------------
#   "auto"    -> intenta la subida directa desde el PC; si Meta la rechaza,
#                usa el túnel temporal de cloudflared.
#   "directa" -> solo subida directa (upload_type=resumable).
#   "tunel"   -> solo túnel temporal (video_url servida desde tu PC).
UPLOAD_MODE = os.getenv("INSTAGRAM_UPLOAD_MODE", "auto").strip().lower() or "auto"
CLOUDFLARED = os.getenv("CLOUDFLARED_PATH", "").strip() or "cloudflared"

# --- Opciones de publicación --------------------------------------------------
# true  -> el Reel aparece en el feed y en la pestaña Reels
# false -> solo en la pestaña Reels
SHARE_TO_FEED = _bool("INSTAGRAM_SHARE_TO_FEED", True)
# Reel de prueba (trial reel): solo se muestra a quien NO te sigue.
TRIAL_REEL = _bool("INSTAGRAM_TRIAL_REEL", False)
# MANUAL -> lo "gradúas" tú desde la app; SS_PERFORMANCE -> automático si va bien
TRIAL_STRATEGY = (os.getenv("INSTAGRAM_TRIAL_STRATEGY", "").strip().upper()
                  or "MANUAL")

# --- Cola de subida automática (cola.py) -------------------------------------
COLA_VIDEOS_DIR = Path(os.getenv(
    "INSTAGRAM_COLA_VIDEOS",
    str(BASE_DIR / "cola" / "videos"),
).strip())
COLA_SUBIDOS_NOMBRE = "subidos"
# Cola de los vídeos de generator (python cola.py --curiosidades ...).
# Los copia ahí "python main.py --lote N" del proyecto generator.
COLA_CURIOSIDADES_DIR = Path(os.getenv(
    "INSTAGRAM_COLA_CURIOSIDADES",
    str(BASE_DIR / "cola-curiosidades" / "videos"),
).strip())
# Carpeta "salida" del proyecto generator. Cuando un vídeo de
# --curiosidades se publica bien, su carpeta de salida (mismo nombre) se mueve
# a salida\_subidos. Si está vacía, no se toca nada en salida.
_salida = os.getenv("CURIOSIDADES_SALIDA", "").strip()
CURIOSIDADES_SALIDA = Path(_salida).expanduser() if _salida else None
SALIDA_SUBIDOS_NOMBRE = "_subidos"

# --- Subida en tandas (cola.py --tanda N) ---------------------------------------
# Minutos de espera entre un Reel y el siguiente dentro de una tanda
ESPERA_TANDA_MINUTOS = _int("INSTAGRAM_ESPERA_TANDA_MINUTOS", 5)
TANDA_MAX = 10                      # tope de vídeos por tanda

# --- Caducidad del identificador ----------------------------------------------
# Fecha (AAAA-MM-DD) en la que pegaste el identificador en el .env. Es opcional
# y NO es secreta: solo sirve para avisarte antes de que caduque (dura 60 días).
TOKEN_FECHA = os.getenv("INSTAGRAM_TOKEN_FECHA", "").strip()
TOKEN_DIAS = 60

# --- Límites de Reels (documentación oficial de Meta) ------------------------
MB = 1024 * 1024
MAX_VIDEO_BYTES = 300 * MB          # 300 MB
MIN_DURACION_SEC = 3
MAX_DURACION_SEC = 15 * 60          # 15 minutos
MIN_FPS, MAX_FPS = 23, 60
MAX_ANCHO_PX = 1920
MAX_CAPTION = 2200                  # caracteres del texto
MAX_HASHTAGS = 30
ALLOWED_EXTENSIONS = {".mp4", ".mov"}

# --- Esperas y reintentos ------------------------------------------------------
STATUS_POLL_INTERVAL_SEC = _int("INSTAGRAM_POLL_SEGUNDOS", 15)
STATUS_TIMEOUT_SEC = _int("INSTAGRAM_TIMEOUT_MINUTOS", 10) * 60
REINTENTOS = 3                      # reintentos ante fallos temporales
TIMEOUT_HTTP = 60                   # segundos por petición normal
TIMEOUT_SUBIDA = 30 * 60            # segundos para subir el archivo


def cloudflared_disponible():
    """Devuelve la ruta de cloudflared si se encuentra, o None."""
    if Path(CLOUDFLARED).is_file():
        return str(Path(CLOUDFLARED))
    return shutil.which(CLOUDFLARED)


def validate(necesita_cuenta=True):
    """Comprueba que el .env está relleno. Devuelve lista de problemas."""
    problems = []
    if not ACCESS_TOKEN or ACCESS_TOKEN.lower().startswith("pega_"):
        problems.append("Falta INSTAGRAM_ACCESS_TOKEN en el archivo .env")
    elif any(c.isspace() for c in ACCESS_TOKEN) or ACCESS_TOKEN[0] in "\"'":
        problems.append("INSTAGRAM_ACCESS_TOKEN tiene espacios o comillas: pégalo "
                        "tal cual, sin comillas, en una sola línea")
    if necesita_cuenta:
        if not ACCOUNT_ID:
            problems.append("Falta INSTAGRAM_ACCOUNT_ID en el .env (sácalo con "
                            "'python uploader.py --cuenta')")
        elif not ACCOUNT_ID.isdigit():
            problems.append("INSTAGRAM_ACCOUNT_ID debe ser solo números")
    if UPLOAD_MODE not in ("auto", "directa", "tunel"):
        problems.append("INSTAGRAM_UPLOAD_MODE debe ser 'auto', 'directa' o 'tunel'")
    if UPLOAD_MODE == "tunel" and not cloudflared_disponible():
        problems.append("INSTAGRAM_UPLOAD_MODE=tunel pero no se encuentra cloudflared "
                        "(mira el README o pon CLOUDFLARED_PATH en el .env)")
    if TRIAL_STRATEGY not in ("MANUAL", "SS_PERFORMANCE"):
        problems.append("INSTAGRAM_TRIAL_STRATEGY debe ser 'MANUAL' o 'SS_PERFORMANCE'")
    return problems
