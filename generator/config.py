"""
config.py — Configuración leída del archivo .env.

Las claves de API SOLO se leen de variables de entorno cargadas desde .env
(excluido en .gitignore). Nunca se escriben en el código ni se imprimen.
"""

import os
import shutil
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _txt(nombre, defecto=""):
    return os.getenv(nombre, "").strip() or defecto


def _num(nombre, defecto):
    try:
        return float(os.getenv(nombre, "").strip().replace(",", ".") or defecto)
    except ValueError:
        return defecto


def _bool(nombre, defecto):
    v = os.getenv(nombre, "").strip().lower()
    return defecto if not v else v in ("1", "true", "si", "sí", "yes", "on")


# --- Claves (las pegas TÚ en el .env) -------------------------------------------
ANTHROPIC_API_KEY = _txt("ANTHROPIC_API_KEY")
AZURE_SPEECH_KEY = _txt("AZURE_SPEECH_KEY")
AZURE_SPEECH_REGION = _txt("AZURE_SPEECH_REGION", "westeurope")
FAL_KEY = _txt("FAL_KEY")

SECRETOS = [s for s in (ANTHROPIC_API_KEY, AZURE_SPEECH_KEY, FAL_KEY) if len(s) >= 8]

# --- Guion (Claude + búsqueda web) -----------------------------------------------
MODELO_GUION = _txt("MODELO_GUION", "claude-haiku-5-5")
# Tipo de la herramienta de búsqueda web de Claude para este modelo
WEB_SEARCH_TOOL = _txt("WEB_SEARCH_TOOL", "web_search_20250305")
BUSQUEDAS_GUION = int(_num("BUSQUEDAS_GUION", 5))
BUSQUEDAS_SORPRENDEME = int(_num("BUSQUEDAS_SORPRENDEME", 6))
BUSQUEDAS_IDEAS = int(_num("BUSQUEDAS_IDEAS", 8))
# Límite de tokens de salida de cada respuesta de Claude (incluye su razonamiento
# interno, que en Haiku 5.5 está siempre activo). Antes 16000. Solo se paga lo que
# se genera de verdad, no el límite.
GUION_MAX_TOKENS = int(_num("GUION_MAX_TOKENS", 32000))
# Si aun así la respuesta se corta, se reintenta UNA vez con más margen y menos
# búsquedas (las búsquedas alargan el razonamiento).
GUION_MAX_TOKENS_REINTENTO = int(_num("GUION_MAX_TOKENS_REINTENTO", 64000))
BUSQUEDAS_REINTENTO = int(_num("BUSQUEDAS_REINTENTO", 3))

# --- Voz (Azure Speech) ------------------------------------------------------------
AZURE_VOZ = _txt("AZURE_VOZ", "es-ES-AlvaroNeural")
# Ritmo de la locución. Antes era +8 %; -3 % es un 10 % más lento que eso
# (1,08 -> 0,97). -5 % sería un 12 % más lento, pero alarga el vídeo ~1,5 s más.
AZURE_VELOCIDAD = _txt("AZURE_VELOCIDAD", "-3%")
# Pausas de la voz (milisegundos): después del gancho y entre escenas
PAUSA_GANCHO_MS = int(_num("PAUSA_GANCHO_MS", 550))
PAUSA_ESCENAS_MS = int(_num("PAUSA_ESCENAS_MS", 320))
# Caracteres por segundo de la voz a velocidad 0 % (medido con es-ES-AlvaroNeural en
# un vídeo real). Sirve para estimar la duración ANTES de generar la voz.
CARACTERES_POR_SEGUNDO = _num("CARACTERES_POR_SEGUNDO", 13.7)
AZURE_GRATIS = _bool("AZURE_GRATIS", True)            # plan F0: 0,5 M caracteres/mes

# --- Imágenes (FLUX schnell en fal.ai) ---------------------------------------------
FAL_MODELO = _txt("FAL_MODELO", "fal-ai/flux/schnell")
IMAGEN_ANCHO, IMAGEN_ALTO = 720, 1280                 # < 1 megapíxel (precio mínimo)
FAL_PASOS = 4                                         # pasos de FLUX schnell (máx. calidad)
# Estilo de las ilustraciones: editorial (por defecto), contornos, cartoon o un
# texto propio en inglés. Los estilos se definen en estilos.py (un único sitio).
ESTILO_IMAGENES = _txt("ESTILO_IMAGENES", "editorial")

# --- Precios (USD) para calcular el coste ANTES de gastar ---------------------------
PRECIO_GUION_ENTRADA = _num("PRECIO_GUION_ENTRADA", 0.10)   # $ por millón de tokens
PRECIO_GUION_SALIDA = _num("PRECIO_GUION_SALIDA", 0.50)     # $ por millón de tokens
PRECIO_BUSQUEDA = _num("PRECIO_BUSQUEDA", 0.01)             # $ por búsqueda web
PRECIO_AZURE_MILLON = _num("PRECIO_AZURE_MILLON", 15.0)     # $ por millón de caracteres
PRECIO_IMAGEN = _num("PRECIO_IMAGEN", 0.003)                # $ por imagen (<1 MP)
EUR_POR_USD = _num("EUR_POR_USD", 0.86)                     # cambio aproximado

# Tope de gasto por vídeo en EUROS: el programa se para si se supera
MAX_COSTE_VIDEO = _num("MAX_COSTE_VIDEO", 0.30)
# Tope de gasto por lote (--lote) en EUROS: propuestas + todos los vídeos
MAX_COSTE_LOTE = _num("MAX_COSTE_LOTE", 3.0)

# --- Lotes (--lote) ---------------------------------------------------------------------
# Máximo de búsquedas web para proponer los temas de un lote
BUSQUEDAS_LOTE_MAX = int(_num("BUSQUEDAS_LOTE_MAX", 15))
# Temas de reserva que se piden de más (por si descartas o alguno no se verifica)
RESERVA_LOTE = int(_num("RESERVA_LOTE", 3))
# Notas sobre qué ha funcionado en los Reels publicados (las editas tú a mano).
# La propuesta de temas de --lote las pasa a Claude como contexto.
APRENDIZAJES = BASE_DIR / "aprendizajes.md"
# Escenas que se suponen por vídeo para estimar el coste de las imágenes
ESCENAS_ESTIMADAS = int(_num("ESCENAS_ESTIMADAS", 11))
# Cola de instagram-uploader donde se copia cada vídeo terminado
# (mismo formato que usa cola.py: una subcarpeta con .mp4 + .txt)
COLA_INSTAGRAM = Path(_txt(
    "COLA_INSTAGRAM",
    str(BASE_DIR.parent / "uploader" / "cola-curiosidades" / "videos")))

# --- Hashtags ----------------------------------------------------------------------------
HASHTAGS_POPULARES = ["#coches", "#curiosidades", "#motor"]
HASHTAGS_RELLENO = ["#automocion", "#mundomotor", "#datoscuriosos"]
HASHTAGS_MIN, HASHTAGS_MAX = 5, 8

# --- Vídeo ---------------------------------------------------------------------------
ANCHO, ALTO, FPS = 1080, 1920, 30
DURACION_MIN, DURACION_MAX = 45, 60
# Longitud del guion (se avisa ANTES de generar la voz si no se cumple)
PALABRAS_MIN, PALABRAS_MAX = 120, 135
PALABRAS_ESCENA_MAX = 16
# Formato corto (--corto, experimento): Reels de 30-35 s. El guion guarda
# "formato": "corto" y con eso se validan sus límites (también en un --guion posterior,
# sin el flag). Sin --corto no cambia nada.
FORMATO_CORTO = False
CORTO_DURACION_MIN, CORTO_DURACION_MAX = 28, 38
CORTO_PALABRAS_MIN, CORTO_PALABRAS_MAX = 75, 90
CORTO_PALABRAS_ESCENA_MAX = 25      # 4-5 escenas: las del medio llevan más palabras
CORTO_ESCENAS_ESTIMADAS = 5         # para estimar el coste de las imágenes en un lote
FUNDIDO = 0.30            # (ya no hay fundidos: se usa para centrar el corte en la pausa)
ZOOM = 0.035              # zoom lento y continuo dentro de cada plano (antes 0.07)
PANEO = 0.42              # recorrido del paneo lateral/vertical (antes 0.85)
# Planos: la imagen cambia cada 3,5-4,5 s. Si una escena dura más, se reutiliza su
# ilustración con otro encuadre (recorte) y otro movimiento de cámara.
PLANO_MIN = _num("PLANO_MIN", 3.5)
PLANO_MAX = _num("PLANO_MAX", 4.5)
# Destello blanco: al empezar y solo en 1 de cada DESTELLO_CADA cambios de escena;
# el resto son cortes limpios. Opacidad máxima del destello (0-1) y duración.
DESTELLO_CADA = int(_num("DESTELLO_CADA", 3))
DESTELLO_OPACIDAD = 0.22
DESTELLO_DURACION = 0.14
FUENTE_SUBTITULOS = _txt("FUENTE_SUBTITULOS", "Arial Black")
COLA_FINAL = 0.6          # segundos de imagen tras la última palabra
# Infografías automáticas (infografias.py): el guionista puede proponer un gráfico
# animado en 1-2 escenas con cifra; el código lo valida contra las cifras con fuente.
# Se desactiva con --sin-infografias (main.py, también para --lote).
INFOGRAFIAS_AUTO = True
INFOGRAFIAS_MAX = 2
# Fotos reales de Wikimedia Commons (--fotos en main.py, también con --lote). Sin el
# flag no se busca ninguna foto. Solo CC0, dominio público o CC BY (imagenes.py).
FOTOS_REALES = False
FOTOS_MAX = 3                       # escenas con foto real como mucho por vídeo
# Opcional: un contacto para el User-Agent de Wikimedia (lo recomienda su política).
WIKIMEDIA_CONTACTO = _txt("WIKIMEDIA_CONTACTO", "")

SALIDA_DIR = Path(_txt("SALIDA_DIR", str(BASE_DIR / "salida")))


def ffmpeg_disponible():
    return shutil.which("ffmpeg")


def problemas(necesita=("guion", "voz", "imagenes")):
    """Devuelve la lista de cosas que faltan en el .env para los pasos dados."""
    p = []
    if "guion" in necesita and not ANTHROPIC_API_KEY:
        p.append("Falta ANTHROPIC_API_KEY en el .env (guion con Claude)")
    if "voz" in necesita:
        if not AZURE_SPEECH_KEY:
            p.append("Falta AZURE_SPEECH_KEY en el .env (voz con Azure)")
        if not AZURE_SPEECH_REGION:
            p.append("Falta AZURE_SPEECH_REGION en el .env (p. ej. westeurope)")
    if "imagenes" in necesita and not FAL_KEY:
        p.append("Falta FAL_KEY en el .env (ilustraciones con fal.ai)")
    if ("voz" in necesita or "imagenes" in necesita) and not ffmpeg_disponible():
        p.append("No se encuentra ffmpeg (instálalo con: winget install Gyan.FFmpeg)")
    if MAX_COSTE_VIDEO <= 0:
        p.append("MAX_COSTE_VIDEO debe ser mayor que 0")
    if MAX_COSTE_LOTE <= 0:
        p.append("MAX_COSTE_LOTE debe ser mayor que 0")
    return p
