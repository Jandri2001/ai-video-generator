"""
imagenes.py — Ilustraciones con FLUX schnell (fal.ai), con estilo coherente.

Coherencia de estilo en todo el vídeo:
  - el mismo estilo (ESTILO_IMAGENES, definido en estilos.py) en todas las imágenes,
  - la misma paleta de color y la misma semilla para todas las imágenes del vídeo,
  - reglas fijas: sin texto, sin logotipos, sin matrículas legibles, sin caras en los
    coches y personas solo como siluetas lejanas.

Tamaño 720x1280 (menos de 1 megapíxel, el precio mínimo); el montaje lo escala
a 1080x1920.
"""

import hashlib
import html
import json
import re
import subprocess
import time

import requests

import config
import estilos
from utils import ErrorProyecto, info, ok, aviso

REINTENTOS = 2


def escenas_con_infografia(guion):
    """Índices de las escenas con una infografía válida: no necesitan imagen de IA."""
    if not any((e or {}).get("infografia") for e in guion.get("escenas") or []):
        return set()
    import infografias
    return set(infografias.escenas_con_infografia(guion, avisar=False))


def estimar_coste(guion):
    return (len(guion["escenas"]) - len(escenas_con_infografia(guion))) * config.PRECIO_IMAGEN


def estilo_actual():
    return estilos.obtener(config.ESTILO_IMAGENES)


def prompt_imagen(escena, semilla=0):
    """escena: dict con 'imagen' y, si los tiene, 'epoca' y 'texto' (de ahí sale el año)."""
    return estilos.prompt_imagen(escena["imagen"], estilo_actual(), semilla,
                                 estilos.epoca_escena(escena))


def _pedir_imagen(prompt, semilla):
    url = f"https://fal.run/{config.FAL_MODELO}"
    cuerpo = {
        "prompt": prompt,
        "image_size": {"width": config.IMAGEN_ANCHO, "height": config.IMAGEN_ALTO},
        "num_inference_steps": config.FAL_PASOS,
        "seed": semilla,
        "num_images": 1,
        "enable_safety_checker": True,
        "output_format": "jpeg",
    }
    try:
        r = requests.post(url, json=cuerpo, timeout=120,
                          headers={"Authorization": f"Key {config.FAL_KEY}"})
    except requests.RequestException as e:
        raise ErrorProyecto(f"Sin conexión con fal.ai ({type(e).__name__}).")
    if r.status_code in (401, 403):
        texto = r.text.lower()
        if "balance" in texto or "credit" in texto or "locked" in texto:
            raise ErrorProyecto("fal.ai: no queda saldo. Recarga en fal.ai/dashboard/billing.")
        raise ErrorProyecto("fal.ai rechazó la clave (FAL_KEY). Revisa el .env.")
    if r.status_code == 429:
        raise ErrorProyecto("fal.ai: demasiadas peticiones. Espera un poco.")
    if r.status_code >= 400:
        raise ErrorProyecto(f"fal.ai devolvió HTTP {r.status_code}: {r.text[:200]}")
    datos = r.json()
    imagenes = datos.get("images") or []
    if not imagenes or not imagenes[0].get("url"):
        raise ErrorProyecto("fal.ai no devolvió ninguna imagen.")
    nsfw = (datos.get("has_nsfw_concepts") or [False])[0]
    return imagenes[0]["url"], nsfw


def generar_imagenes(guion, carpeta, presupuesto):
    """Genera una imagen por escena. Devuelve la lista de rutas (una por escena, también
    las de las escenas con infografía, que no se generan: así no cambia la numeración)."""
    rutas = []
    sin_imagen = escenas_con_infografia(guion)
    semilla = int(guion.get("semilla") or 1234)
    estilo = estilo_actual()
    info(f"Estilo: {estilo['descripcion']}. Paleta del vídeo: "
         f"{estilos.paleta(estilo, semilla) or '(la del estilo propio)'}")
    total = len(guion["escenas"])
    for i, escena in enumerate(guion["escenas"]):
        destino = carpeta / f"img_{i + 1:02d}.jpg"
        if destino.exists() and destino.stat().st_size > 0:
            info(f"Imagen {i + 1}/{total}: ya existía, se reutiliza (sin coste).")
            rutas.append(destino)
            continue
        if i in sin_imagen:
            info(f"Imagen {i + 1}/{total}: la escena lleva infografía; no se genera (sin coste).")
            rutas.append(destino)
            continue
        for intento in range(REINTENTOS + 1):
            presupuesto.comprobar(config.PRECIO_IMAGEN, f"imagen {i + 1}")
            url, nsfw = _pedir_imagen(prompt_imagen(escena, semilla), semilla + intento)
            presupuesto.anotar(config.PRECIO_IMAGEN, f"imagen {i + 1}")
            if nsfw and intento < REINTENTOS:
                aviso(f"Imagen {i + 1}: el filtro de seguridad la bloqueó; se repite.")
                continue
            try:
                contenido = requests.get(url, timeout=60).content
            except requests.RequestException as e:
                raise ErrorProyecto(f"No se pudo descargar la imagen {i + 1}: {type(e).__name__}")
            destino.write_bytes(contenido)
            info(f"Imagen {i + 1}/{total} lista. Gastado: {presupuesto.resumen()}")
            break
        rutas.append(destino)
        time.sleep(0.3)
    return rutas


# --- Fotos reales de Wikimedia Commons (--fotos) ---------------------------------------
#
# Para cada escena con "foto_busqueda" (como mucho config.FOTOS_MAX, nunca el gancho):
# busca en Commons, acepta SOLO CC0, dominio público o CC BY según los METADATOS de
# la API (no el nombre del archivo), exige autor, descarga, encuadra a 1080x1920 con
# relleno desenfocado y la guarda como img_NN.jpg (el montaje le pone el mismo
# movimiento que a las ilustraciones). Si algo falla, la escena va con IA como siempre.
# Los datos de cada foto quedan en trabajo/fotos.json (de ahí salen los créditos).

COMMONS_API = "https://commons.wikimedia.org/w/api.php"
FOTOS_JSON = "fotos.json"
FOTO_REINTENTOS = 3          # reintentos ante HTTP 429/503
FOTO_ESPERA = 5.0            # s de espera la 1.ª vez (se dobla) si no hay Retry-After
FOTO_ESPERA_MAX = 60.0
FOTO_PAUSA = 1.0             # pausa entre peticiones a Wikimedia (cortesía)
FOTO_LADO_MIN = 800          # px del lado mayor: descarta fotos demasiado pequeñas
FOTO_RESULTADOS = 10
SIN_AUTOR = {"unknown", "unknown author", "anonymous", "desconocido", "autor desconocido"}
_dormir = time.sleep         # las pruebas lo sustituyen para no esperar de verdad


def _user_agent():
    contacto = f"; {config.WIKIMEDIA_CONTACTO}" if config.WIKIMEDIA_CONTACTO else ""
    return ("CuriosidadesCochesBot/1.0 (generador local de vídeos de curiosidades del motor; "
            f"usa fotos con licencia libre y las acredita{contacto}) python-requests")


def _texto_plano(valor):
    texto = re.sub(r"<[^>]+>", " ", str(valor or ""))
    return " ".join(html.unescape(texto).split())


def _retry_after(r):
    try:
        return min(FOTO_ESPERA_MAX, max(1.0, float(r.headers.get("Retry-After", ""))))
    except (TypeError, ValueError):
        return None


def _get_wikimedia(url, params=None):
    """GET con User-Agent propio, pausa entre peticiones y reintentos ante 429/503."""
    for intento in range(FOTO_REINTENTOS + 1):
        try:
            r = requests.get(url, params=params, timeout=30,
                             headers={"User-Agent": _user_agent()})
        except requests.RequestException as e:
            raise ErrorProyecto(f"sin conexión con Wikimedia Commons ({type(e).__name__})")
        if r.status_code in (429, 503) and intento < FOTO_REINTENTOS:
            espera = _retry_after(r) or min(FOTO_ESPERA_MAX, FOTO_ESPERA * 2 ** intento)
            aviso(f"Wikimedia: HTTP {r.status_code} (demasiadas peticiones); espero "
                  f"{espera:.0f} s y reintento ({intento + 1}/{FOTO_REINTENTOS}).")
            _dormir(espera)
            continue
        if r.status_code >= 400:
            raise ErrorProyecto(f"Wikimedia devolvió HTTP {r.status_code}")
        _dormir(FOTO_PAUSA)
        return r
    raise ErrorProyecto("Wikimedia sigue limitando las peticiones")   # no se llega aquí


def licencia_valida(meta):
    """(nombre, None) si la licencia se acepta; (None, motivo) si no. Solo usa los
    metadatos de la API (extmetadata), nunca el nombre del archivo."""
    def campo(k):
        return _texto_plano((meta.get(k) or {}).get("value", ""))
    codigo = campo("License").lower()
    nombre = campo("LicenseShortName") or codigo
    if campo("Restrictions"):
        return None, f"tiene restricciones de uso ({campo('Restrictions')})"
    if not codigo:
        return None, f"sin licencia legible en los metadatos ({nombre or 'vacía'})"
    if re.search(r"(^|-)(sa|nc|nd)(-|$)", codigo):
        return None, f"licencia {nombre} no admitida (SA/NC/ND)"
    if codigo == "cc0":
        return "CC0", None
    if codigo == "pd" or codigo.startswith("pd-"):
        if campo("Copyrighted").lower() == "true":
            return None, "dice dominio público pero figura con copyright"
        return "Dominio público", None
    m = re.fullmatch(r"cc-by-(\d\.\d)(-[a-z]{2,3})?", codigo)
    if m:
        return f"CC BY {m.group(1)}", None
    return None, f"licencia dudosa o no admitida ({nombre})"


def evaluar_candidata(pagina):
    """Devuelve (datos_de_la_foto, None) si vale o (None, motivo) si no."""
    titulo = str(pagina.get("title") or "").removeprefix("File:")
    ii = (pagina.get("imageinfo") or [{}])[0]
    if ii.get("mime") not in ("image/jpeg", "image/png"):
        return None, f"formato {ii.get('mime') or 'desconocido'}"
    if max(int(ii.get("width") or 0), int(ii.get("height") or 0)) < FOTO_LADO_MIN:
        return None, "demasiado pequeña"
    meta = ii.get("extmetadata") or {}
    licencia, motivo = licencia_valida(meta)
    if not licencia:
        return None, motivo
    autor = _texto_plano((meta.get("Artist") or {}).get("value", ""))[:80].strip()
    if not autor:
        return None, "sin autor en los metadatos"
    if autor.lower() in SIN_AUTOR:
        if licencia.startswith("CC BY"):
            return None, "CC BY sin autor conocido (no se puede acreditar)"
        autor = "Autor desconocido"
    descarga = ii.get("thumburl") or ii.get("url")
    if not descarga:
        return None, "sin URL de descarga"
    return {"archivo": titulo, "autor": autor, "licencia": licencia,
            "licencia_url": _texto_plano((meta.get("LicenseUrl") or {}).get("value", "")),
            "url": ii.get("descriptionurl") or "", "descarga": descarga,
            "mime": ii.get("mime")}, None


def buscar_fotos(busqueda):
    """Resultados de Commons (páginas de archivo con imageinfo), en orden de relevancia."""
    params = {"action": "query", "format": "json", "formatversion": "2",
              "generator": "search", "gsrsearch": f"{busqueda} filetype:bitmap",
              "gsrnamespace": "6", "gsrlimit": str(FOTO_RESULTADOS),
              "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata",
              "iiurlwidth": "1600", "iiextmetadatalanguage": "en",
              "iiextmetadatafilter": "License|LicenseShortName|LicenseUrl|Artist|"
                                     "Copyrighted|Restrictions"}
    datos = _get_wikimedia(COMMONS_API, params).json()
    paginas = (datos.get("query") or {}).get("pages") or []
    return sorted(paginas, key=lambda p: p.get("index", 0))


def encuadrar_foto(origen, destino):
    """1080x1920 sin deformar: la foto entera encima de un fondo desenfocado de sí misma."""
    W, H = config.ANCHO, config.ALTO
    filtro = (f"[0:v]split[a][b];[a]scale={W}:{H}:force_original_aspect_ratio=increase,"
              f"crop={W}:{H},gblur=sigma=40,eq=brightness=-0.12:saturation=0.8[fondo];"
              f"[b]scale={W}:{H}:force_original_aspect_ratio=decrease:flags=lanczos[foto];"
              f"[fondo][foto]overlay=(W-w)/2:(H-h)/2,format=yuvj420p")
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(origen), "-filter_complex",
                        filtro, "-frames:v", "1", "-q:v", "2", str(destino)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0 or not destino.exists():
        raise ErrorProyecto(f"ffmpeg no pudo encuadrar la foto: {r.stderr[-300:]}")


def _sha1(ruta):
    return hashlib.sha1(ruta.read_bytes()).hexdigest()


def leer_fotos(carpeta):
    ruta = carpeta / FOTOS_JSON
    if not ruta.exists():
        return []
    try:
        return list(json.loads(ruta.read_text(encoding="utf-8")).get("fotos") or [])
    except (ValueError, AttributeError):
        aviso(f"{ruta} está dañado: no se usan sus créditos.")
        return []


def guardar_fotos(carpeta, fotos):
    fotos = sorted(fotos, key=lambda f: int(f.get("escena") or 0))
    (carpeta / FOTOS_JSON).write_text(json.dumps({"fotos": fotos}, ensure_ascii=False,
                                                 indent=2), encoding="utf-8")


def _sigue_puesta(foto, carpeta):
    """True si img_NN.jpg es todavía la foto (no se ha cambiado por otra imagen)."""
    img = carpeta / f"img_{int(foto.get('escena') or 0):02d}.jpg"
    return img.exists() and foto.get("sha1") == _sha1(img)


def creditos_fotos(carpeta):
    """Fotos de fotos.json que siguen en el vídeo (para el .txt y fuentes.txt)."""
    validas = []
    for f in leer_fotos(carpeta):
        if _sigue_puesta(f, carpeta):
            validas.append(f)
        else:
            aviso(f"La foto de la escena {f.get('escena')} ({f.get('archivo')}) ya no está en "
                  f"img_{int(f.get('escena') or 0):02d}.jpg: no se pone su crédito.")
    return sorted(validas, key=lambda f: int(f.get("escena") or 0))


def lineas_credito(fotos):
    return [f"Foto: {f['autor']} / {f['licencia']} / Wikimedia Commons" for f in fotos]


def _buscar_y_descargar(busqueda, carpeta, n):
    paginas = buscar_fotos(busqueda)
    if not paginas:
        info(f"Escena {n}: Commons no da resultados para «{busqueda}».")
        return None
    for p in paginas:
        datos, motivo = evaluar_candidata(p)
        if not datos:
            info(f"   descartada «{str(p.get('title') or '?').removeprefix('File:')}»: "
                 f"{motivo}")
            continue
        ext = ".png" if datos.pop("mime") == "image/png" else ".jpg"
        original = carpeta / f"foto_{n:02d}_original{ext}"
        original.write_bytes(_get_wikimedia(datos.pop("descarga")).content)
        destino = carpeta / f"img_{n:02d}.jpg"
        encuadrar_foto(original, destino)
        return {"escena": n, "busqueda": busqueda, **datos, "sha1": _sha1(destino)}
    info(f"Escena {n}: ninguna foto de «{busqueda}» tiene licencia y autor válidos.")
    return None


def poner_fotos(guion, carpeta):
    """Con --fotos: pone foto real en las escenas con 'foto_busqueda'. Nunca para el vídeo:
    si no hay foto válida, esa escena se genera luego con IA. Devuelve cuántas hay."""
    import guion as mod_guion
    escenas = guion.get("escenas") or []
    fotos = {int(f.get("escena") or 0): f for f in leer_fotos(carpeta)}
    con_info = escenas_con_infografia(guion)
    puestas = 0
    for k, escena in enumerate(escenas):
        if "foto_busqueda" not in escena:
            continue
        n = k + 1
        if n in fotos and _sigue_puesta(fotos[n], carpeta):
            info(f"Escena {n}: ya tiene su foto real ({fotos[n]['archivo']}); se reutiliza.")
            puestas += 1
            continue
        destino = carpeta / f"img_{n:02d}.jpg"
        if destino.exists() and destino.stat().st_size > 0:
            info(f"Escena {n}: ya tiene imagen; no se busca foto real.")
            continue
        motivo = (mod_guion.motivo_foto_no_valida(escenas, k)
                  or ("la escena lleva infografía" if k in con_info else None)
                  or (f"ya hay {config.FOTOS_MAX} fotos" if puestas >= config.FOTOS_MAX
                      else None))
        if motivo:
            aviso(f"Escena {n}: sin foto real ({motivo}); va con ilustración de IA.")
            continue
        info(f"Escena {n}: buscando foto real en Wikimedia Commons: «{escena['foto_busqueda']}»")
        try:
            foto = _buscar_y_descargar(escena["foto_busqueda"], carpeta, n)
        except (ErrorProyecto, OSError, ValueError) as e:
            aviso(f"Escena {n}: no se pudo usar una foto real ({e}); va con ilustración de IA.")
            destino.unlink(missing_ok=True)
            continue
        if not foto:
            aviso(f"Escena {n}: sin foto real válida; va con ilustración de IA.")
            continue
        fotos[n] = foto
        guardar_fotos(carpeta, list(fotos.values()))
        puestas += 1
        ok(f"Escena {n}: foto real «{foto['archivo']}» — {foto['autor']} / {foto['licencia']}")
    return puestas


# --- Imágenes de relleno para --dry-run (locales, sin coste) ----------------------------

def imagenes_de_prueba(guion, carpeta):
    import subprocess
    colores = ["0x2b6cb0", "0xc05621", "0x2f855a", "0x6b46c1", "0xb83280",
               "0x2c7a7b", "0x975a16", "0x9b2c2c", "0x434190", "0x276749"]
    rutas = []
    for i, _ in enumerate(guion["escenas"]):
        destino = carpeta / f"img_{i + 1:02d}.jpg"
        c1, c2 = colores[i % len(colores)], colores[(i + 3) % len(colores)]
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
             f"gradients=s={config.IMAGEN_ANCHO}x{config.IMAGEN_ALTO}:c0={c1}:c1={c2}:n=2:seed={i}",
             "-frames:v", "1", str(destino)], check=True)
        rutas.append(destino)
    return rutas
