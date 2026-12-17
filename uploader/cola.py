"""
cola.py — Cola de subida automática de Reels a Instagram.

Estructura esperada (una subcarpeta por vídeo):

    videos/
        audi-rs3-blanco/
            audi-rs3-blanco.mp4
            audi-rs3-blanco.txt   <- línea 1: título, línea 2: hashtags
        ...
    subidos/                      <- se crea sola; aquí van los ya subidos

Cada ejecución coge la(s) siguiente(s) subcarpeta(s) pendiente(s) en orden
alfabético, la(s) publica como Reel con uploader.py y, solo si la publicación
termina bien, mueve la subcarpeta completa a "subidos".
Nunca se borra ningún archivo.

Uso:
    python cola.py                 # publica el siguiente vídeo pendiente
    python cola.py --cantidad 3    # publica hasta 3 vídeos en esta ejecución
    python cola.py --listar        # muestra pendientes y ya subidos
    python cola.py --dry-run       # muestra qué subiría, sin conectar ni mover nada
    python cola.py --prueba        # publica como "reel de prueba" (solo no seguidores)
    python cola.py --tanda 6       # TANDA: 6 seguidos, con unos minutos entre uno y otro
    python cola.py --tanda 6 --dry-run   # ensayo de la tanda sin conectar ni mover nada
    python cola.py --curiosidades --tanda 6   # tanda de la cola de generator
    python cola.py --renovar       # cómo renovar el identificador de acceso (60 días)
    python cola.py --curiosidades --archivar-subidos   # mueve a salida\\_subidos lo ya subido

Con --curiosidades, cuando un vídeo se publica bien también se mueve su carpeta
de CURIOSIDADES_SALIDA (.env) con el mismo nombre a salida\\_subidos.
"""

import argparse
import shutil
import sys
import time
from pathlib import Path

import config
from utils import (InstagramError, cabecera, paso, info, ok, aviso, error,
                   construir_texto, formato_bytes, formato_duracion, NEGRITA, RESET,
                   es_error_limite, es_error_token, guia_renovar_token,
                   aviso_caducidad_token)


# --- Caducidad del identificador (token) ---------------------------------------
# Solo se usa la FECHA (INSTAGRAM_TOKEN_FECHA); el token nunca se lee ni se muestra aquí.
TOKEN_AVISO_DIAS = 50          # más de 50 días: aviso; más de config.TOKEN_DIAS (60): bloqueo


def dias_token():
    """Días desde INSTAGRAM_TOKEN_FECHA, o None si falta o no es AAAA-MM-DD."""
    try:
        pegado = time.mktime(time.strptime(config.TOKEN_FECHA, "%Y-%m-%d"))
    except (TypeError, ValueError):
        return None
    return int((time.time() - pegado) // 86400)


def comprobar_token_al_empezar(publica):
    """Avisa (más de 50 días) o bloquea (más de 60) según la fecha del token.
    'publica': True si se va a conectar con Instagram. Devuelve False si hay que parar."""
    dias = dias_token()
    if dias is None:
        aviso("Falta INSTAGRAM_TOKEN_FECHA (formato AAAA-MM-DD) en el .env: no puedo saber "
              "si el token ha caducado. Ponla el día que lo regeneres.")
        return True
    if dias > config.TOKEN_DIAS:
        error(f"El token se generó hace {dias} días (dura {config.TOKEN_DIAS}): ha caducado. "
              "Regenéralo y actualiza INSTAGRAM_TOKEN_FECHA (python cola.py --renovar).")
        if publica:
            info("Subida bloqueada: no se ha conectado con Instagram ni se ha movido nada.")
            return False
        aviso("Modo prueba: sigo, pero la subida real se bloqueará hasta renovarlo.")
        return True
    if dias > TOKEN_AVISO_DIAS:
        aviso(f"El token caduca pronto (se generó hace {dias} días; dura {config.TOKEN_DIAS}): "
              "regenéralo (python cola.py --renovar).")
    return True


# --- Lectura de la cola ----------------------------------------------------------

def leer_txt(ruta):
    """
    Devuelve (título, lista_de_hashtags, líneas_extra) a partir del .txt.
    Las líneas extra (de la 3 en adelante, p. ej. «Foto: autor / licencia / ...»)
    se devuelven tal cual, sin las vacías; con un .txt de 2 líneas es una lista vacía.
    """
    try:
        contenido = ruta.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        # Por si el .txt se guardó con la codificación clásica de Windows
        contenido = ruta.read_text(encoding="cp1252")
    lineas = contenido.splitlines()
    titulo = lineas[0].strip() if lineas else ""
    hashtags_texto = lineas[1] if len(lineas) > 1 else ""
    # Normalizamos: "#a b,#c" -> ["#a", "#b", "#c"]
    hashtags = [f"#{h.strip().lstrip('#')}"
                for h in hashtags_texto.replace(",", " ").split()
                if h.strip().lstrip("#")]
    extras = [linea.strip() for linea in lineas[2:] if linea.strip()]
    return titulo, hashtags, extras


def montar_texto(titulo, hashtags, extras=()):
    """
    Une título y hashtags respetando los límites de Instagram (2200 caracteres
    y 30 hashtags) y añade al final las líneas extra (créditos), cada una en su
    línea. Si no cabe, quita hashtags del final; los créditos nunca se recortan.
    Devuelve (texto, hashtags_usados, hashtags_quitados, titulo_recortado,
    creditos_no_caben). Sin líneas extra, el texto es idéntico al de antes.
    """
    pie = "\n".join(extras)

    def unir(t, h):
        base = construir_texto(t, h)
        return f"{base}\n{pie}" if pie else base

    usados = list(dict.fromkeys(hashtags))       # sin duplicados, mismo orden
    quitados = usados[config.MAX_HASHTAGS:]
    usados = usados[:config.MAX_HASHTAGS]
    texto = unir(titulo, usados)
    while usados and len(texto) > config.MAX_CAPTION:
        quitados.insert(0, usados.pop())
        texto = unir(titulo, usados)

    titulo_recortado = creditos_no_caben = False
    if len(texto) > config.MAX_CAPTION:
        sitio = config.MAX_CAPTION - (len(pie) + 1 if pie else 0)  # +1 por el salto de línea
        if sitio > 0:
            titulo_recortado = True
            texto = unir(titulo.strip()[:sitio], [])
        else:
            creditos_no_caben = True                 # no se recorta nada: se avisa
    return texto, usados, quitados, titulo_recortado, creditos_no_caben


def analizar_carpeta(carpeta):
    """
    Revisa una subcarpeta. Devuelve un dict con la info del vídeo o, si hay
    algún problema, un dict con la clave "problema".
    """
    mp4s = sorted(p for p in carpeta.iterdir()
                  if p.is_file() and p.suffix.lower() == ".mp4")
    txts = {p.stem: p for p in carpeta.iterdir()
            if p.is_file() and p.suffix.lower() == ".txt"}

    if not mp4s and not txts:
        return {"carpeta": carpeta, "problema": "no tiene ni .mp4 ni .txt"}
    if not mp4s:
        return {"carpeta": carpeta, "problema": "no tiene ningún archivo .mp4"}
    if not txts:
        return {"carpeta": carpeta, "problema": "no tiene ningún archivo .txt"}

    # Buscamos un .mp4 que tenga su .txt con el mismo nombre
    pareja = next(((v, txts[v.stem]) for v in mp4s if v.stem in txts), None)
    if not pareja:
        return {"carpeta": carpeta,
                "problema": "el .mp4 y el .txt no tienen el mismo nombre"}
    video, txt = pareja

    titulo, hashtags, extras = leer_txt(txt)
    if not titulo:
        return {"carpeta": carpeta, "problema": f"la primera línea de {txt.name} "
                                                "(el título) está vacía"}

    texto, usados, quitados, titulo_recortado, creditos_no_caben = montar_texto(
        titulo, hashtags, extras)
    if creditos_no_caben:
        return {"carpeta": carpeta, "problema": f"las líneas extra (créditos) de "
                f"{txt.name} ya superan {config.MAX_CAPTION} caracteres; no se "
                "recortan, acórtalas a mano"}
    portada = carpeta / "portada.jpg"
    resultado = {
        "carpeta": carpeta, "video": video, "txt": txt,
        "titulo": titulo, "hashtags": usados, "quitados": quitados,
        "titulo_recortado": titulo_recortado, "texto": texto, "extras": extras,
        "portada": portada if portada.is_file() else None,
    }
    if len(mp4s) > 1:
        resultado["extra"] = (f"hay {len(mp4s)} archivos .mp4; se usará "
                              f"{video.name}")
    return resultado


def leer_cola(carpeta_videos):
    """Devuelve (válidos, saltados) en orden alfabético."""
    subcarpetas = sorted((p for p in carpeta_videos.iterdir() if p.is_dir()),
                         key=lambda p: p.name.lower())
    validos, saltados = [], []
    for sub in subcarpetas:
        datos = analizar_carpeta(sub)
        (saltados if "problema" in datos else validos).append(datos)
    return validos, saltados


def avisar_saltados(saltados):
    for s in saltados:
        aviso(f"Se salta la carpeta «{s['carpeta'].name}»: {s['problema']}.")


def avisar_recortes(item):
    if item["quitados"]:
        aviso(f"«{item['carpeta'].name}»: se han quitado {len(item['quitados'])} "
              f"hashtag(s) (máx. {config.MAX_HASHTAGS} hashtags y "
              f"{config.MAX_CAPTION} caracteres): {' '.join(item['quitados'])}")
    if item["titulo_recortado"]:
        aviso(f"«{item['carpeta'].name}»: el pie supera {config.MAX_CAPTION} caracteres "
              "incluso sin hashtags; se ha recortado el título (los créditos, no).")
    if item.get("extra"):
        aviso(f"«{item['carpeta'].name}»: {item['extra']}.")


# --- Mover a "subidos" -------------------------------------------------------------

def mover_a_subidos(carpeta, carpeta_subidos):
    """Mueve la subcarpeta completa a 'subidos' sin sobrescribir nada."""
    carpeta_subidos.mkdir(parents=True, exist_ok=True)
    destino = carpeta_subidos / carpeta.name
    n = 2
    while destino.exists():  # si ya existe una con ese nombre, no la pisamos
        destino = carpeta_subidos / f"{carpeta.name}_{n}"
        n += 1
    shutil.move(str(carpeta), str(destino))
    return destino


# --- Mover la carpeta de salida de generator a salida\_subidos ----------

def destino_libre(base, nombre):
    """base/nombre, o base/nombre-2, -3... si ya existe (nunca se sobrescribe)."""
    destino = base / nombre
    n = 2
    while destino.exists():
        destino = base / f"{nombre}-{n}"
        n += 1
    return destino


def mover_salida(nombre, salida, dry_run=False):
    """
    Mueve salida/<nombre> a salida/_subidos/<nombre> (con sufijo -2, -3... si ya
    existe). Con dry_run solo dice qué movería. Nunca lanza error: si la carpeta no
    está o no se puede mover, avisa en una línea y sigue. 'salida' None = no hace nada.
    """
    if salida is None:
        return None
    origen = salida / nombre
    if not origen.is_dir():
        aviso(f"No hay carpeta «{nombre}» en {salida}: no se mueve nada en salida.")
        return None
    destino = destino_libre(salida / config.SALIDA_SUBIDOS_NOMBRE, nombre)
    if dry_run:
        info(f"Movería la carpeta de salida: {origen}  ->  {destino}")
        return destino
    try:
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(origen), str(destino))
    except OSError as e:
        aviso(f"No se pudo mover la carpeta de salida «{nombre}» ({e}); "
              f"muévela a mano a {destino.parent}.")
        return None
    ok(f"Carpeta de salida movida a: {destino}")
    return destino


def modo_archivar_subidos(carpeta_subidos, salida, dry_run):
    """Mueve a salida\\_subidos las carpetas de salida que ya están en 'subidos'."""
    cabecera("Archivar en salida\\_subidos lo ya publicado"
             + (" — MODO PRUEBA (no se mueve nada)" if dry_run else ""))
    if salida is None:
        error("Falta CURIOSIDADES_SALIDA en el .env (la carpeta salida de generator).")
        return 1
    if not salida.is_dir():
        error(f"No existe la carpeta de salida: {salida} (revisa CURIOSIDADES_SALIDA en el .env).")
        return 1
    archivo = salida / config.SALIDA_SUBIDOS_NOMBRE
    info(f"Ya subidos:  {carpeta_subidos}")
    info(f"Salida:      {salida}")
    info(f"Destino:     {archivo}")
    print()

    nombres = (sorted((p.name for p in carpeta_subidos.iterdir() if p.is_dir()),
                      key=str.lower)
               if carpeta_subidos.is_dir() else [])
    if not nombres:
        aviso(f"No hay nada en {carpeta_subidos}: no hay nada que archivar.")
        return 0

    movibles = []
    for nombre in nombres:
        origen = salida / nombre
        if origen.is_dir():
            movibles.append(origen)
        elif (archivo / nombre).is_dir():
            info(f"· {nombre}: ya está en {config.SALIDA_SUBIDOS_NOMBRE}, nada que hacer.")
        else:
            aviso(f"No hay carpeta «{nombre}» en salida: se salta.")

    if not movibles:
        print()
        ok("No hay ninguna carpeta que mover.")
        return 0

    print()
    info(f"SE MOVERÍAN {len(movibles)} carpeta(s) de salida a {config.SALIDA_SUBIDOS_NOMBRE}:")
    for i, origen in enumerate(movibles, 1):
        destino = destino_libre(archivo, origen.name)
        sufijo = f"  (como «{destino.name}», ya existía una igual)" \
            if destino.name != origen.name else ""
        info(f"{i:>3}. {origen.name}{sufijo}")

    if dry_run:
        print()
        ok("Modo prueba terminado: no se ha movido nada.")
        print()
        return 0
    if not confirmar(f"¿Muevo estas {len(movibles)} carpetas a {archivo}?"):
        info("Cancelado. No se ha movido nada.")
        return 0

    movidas = sum(1 for origen in movibles if mover_salida(origen.name, salida))
    print()
    (ok if movidas == len(movibles) else aviso)(
        f"Movidas {movidas} de {len(movibles)} carpeta(s) a {archivo}.")
    print()
    return 0 if movidas == len(movibles) else 1


# --- Modos --------------------------------------------------------------------------

def descripcion_modo():
    return {"auto": "subida directa; si falla, URL temporal con cloudflared",
            "directa": "solo subida directa",
            "tunel": "solo URL temporal con cloudflared"}.get(config.UPLOAD_MODE,
                                                              config.UPLOAD_MODE)


def modo_listar(carpeta_videos, carpeta_subidos):
    cabecera("Cola de Reels — estado")
    validos, saltados = leer_cola(carpeta_videos)

    print(f"   Carpeta de vídeos: {carpeta_videos}")
    print(f"   Carpeta de subidos: {carpeta_subidos}\n")

    print(f"   PENDIENTES ({len(validos)}):")
    for i, item in enumerate(validos, 1):
        print(f"     {i:>3}. {item['carpeta'].name}  —  {item['titulo']}")
    if not validos:
        print("     (ninguno)")

    if saltados:
        print(f"\n   CON PROBLEMAS, SE SALTARÁN ({len(saltados)}):")
        for s in saltados:
            print(f"     - {s['carpeta'].name}: {s['problema']}")

    subidos = (sorted((p.name for p in carpeta_subidos.iterdir() if p.is_dir()),
                      key=str.lower)
               if carpeta_subidos.exists() else [])
    print(f"\n   YA SUBIDOS ({len(subidos)}):")
    for nombre in subidos:
        print(f"     ✔ {nombre}")
    if not subidos:
        print("     (ninguno)")
    print()
    return 0


def modo_dry_run(carpeta_videos, cantidad, prueba, salida=None):
    import uploader  # solo para la validación local (no hace llamadas)

    cabecera("Cola de Reels — MODO PRUEBA (no se sube ni se mueve nada)")
    validos, saltados = leer_cola(carpeta_videos)
    avisar_saltados(saltados)

    if not validos:
        aviso(f"No hay vídeos pendientes en {carpeta_videos}")
        return 0

    info(f"API: https://{config.API_HOST}/{config.API_VERSION}")
    info(f"Método de subida: {descripcion_modo()}")
    if config.UPLOAD_MODE in ("auto", "tunel"):
        info("cloudflared: " + ("encontrado" if config.cloudflared_disponible()
                                else "NO encontrado (mira el README)"))
    info(f"Tipo: {'REEL DE PRUEBA (' + config.TRIAL_STRATEGY + ')' if prueba else 'Reel normal'}"
         f" · {'feed + pestaña Reels' if config.SHARE_TO_FEED else 'solo pestaña Reels'}")
    if not shutil.which("ffprobe"):
        info("ffprobe: no instalado (no se comprueban duración, fps ni resolución)")
    problemas = config.validate()
    if problemas:
        aviso("Para la subida real faltará arreglar: " + "; ".join(problemas))

    lote = validos[:cantidad]
    info(f"Pendientes: {len(validos)}. En una ejecución real se publicarían "
         f"{len(lote)}:")
    for n, item in enumerate(lote, 1):
        paso(n, f"Publicaría «{item['carpeta'].name}»")
        avisar_recortes(item)
        try:
            tamano, avisos, datos = uploader.validar_video(item["video"])
            detalle = formato_bytes(tamano)
            if datos and datos.get("duracion"):
                detalle += f", {formato_duracion(datos['duracion'])}"
                if datos.get("ancho"):
                    detalle += f", {datos['ancho']}x{datos['alto']}"
            info(f"Vídeo:      {item['video'].name} ({detalle})")
            for a in avisos:
                aviso(a)
        except InstagramError as e:
            aviso(f"Vídeo:      {item['video'].name} — NO VÁLIDO: {e}")
        info(f"Título:     {item['titulo']}")
        info(f"Hashtags:   {' '.join(item['hashtags']) or '(ninguno)'} "
             f"({len(item['hashtags'])}/{config.MAX_HASHTAGS})")
        info(f"Texto final ({len(item['texto'])}/{config.MAX_CAPTION}): {item['texto']}")
        info(texto_portada(item))
        mover_salida(item["carpeta"].name, salida, dry_run=True)
    print()
    ok("Modo prueba terminado: no se ha conectado con Instagram ni se ha movido nada.")
    print()
    return 0


def modo_subida(carpeta_videos, carpeta_subidos, cantidad, prueba, salida=None):
    import uploader  # solo se importa en la subida real

    cabecera("Cola de Reels — Instagram")
    validos, saltados = leer_cola(carpeta_videos)
    avisar_saltados(saltados)
    if not validos:
        aviso(f"No hay vídeos pendientes en {carpeta_videos}")
        return 0

    problemas = config.validate()
    if problemas:
        for p in problemas:
            error(p)
        info("Revisa el archivo .env (mira el README.md). No se ha subido ni movido nada.")
        return 1

    lote = validos[:cantidad]
    info(f"Pendientes: {len(validos)}. Se publicarán {len(lote)} en esta ejecución.")
    info(f"Método de subida: {descripcion_modo()}")
    if prueba:
        info(f"Se publicarán como REEL DE PRUEBA ({config.TRIAL_STRATEGY}).")

    # 1) Comprobamos que el identificador funciona y corresponde a la cuenta
    paso(1, "Comprobando la cuenta de Instagram")
    # Se usa INSTAGRAM_ACCOUNT_ID del .env; no se pide user_id a la API
    # (ese campo no existe en graph.facebook.com).
    username = uploader.comprobar_cuenta(config.ACCOUNT_ID)
    ok(f"Cuenta: @{username or '?'}")

    # 2) Límite de publicaciones de las últimas 24 h
    paso(2, "Consultando el límite de publicaciones (24 h)")
    usadas, total = uploader.consultar_limite(config.ACCOUNT_ID)
    if usadas is not None and total:
        info(f"Usadas: {usadas} de {total}")
        if usadas >= total:
            raise InstagramError("Has alcanzado el límite de publicaciones de las "
                                 "últimas 24 h. Prueba más tarde.")
        if total - usadas < len(lote):
            lote = lote[:total - usadas]
            aviso(f"Solo quedan {total - usadas} publicaciones: se subirán {len(lote)}.")

    # 3) Publicar uno a uno; si uno falla, paramos y no tocamos nada más
    subidos = 0
    for n, item in enumerate(lote, 1):
        paso(f"3.{n}", f"Publicando «{item['carpeta'].name}»")
        avisar_recortes(item)
        info(f"Vídeo: {item['video'].name} ({formato_bytes(item['video'].stat().st_size)})")
        info(f"Texto: {item['texto']}")
        try:
            r = uploader.publicar_reel(config.ACCOUNT_ID, item["video"], item["texto"],
                                       prueba, portada=item.get("portada"))
        except InstagramError as e:
            error(f"No se pudo publicar «{item['carpeta'].name}»: {e}")
            if es_error_token(e):
                guia_renovar_token()
            elif es_error_limite(e):
                aviso("Es un límite de Instagram: espera unas horas y vuelve a intentarlo.")
            if e.fbtrace_id:
                info(f"fbtrace_id (útil para soporte de Meta): {e.fbtrace_id}")
            info("La carpeta se queda en «videos» sin cambios. Antes de repetir, "
                 "revisa tu perfil por si apareciera publicado.")
            break
        except Exception as e:  # cualquier otro fallo inesperado
            error(f"Error inesperado con «{item['carpeta'].name}»: "
                  f"{type(e).__name__}: {e}")
            info("La carpeta se queda en «videos» sin cambios. Revisa tu perfil "
                 "antes de repetir.")
            break

        ok("¡Publicado en Instagram!" + (" (reel de prueba)" if prueba else ""))
        if r.get("permalink"):
            info(f"Enlace: {r['permalink']}")

        # Solo si la publicación ha ido bien, movemos la carpeta a "subidos"
        try:
            destino = mover_a_subidos(item["carpeta"], carpeta_subidos)
            ok(f"Carpeta movida a: {destino}")
        except OSError as e:
            error(f"El Reel se PUBLICÓ bien, pero no se pudo mover la carpeta a "
                  f"«subidos» ({e}). Muévela a mano para que no se vuelva a subir.")
            return 1
        mover_salida(item["carpeta"].name, salida)   # solo avisa si no puede
        subidos += 1

    print()
    if subidos == len(lote):
        ok(f"Hecho: {subidos} Reel(s) publicado(s). Quedan "
           f"{len(validos) - subidos} pendiente(s).")
        print()
        return 0
    aviso(f"Publicados {subidos} de {len(lote)}. Los demás siguen pendientes.")
    print()
    return 1


# --- Tandas: varios Reels seguidos con espera entre ellos ---------------------------

def confirmar(pregunta):
    try:
        r = input(f"\n   {NEGRITA}{pregunta} [s/n]: {RESET}").strip().lower()
    except EOFError:
        return False
    return r in ("s", "si", "sí", "y", "yes")


def esperar(minutos):
    """Cuenta atrás entre dos Reels. Ctrl+C la interrumpe."""
    fin = time.time() + minutos * 60
    while True:
        quedan = fin - time.time()
        if quedan <= 0:
            break
        m, s = divmod(int(quedan + 0.999), 60)
        print(f"\r   Esperando {m:02d}:{s:02d} antes del siguiente Reel "
              "(Ctrl+C para parar; no se pierde nada)...", end="", flush=True)
        time.sleep(min(1.0, quedan))
    print("\r" + " " * 90 + "\r", end="", flush=True)


def texto_portada(item):
    """Una línea para el listado: si el vídeo lleva portada y cómo se usará."""
    import uploader  # validación local (no hace llamadas)
    portada = item.get("portada")
    if not portada:
        return "Portada: no (sin portada.jpg; Instagram elige el fotograma, como antes)"
    valida, motivo, detalle = uploader.validar_portada(portada)
    if not valida:
        return f"Portada: {portada.name} NO VALE ({motivo}); se publicará sin ella"
    return (f"Portada: sí ({portada.name}, {detalle}) -> cover_url por URL temporal; "
            f"si falla, fotograma de {uploader.THUMB_OFFSET_MS} ms")


def mostrar_tanda(lote):
    """Lista la tanda con su comprobación local. Devuelve [(item, motivo)] no válidos."""
    import uploader  # validación local (no hace llamadas)
    invalidos = []
    for n, item in enumerate(lote, 1):
        try:
            tamano, avisos, datos = uploader.validar_video(item["video"])
            detalle = formato_bytes(tamano)
            if datos and datos.get("duracion"):
                detalle += f", {formato_duracion(datos['duracion'])}"
            estado = "✔"
        except InstagramError as e:
            avisos, detalle, estado = [], f"NO VÁLIDO: {e}", "✖"
            invalidos.append((item, str(e)))
        info(f"{estado} {n}. {item['carpeta'].name}  ({detalle})")
        info(f"      {item['titulo']}")
        info(f"      {' '.join(item['hashtags']) or '(sin hashtags)'}")
        info(f"      {texto_portada(item)}")
        for a in avisos:
            aviso(f"      {a}")
        avisar_recortes(item)
    return invalidos


def explicar_fallo(item, e):
    nombre = item["carpeta"].name
    error(f"La tanda se ha parado en «{nombre}».")
    info(f"Motivo: {e}")
    if es_error_limite(e):
        aviso("Es un LÍMITE de Instagram (publicaciones por día o llamadas a la API). "
              "Espera unas horas y vuelve a lanzar la tanda: seguirá por este vídeo.")
        info("Puedes ver cuántas publicaciones llevas con: python uploader.py --limite")
    if es_error_token(e):
        guia_renovar_token()
    if getattr(e, "fbtrace_id", None):
        info(f"fbtrace_id (útil para soporte de Meta): {e.fbtrace_id}")
    info(f"La carpeta «{nombre}» se queda en la cola SIN cambios, igual que las "
         "siguientes. Antes de repetir, mira tu perfil por si apareciera publicado.")


def modo_tanda(carpeta_videos, carpeta_subidos, n, espera_min, prueba, dry_run,
               salida=None):
    titulo = f"Tanda de {n} Reels" + (" — MODO PRUEBA (no se sube ni se mueve nada)"
                                      if dry_run else "")
    cabecera(titulo)
    validos, saltados = leer_cola(carpeta_videos)
    avisar_saltados(saltados)
    if not validos:
        aviso(f"No hay vídeos pendientes en {carpeta_videos}")
        return 0
    lote = validos[:n]
    if len(lote) < n:
        aviso(f"Solo hay {len(validos)} vídeo(s) pendiente(s): la tanda será de {len(lote)}.")
    info(f"Cola: {carpeta_videos}")
    info(f"Tipo: {'REEL DE PRUEBA (' + config.TRIAL_STRATEGY + ')' if prueba else 'Reel normal'}"
         f" · {'feed + pestaña Reels' if config.SHARE_TO_FEED else 'solo pestaña Reels'}"
         f" · método: {descripcion_modo()}")
    print()
    info(f"VÍDEOS DE LA TANDA ({len(lote)}), en este orden:")
    invalidos = mostrar_tanda(lote)
    total_espera = espera_min * (len(lote) - 1)
    print()
    info(f"Espera entre Reels: {espera_min:g} min (≈ {total_espera:g} min de esperas en total, "
         "más lo que tarde Instagram en procesar cada vídeo).")
    if invalidos:
        for item, motivo in invalidos:
            error(f"«{item['carpeta'].name}» no se puede subir: {motivo}")
        info("Arregla o saca esas carpetas de la cola. No se ha subido ni movido nada.")
        return 1

    problemas = config.validate()
    if dry_run:
        if problemas:
            aviso("Para la subida real faltará arreglar: " + "; ".join(problemas))
        aviso_caducidad_token()
        print()
        for i, item in enumerate(lote, 1):
            info(f"{i}. Publicaría «{item['carpeta'].name}» y, si sale bien, la movería a "
                 f"{carpeta_subidos.name}\\")
            mover_salida(item["carpeta"].name, salida, dry_run=True)
            info(f"   Pie completo ({len(item['texto'])}/{config.MAX_CAPTION} caracteres, "
                 f"{len(item['texto'].splitlines())} línea(s)), exacto entre las marcas:")
            print("-----8<-----")
            print(item["texto"])
            print("----->8-----")
            if i < len(lote):
                info(f"   Esperaría {espera_min:g} min y comprobaría el límite diario.")
        print()
        ok("Modo prueba terminado: no se ha conectado con Instagram ni se ha movido nada.")
        print()
        return 0

    if problemas:
        for p in problemas:
            error(p)
        info("Revisa el archivo .env (mira el README.md). No se ha subido ni movido nada.")
        return 1
    aviso_caducidad_token()
    if not confirmar(f"¿Publico estos {len(lote)} Reels en Instagram?"):
        info("Cancelado. No se ha subido ni movido nada.")
        return 0

    import uploader
    paso(1, "Comprobando la cuenta de Instagram")
    username = uploader.comprobar_cuenta(config.ACCOUNT_ID)
    ok(f"Cuenta: @{username or '?'}")
    paso(2, "Consultando el límite de publicaciones (24 h)")
    usadas, total = uploader.consultar_limite(config.ACCOUNT_ID)
    if usadas is not None and total:
        info(f"Usadas: {usadas} de {total}")
        if usadas >= total:
            error("Has llegado al límite de publicaciones de Instagram de las últimas 24 h. "
                  "No se ha subido nada; prueba dentro de unas horas.")
            return 1
        if total - usadas < len(lote):
            lote = lote[:total - usadas]
            aviso(f"Solo quedan {total - usadas} publicaciones hoy: se subirán {len(lote)}.")

    publicados, fallo = [], None
    try:
        for i, item in enumerate(lote, 1):
            if i > 1:
                esperar(espera_min)
                usadas, total = uploader.consultar_limite(config.ACCOUNT_ID)
                if usadas is not None and total and usadas >= total:
                    fallo = (item, InstagramError(
                        "Se ha llegado al límite de publicaciones de las últimas 24 h.",
                        subcodigo=2207042))
                    break
            paso(f"3.{i}", f"Publicando {i}/{len(lote)}: «{item['carpeta'].name}»")
            info(f"Texto: {item['texto']}")
            try:
                r = uploader.publicar_reel(config.ACCOUNT_ID, item["video"], item["texto"],
                                           prueba, portada=item.get("portada"))
            except InstagramError as e:
                fallo = (item, e)
                break
            except Exception as e:  # fallo inesperado: se trata igual, sin mover nada
                fallo = (item, InstagramError(f"Error inesperado: {type(e).__name__}: {e}"))
                break
            ok("¡Publicado!" + (" (reel de prueba)" if prueba else ""))
            if r.get("permalink"):
                info(f"Enlace: {r['permalink']}")
            try:
                destino = mover_a_subidos(item["carpeta"], carpeta_subidos)
                ok(f"Carpeta movida a: {destino}")
            except OSError as e:
                publicados.append((item, r))
                error(f"«{item['carpeta'].name}» se PUBLICÓ, pero no se pudo mover a "
                      f"«subidos» ({e}). Muévela a mano para que no se suba dos veces. "
                      "La tanda se para aquí.")
                break
            publicados.append((item, r))
            mover_salida(item["carpeta"].name, salida)   # solo avisa si no puede
    except KeyboardInterrupt:
        print()
        aviso("Tanda parada por ti. Lo ya publicado se ha movido a subidos; lo demás "
              "sigue en la cola sin cambios.")

    cabecera("Resumen de la tanda")
    for item, r in publicados:
        ok(f"{item['carpeta'].name}" + (f"  →  {r['permalink']}" if r.get("permalink") else ""))
    if fallo:
        explicar_fallo(*fallo)
    pendientes = len(leer_cola(carpeta_videos)[0])
    print()
    info(f"Publicados en esta tanda: {len(publicados)} de {len(lote)}. "
         f"Quedan {pendientes} en la cola.")
    print()
    return 0 if len(publicados) == len(lote) else 1


# --- Línea de comandos ------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Cola de subida automática de Reels a Instagram.")
    parser.add_argument("-n", "--cantidad", type=int, default=1,
                        help="cuántos vídeos publicar en esta ejecución (por defecto 1)")
    parser.add_argument("--listar", action="store_true",
                        help="lista los vídeos pendientes y los ya subidos")
    parser.add_argument("--dry-run", action="store_true",
                        help="modo prueba: muestra qué publicaría sin conectar con "
                             "Instagram ni mover nada")
    parser.add_argument("--prueba", action="store_true",
                        help="publica como 'reel de prueba' (solo lo ven quienes "
                             "no te siguen; lo publicas del todo desde la app)")
    parser.add_argument("--carpeta", type=Path, default=None,
                        help="carpeta con las subcarpetas de vídeos")
    parser.add_argument("--curiosidades", action="store_true",
                        help="usa la cola de generator "
                             "(INSTAGRAM_COLA_CURIOSIDADES)")
    parser.add_argument("--tanda", type=int, metavar="N",
                        help=f"publica N vídeos seguidos (1-{config.TANDA_MAX}) con una "
                             "espera entre ellos; pide confirmación antes")
    parser.add_argument("--espera", type=float, metavar="MIN",
                        default=config.ESPERA_TANDA_MINUTOS,
                        help="minutos de espera entre Reels en una tanda (por defecto "
                             f"{config.ESPERA_TANDA_MINUTOS})")
    parser.add_argument("--renovar", action="store_true",
                        help="explica cómo renovar el identificador de acceso")
    parser.add_argument("--archivar-subidos", action="store_true",
                        help="(con --curiosidades) mueve a salida\\_subidos las carpetas "
                             "de salida ya publicadas; pide confirmación antes")
    args = parser.parse_args()

    if args.archivar_subidos and not args.curiosidades:
        parser.error("--archivar-subidos solo funciona junto con --curiosidades")
    if args.renovar:
        guia_renovar_token()
        aviso_caducidad_token()
        return 0
    if args.cantidad < 1:
        parser.error("--cantidad debe ser 1 o más")
    if args.tanda is not None and not 1 <= args.tanda <= config.TANDA_MAX:
        parser.error(f"--tanda debe estar entre 1 y {config.TANDA_MAX}")
    if args.espera < 0:
        parser.error("--espera no puede ser negativa")
    prueba = args.prueba or config.TRIAL_REEL
    if (not args.listar and not args.archivar_subidos
            and not comprobar_token_al_empezar(publica=not args.dry_run)):
        return 1

    if args.carpeta is not None:
        carpeta_videos = args.carpeta.expanduser().resolve()
    elif args.curiosidades:
        carpeta_videos = config.COLA_CURIOSIDADES_DIR.expanduser().resolve()
        carpeta_videos.mkdir(parents=True, exist_ok=True)  # cola propia de este proyecto
    else:
        carpeta_videos = config.COLA_VIDEOS_DIR.expanduser().resolve()
    carpeta_subidos = carpeta_videos.parent / config.COLA_SUBIDOS_NOMBRE
    # Solo la cola de curiosidades tiene carpeta "salida" que mover al publicar
    salida = config.CURIOSIDADES_SALIDA if args.curiosidades else None
    if args.curiosidades and salida is None and not args.listar:
        aviso("Falta CURIOSIDADES_SALIDA en el .env: no se moverán las carpetas de salida.")
    if args.archivar_subidos:
        return modo_archivar_subidos(carpeta_subidos, salida, args.dry_run)
    if not carpeta_videos.is_dir():
        error(f"No existe la carpeta de vídeos: {carpeta_videos}")
        info("Indica otra con --carpeta o con INSTAGRAM_COLA_VIDEOS en el .env.")
        return 1

    try:
        if args.listar:
            return modo_listar(carpeta_videos, carpeta_subidos)
        if args.tanda is not None:
            return modo_tanda(carpeta_videos, carpeta_subidos, args.tanda, args.espera,
                              prueba, args.dry_run, salida)
        if args.dry_run:
            return modo_dry_run(carpeta_videos, args.cantidad, prueba, salida)
        return modo_subida(carpeta_videos, carpeta_subidos, args.cantidad, prueba, salida)
    except InstagramError as e:
        error(str(e))
        if es_error_token(e):
            guia_renovar_token()
        elif es_error_limite(e):
            aviso("Es un límite de Instagram: espera unas horas y vuelve a intentarlo.")
        if e.fbtrace_id:
            info(f"fbtrace_id (útil para soporte de Meta): {e.fbtrace_id}")
        info("No se ha movido ninguna carpeta.")
        return 1
    except KeyboardInterrupt:
        print()
        aviso("Cancelado por el usuario. La carpeta en curso NO se ha movido.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
