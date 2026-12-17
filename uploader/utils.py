"""
utils.py — Funciones auxiliares: mensajes por consola, errores y helpers.

Todo texto que pueda venir de la API pasa por ocultar_secretos() antes de
mostrarse, para que el identificador de acceso no aparezca nunca en pantalla.
"""

import os
import sys
import time

import config

# Activa los colores ANSI en la consola de Windows
if os.name == "nt":
    os.system("")

# Para que los acentos y emojis se vean bien en la consola de Windows
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

VERDE = "\033[92m"
AMARILLO = "\033[93m"
ROJO = "\033[91m"
CIAN = "\033[96m"
NEGRITA = "\033[1m"
RESET = "\033[0m"


# --- Seguridad --------------------------------------------------------------------

def ocultar_secretos(texto):
    """Sustituye el identificador de acceso por [oculto] en cualquier texto."""
    texto = str(texto)
    if config.ACCESS_TOKEN and len(config.ACCESS_TOKEN) >= 8:
        texto = texto.replace(config.ACCESS_TOKEN, "[oculto]")
    return texto


# --- Mensajes por consola -------------------------------------------------------

def cabecera(texto):
    linea = "=" * 60
    print(f"\n{CIAN}{linea}\n  {NEGRITA}{texto}{RESET}{CIAN}\n{linea}{RESET}\n")


def paso(numero, texto):
    """Muestra un paso numerado bien visible, p. ej. '1) Comprobando la cuenta'."""
    print(f"\n{NEGRITA}{CIAN}{numero}) {texto}{RESET}")
    time.sleep(0.2)


def info(texto):
    print(f"   {ocultar_secretos(texto)}")


def ok(texto):
    print(f"   {VERDE}✔ {ocultar_secretos(texto)}{RESET}")


def aviso(texto):
    print(f"   {AMARILLO}⚠ {ocultar_secretos(texto)}{RESET}")


def error(texto):
    print(f"\n{ROJO}{NEGRITA}✖ ERROR:{RESET} {ROJO}{ocultar_secretos(texto)}{RESET}")


def barra_progreso(actual, total, ancho=30):
    """Dibuja una barra de progreso en la misma línea."""
    fraccion = actual / total if total else 1
    llenos = int(ancho * fraccion)
    barra = "█" * llenos + "░" * (ancho - llenos)
    sys.stdout.write(f"\r   [{barra}] {fraccion * 100:5.1f}%  "
                     f"({formato_bytes(actual)} / {formato_bytes(total)})")
    sys.stdout.flush()
    if actual >= total:
        sys.stdout.write("\n")


def formato_bytes(n):
    for unidad in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {unidad}"
        n /= 1024
    return f"{n:.1f} TB"


def formato_duracion(seg):
    seg = int(round(seg))
    return f"{seg // 60}:{seg % 60:02d}"


def construir_texto(titulo, hashtags):
    """Une título y lista de hashtags: 'Mi título' + ['#a', '#b']."""
    return " ".join([titulo.strip()] + list(hashtags)).strip()


# --- Errores ------------------------------------------------------------------------

class InstagramError(Exception):
    """Error de la API de Instagram con mensaje en español."""

    def __init__(self, mensaje, codigo=None, subcodigo=None, fbtrace_id=None,
                 temporal=False):
        super().__init__(ocultar_secretos(mensaje))
        self.codigo = codigo
        self.subcodigo = subcodigo
        self.fbtrace_id = fbtrace_id
        self.temporal = temporal


# Errores generales de la Graph API (por código)
MENSAJES_CODIGO = {
    190: "El identificador de acceso no es válido o ha CADUCADO (duran 60 días). "
         "Abajo tienes los pasos exactos para renovarlo.",
    10: "La app no tiene el permiso necesario. Comprueba que el identificador se "
        "generó con instagram_business_basic e instagram_business_content_publish.",
    4: "La app ha superado el límite de llamadas a la API. Espera un rato.",
    17: "Tu cuenta ha superado el límite de llamadas a la API. Espera un rato.",
    32: "Se ha superado el límite de llamadas a la API. Espera un rato.",
    613: "Se ha superado el límite de llamadas a la API. Espera un rato.",
    368: "Instagram ha bloqueado temporalmente esta acción en tu cuenta.",
}

# Errores de publicación de contenido (por subcódigo)
MENSAJES_SUBCODIGO = {
    463: "El identificador de acceso ha CADUCADO (duran 60 días). Abajo tienes los "
         "pasos exactos para renovarlo.",
    460: "El identificador ya no vale porque cambiaste la contraseña de Facebook o "
         "se cerró la sesión. Abajo tienes los pasos para generar uno nuevo.",
    458: "Quitaste el permiso de la app a tu cuenta. Abajo tienes los pasos para "
         "generar un identificador nuevo.",
    33: "El ID de cuenta no existe o el identificador no tiene acceso a él. "
        "Revisa INSTAGRAM_ACCOUNT_ID (sácalo con 'python uploader.py --cuenta').",
    2207001: "Error interno de Instagram al procesar el vídeo. Se reintentará.",
    2207003: "Instagram tardó demasiado en descargar el vídeo.",
    2207020: "El contenedor ha caducado (más de 24 h sin publicar). Hay que "
             "volver a subirlo.",
    2207026: "El formato del vídeo no es compatible con Reels (usa MP4 H.264, "
             "audio AAC, 23–60 fps, máx. 1920 px de ancho).",
    2207042: "Has alcanzado el límite de publicaciones por API de las últimas "
             "24 horas. Prueba más tarde.",
    2207050: "La cuenta de Instagram está restringida o inactiva. Entra en la app "
             "de Instagram y revisa los avisos.",
    2207052: "Instagram no pudo descargar el vídeo desde la URL temporal.",
    2207053: "Error desconocido en la subida del vídeo. Prueba otra vez.",
}

CODIGOS_TEMPORALES = {1, 2, 4, 17, 32, 341, 613}

# Límite de publicaciones / de llamadas / bloqueo temporal: la tanda se para
CODIGOS_LIMITE = {4, 17, 32, 613, 368}
SUBCODIGOS_LIMITE = {2207042}
# Identificador caducado, revocado o no válido
SUBCODIGOS_TOKEN = {458, 459, 460, 463, 464, 467, 492}


def es_error_limite(e):
    return (getattr(e, "codigo", None) in CODIGOS_LIMITE
            or getattr(e, "subcodigo", None) in SUBCODIGOS_LIMITE)


def es_error_token(e):
    return (getattr(e, "codigo", None) in (190, 102)
            or getattr(e, "subcodigo", None) in SUBCODIGOS_TOKEN)


GUIA_FACEBOOK = """\
   Tu identificador es del tipo Facebook (empieza por EAA). Para sacar uno nuevo:

   1. Abre https://developers.facebook.com/tools/explorer/ (Explorador de la API
      Graph) con la misma cuenta de Facebook de siempre.
   2. Arriba a la derecha, en «Aplicación de Meta», elige tu app.
   3. En «Usuario o página», elige «Identificador de acceso de usuario».
   4. En «Permisos», comprueba que están: instagram_basic, instagram_content_publish,
      pages_show_list y pages_read_engagement (y business_management si tu página
      está en un portfolio comercial).
   5. Pulsa «Generate Access Token» y acepta la ventana de Facebook marcando tu
      página y tu cuenta de Instagram.
   6. Ese identificador dura solo 1-2 horas. Para que dure 60 días: pulsa el icono
      «i» que hay a su izquierda → «Abrir en la herramienta de identificador de
      acceso» (https://developers.facebook.com/tools/debug/accesstoken/) → abajo,
      «Ampliar identificador de acceso» → copia el identificador NUEVO que aparece.

   (Si la primera vez lo sacaste del panel de la app, en «Genera identificadores
   de acceso», repite ese mismo paso.)"""

GUIA_INSTAGRAM = """\
   Tu identificador es del tipo Instagram Login. Para sacar uno nuevo:

   1. Abre https://developers.facebook.com/apps y entra en tu app.
   2. Casos de uso → «Administrar mensajes y contenido en Instagram» → Personalizar
      → «Configuración de la API con inicio de sesión de Instagram».
   3. En «2. Genera identificadores de acceso», junto a tu cuenta, pulsa
      «Generar identificador», inicia sesión en Instagram y acepta.
   4. Copia el identificador (dura 60 días)."""


def guia_renovar_token():
    """Explica paso a paso cómo renovar el identificador (sin mostrarlo nunca)."""
    print(f"\n{AMARILLO}{NEGRITA}   CÓMO RENOVAR EL IDENTIFICADOR DE ACCESO "
          f"(dura 60 días){RESET}\n")
    print(GUIA_FACEBOOK if config.API_HOST == "graph.facebook.com" else GUIA_INSTAGRAM)
    hoy = time.strftime("%Y-%m-%d")
    print(f"""
   Después:
   • Abre el .env con el Bloc de notas y sustituye el valor de INSTAGRAM_ACCESS_TOKEN=
     por el nuevo (sin comillas ni espacios). No lo pegues en ningún otro sitio.
   • Pon la fecha de hoy en INSTAGRAM_TOKEN_FECHA= (p. ej. {hoy}) para que el
     programa te avise antes de la próxima caducidad.
   • Compruébalo (solo lectura, no publica nada):  python uploader.py --cuenta
   • Las carpetas pendientes siguen en la cola: vuelve a lanzar el mismo comando.
""")


def aviso_caducidad_token():
    """Avisa si el identificador está a punto de caducar (según INSTAGRAM_TOKEN_FECHA)."""
    if not config.TOKEN_FECHA:
        info("Consejo: pon INSTAGRAM_TOKEN_FECHA=AAAA-MM-DD (el día que pegaste el "
             "identificador) en el .env y te avisaré antes de que caduque.")
        return
    try:
        pegado = time.mktime(time.strptime(config.TOKEN_FECHA, "%Y-%m-%d"))
    except ValueError:
        aviso("INSTAGRAM_TOKEN_FECHA no tiene el formato AAAA-MM-DD; se ignora.")
        return
    dias = int((time.time() - pegado) // 86400)
    quedan = config.TOKEN_DIAS - dias
    if quedan <= 0:
        aviso(f"El identificador se pegó hace {dias} días: seguramente ha CADUCADO.")
        guia_renovar_token()
    elif quedan <= 10:
        aviso(f"El identificador caduca en unos {quedan} día(s). Renuévalo pronto "
              "(python cola.py --renovar te explica cómo).")
    else:
        info(f"Identificador: caduca en unos {quedan} días.")


def traducir_error(err, status_http):
    """Convierte el bloque 'error' de la Graph API en un InstagramError."""
    codigo = err.get("code")
    subcodigo = err.get("error_subcode")
    original = err.get("error_user_msg") or err.get("message") or ""
    texto = (MENSAJES_SUBCODIGO.get(subcodigo) or MENSAJES_CODIGO.get(codigo))
    if not texto and codigo is not None and 200 <= int(codigo) <= 299:
        texto = MENSAJES_CODIGO[10]
    if texto:
        texto = f"{texto}\n   (Detalle de Instagram: {original})" if original else texto
    else:
        texto = f"Instagram devolvió un error (HTTP {status_http}, código {codigo}): {original}"
    temporal = (bool(err.get("is_transient")) or codigo in CODIGOS_TEMPORALES
                or subcodigo == 2207001 or status_http >= 500)
    return InstagramError(texto, codigo, subcodigo, err.get("fbtrace_id"), temporal)


def comprobar_respuesta(resp):
    """
    Revisa una respuesta de la Graph API.
    Error típico: {"error": {"message", "type", "code", "error_subcode", "fbtrace_id"}}
    Devuelve el JSON si todo va bien; si no, lanza InstagramError.
    """
    try:
        cuerpo = resp.json()
    except ValueError:
        raise InstagramError(
            f"Respuesta inesperada de Instagram (HTTP {resp.status_code}): "
            f"{resp.text[:300]}", temporal=resp.status_code >= 500)

    if isinstance(cuerpo, dict) and isinstance(cuerpo.get("error"), dict):
        raise traducir_error(cuerpo["error"], resp.status_code)
    if resp.status_code >= 400:
        raise InstagramError(f"Instagram devolvió HTTP {resp.status_code}: "
                             f"{str(cuerpo)[:300]}", temporal=resp.status_code >= 500)
    return cuerpo
