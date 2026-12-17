"""
montaje.py — Montaje final con ffmpeg (1080x1920, 30 fps, sin música).

  - Planos de 2-3 s: cada escena usa su ilustración y, si dura más, la reutiliza
    con otros encuadres (recortes) y movimientos de cámara (acercar, alejar,
    desplazar). Los cortes caen en huecos entre palabras.
  - Primer segundo: zoom rápido sobre la imagen, destello y el gancho en grande.
  - Cambio de escena (en la pausa de la voz): destello suave y la cámara entra
    acercada y deslizándose hasta asentarse.
  - Subtítulos grandes en grupos de hasta 3 palabras; la palabra que se está
    diciendo se resalta en amarillo (archivo .ass generado aquí).
  - Cifras clave en grande justo cuando se dicen: entran con un golpe de zoom y un
    pequeño rebote, y la imagen da también un golpe de zoom.
  - OPCIONAL: si una escena del guion tiene "infografia" (ver infografias.py), esa
    escena es un único plano con el gráfico animado (sin zoom) en vez de la imagen, y
    sus cifras ya dibujadas en el gráfico no salen además en grande. Sin ese campo,
    todo funciona exactamente igual que antes.
"""

import math
import subprocess

import config
from utils import ErrorProyecto, info, aviso, normalizar
from voz import separar_palabras

AMARILLO_ASS = "&H0000D7FF&"   # #FFD700 en formato BGR de ASS


# --- Subtítulos ASS ---------------------------------------------------------------------

def _t(seg):
    seg = max(0.0, seg)
    h, resto = divmod(seg, 3600)
    m, s = divmod(resto, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _esc(texto):
    return texto.replace("\\", "").replace("{", "(").replace("}", ")")


def _grupos(palabras, max_palabras=3, max_letras=16):
    grupos, actual = [], []
    for p in palabras:
        letras = sum(len(x["texto"]) + 1 for x in actual) + len(p["texto"])
        if actual and (len(actual) >= max_palabras or letras > max_letras
                       or p["escena"] != actual[-1]["escena"]):
            grupos.append(actual)
            actual = []
        actual.append(p)
    if actual:
        grupos.append(actual)
    return grupos


def _buscar_en_palabras(objetivo, palabras):
    """
    Busca 'objetivo' (ya normalizado: «2.209 km» -> «2209km») en la secuencia de
    palabras, comparando letra a letra sin espacios ni signos. Así da igual cómo
    haya partido Azure el texto («2.209 km», «2.209» + «km», «1923 a 5.335 km»...).
    Devuelve (índice de la primera palabra, fracción dentro de ella, índice de la
    última) o None.
    """
    letras, dueno, pos_en_palabra = [], [], []
    for k, p in enumerate(palabras):
        n = normalizar(p["texto"])
        for j, ch in enumerate(n):
            letras.append(ch)
            dueno.append(k)
            pos_en_palabra.append(j / max(len(n), 1))
    cadena = "".join(letras)
    pos = cadena.find(objetivo)
    if pos < 0:
        return None
    return dueno[pos], pos_en_palabra[pos], dueno[pos + len(objetivo) - 1]


def _momento_cifra(cifra, tiempos):
    """Devuelve (inicio, fin) en segundos para mostrar la cifra, o None."""
    frase = cifra.get("frase", "")
    objetivo = normalizar(frase.replace(" ", ""))
    if not objetivo:
        return None
    escena = int(cifra.get("escena", 1)) - 1
    todas = tiempos["palabras"]
    de_escena = [p for p in todas if p["escena"] == escena]
    encontrado = None
    for lista in (de_escena, todas):
        encontrado = _buscar_en_palabras(objetivo, lista)
        if not encontrado:
            # Plan B: solo los dígitos («2209»), por si Azure escribió la unidad distinta
            digitos = "".join(ch for ch in objetivo if ch.isdigit())
            if len(digitos) >= 2:
                encontrado = _buscar_en_palabras(digitos, lista)
        if encontrado:
            break
    if not encontrado:
        return None
    a, fraccion, b = encontrado
    pa, pb = lista[a], lista[b]
    inicio = pa["inicio"] + fraccion * max(0.0, pa["fin"] - pa["inicio"])
    fin = min(max(pb["fin"] + 0.8, inicio + 2.0), inicio + 3.2)
    return inicio, fin


def fin_gancho(guion, tiempos):
    """Segundo en que desaparece el gancho grande de arriba (0 si no hay gancho)."""
    escena0 = [p for p in tiempos["palabras"] if p["escena"] == 0]
    if not escena0 or not (guion.get("escenas") or [{}])[0].get("texto"):
        return 0.0
    fin_g = escena0[-1]["fin"] + 0.3
    if len(tiempos["escenas"]) > 1:
        fin_g = min(fin_g, tiempos["escenas"][1])
    return fin_g


def momentos_cifras(guion, tiempos, avisar=True):
    """[(inicio, fin, cifra)] ordenadas; si dos van seguidas, la primera se corta.
    Las cifras que caerían mientras se ve el gancho no se muestran (ya va en el gancho)."""
    eventos = []
    tapa = fin_gancho(guion, tiempos)
    for c in guion.get("cifras") or []:
        if not c.get("en_narracion"):
            continue
        momento = _momento_cifra(c, tiempos)
        if not momento:
            if avisar:
                aviso(f"No se encontró el momento de la cifra «{c.get('frase')}»; "
                      "no se mostrará.")
            continue
        if momento[0] < tapa:
            if avisar:
                info(f"La cifra «{c.get('frase')}» se dice durante el gancho; "
                     "no sale en grande.")
            continue
        eventos.append([momento[0], momento[1], c])
    eventos.sort(key=lambda x: x[0])
    for k in range(len(eventos) - 1):
        eventos[k][1] = max(eventos[k][0] + 0.4, min(eventos[k][1], eventos[k + 1][0] - 0.02))
    return [tuple(e) for e in eventos]


def _lineas_gancho(texto, max_letras=14):
    lineas, actual = [], ""
    for w in texto.split():
        if actual and len(actual) + 1 + len(w) > max_letras:
            lineas.append(actual)
            actual = w
        else:
            actual = f"{actual} {w}".strip()
    if actual:
        lineas.append(actual)
    return lineas


def crear_ass(guion, tiempos, ruta, cortes=None):
    f = config.FUENTE_SUBTITULOS
    W, H = config.ANCHO, config.ALTO
    lineas = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}",
        f"PlayResY: {H}", "WrapStyle: 2", "ScaledBorderAndShadow: yes", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Sub,{f},84,&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,-1,0,0,0,100,100,"
        "1,0,1,7,3,2,90,90,520,1",
        f"Style: Cifra,{f},140,{AMARILLO_ASS},&H00FFFFFF,&H00000000,&H96000000,-1,0,0,0,"
        "100,100,2,0,1,9,5,8,60,60,430,1",
        f"Style: Gancho,{f},100,&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,-1,0,0,0,"
        "100,100,1,0,1,9,5,8,60,60,300,1",
        "Style: Destello,Arial,10,&H00FFFFFF,&H00FFFFFF,&H00FFFFFF,&H00FFFFFF,0,0,0,0,"
        "100,100,0,0,1,0,0,7,0,0,0,1",
        "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]

    # Subtítulos palabra a palabra (sin cambios)
    grupos = _grupos(tiempos["palabras"])
    for g_i, grupo in enumerate(grupos):
        siguiente = grupos[g_i + 1][0]["inicio"] if g_i + 1 < len(grupos) else None
        for j, p in enumerate(grupo):
            inicio = p["inicio"]
            if j + 1 < len(grupo):
                fin = grupo[j + 1]["inicio"]
            else:
                fin = p["fin"] + 0.25
                if siguiente is not None:
                    fin = min(fin, siguiente)
            fin = max(fin, inicio + 0.05)
            partes = []
            for k, w in enumerate(grupo):
                texto = _esc(w["texto"].upper())
                if k == j:
                    texto = f"{{\\c{AMARILLO_ASS}\\fscx112\\fscy112}}{texto}{{\\r}}"
                partes.append(texto)
            lineas.append(f"Dialogue: 1,{_t(inicio)},{_t(fin)},Sub,,0,0,0,,{' '.join(partes)}")

    # Cifras en grande: golpe de zoom (entra enorme), rebote y asentamiento
    cifras = momentos_cifras(guion, tiempos)
    for ini, fin, c in cifras:
        texto = _esc(str(c.get("texto_pantalla") or c.get("frase")).upper())[:20]
        tam = min(150, int(W * 0.86 / (0.78 * max(len(texto), 1))))
        anim = (f"{{\\fs{tam}\\fscx140\\fscy140\\alpha&HFF&"
                f"\\t(0,90,\\alpha&H00&)"
                f"\\t(0,200,\\fscx95\\fscy95)"
                f"\\t(200,320,\\fscx102\\fscy102)"
                f"\\t(320,420,\\fscx100\\fscy100)\\fad(0,220)}}")
        lineas.append(f"Dialogue: 2,{_t(ini)},{_t(fin)},Cifra,,0,0,0,,{anim}{texto}")

    # Gancho en grande arriba, mientras se dice la primera escena
    # (las cifras que caen en ese tramo ya se han quitado en momentos_cifras)
    texto_gancho = (guion.get("escenas") or [{}])[0].get("texto", "")
    fin_g = fin_gancho(guion, tiempos)
    if fin_g > 0:
        partes = _lineas_gancho(_esc(texto_gancho.upper()))
        largo = max(len(x) for x in partes)
        tam = min(112, int(W * 0.88 / (0.74 * max(largo, 1))))
        anim = (f"{{\\fs{tam}\\fscx130\\fscy130\\alpha&HFF&\\t(0,100,\\alpha&H00&)"
                f"\\t(0,220,\\fscx96\\fscy96)\\t(220,340,\\fscx102\\fscy102)"
                f"\\t(340,440,\\fscx100\\fscy100)\\fad(0,220)}}")
        # «¿SABÍAS QUE» en amarillo, el resto en blanco
        texto_ass = "\\N".join(partes)
        if texto_ass.startswith("¿SABÍAS QUE"):
            texto_ass = (f"{{\\c{AMARILLO_ASS}}}¿SABÍAS QUE{{\\c&H00FFFFFF&}}"
                         + texto_ass[len("¿SABÍAS QUE"):])
        lineas.append(f"Dialogue: 3,{_t(0)},{_t(fin_g)},Gancho,,0,0,0,,{anim}{texto_ass}")

    # Destellos muy suaves y cortos: al empezar el vídeo y solo en algunos cambios de
    # escena (1 de cada DESTELLO_CADA); el resto son cortes limpios.
    rect = f"m 0 0 l {W} 0 {W} {H} 0 {H}"
    opacidad = max(0.0, min(1.0, config.DESTELLO_OPACIDAD))
    alfa = f"&H{round(255 * (1 - opacidad)):02X}&"
    dur = config.DESTELLO_DURACION
    cada = max(0, config.DESTELLO_CADA)
    for k, t0 in enumerate(cortes or []):
        if k and (not cada or k % cada):
            continue
        lineas.append(
            f"Dialogue: 0,{_t(t0)},{_t(t0 + dur)},Destello,,0,0,0,,"
            f"{{\\an7\\pos(0,0)\\bord0\\shad0\\1c&HFFFFFF&\\alpha{alfa}"
            f"\\t(0,{int(dur * 1000)},\\alpha&HFF&)\\p1}}{rect}{{\\p0}}")

    ruta.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    return ruta


# --- Planos (cortes cada 3,5-4,5 s) --------------------------------------------------------------

# Encuadres de la misma ilustración: (fracción del ancho/alto que se ve, centro x, centro y).
# Las ilustraciones son 9:16, así que el recorte también lo es.
GENERAL = (1.0, 0.5, 0.5)
ENCUADRES = [
    (0.74, 0.50, 0.45),   # plano medio, algo arriba
    (0.70, 0.38, 0.52),   # detalle a la izquierda
    (0.70, 0.62, 0.52),   # detalle a la derecha
    (0.72, 0.50, 0.60),   # plano medio, algo abajo
]
MOVIMIENTOS = ["acercar", "izquierda", "alejar", "derecha", "subir"]


def cortes_escenas(tiempos):
    """Momento del cambio de escena: en mitad de la pausa entre una frase y la siguiente."""
    inicios = tiempos["escenas"]
    cortes = [0.0]
    for k in range(1, len(inicios)):
        ini = inicios[k]
        anteriores = [p["fin"] for p in tiempos["palabras"]
                      if p["escena"] == k - 1 and p["fin"] <= ini + 0.05]
        fin_prev = max(anteriores) if anteriores else ini
        corte = (fin_prev + ini) / 2 if ini > fin_prev else ini - 0.05
        cortes.append(max(corte, cortes[-1] + 0.8))
    return cortes


def _divisiones(a, b, palabras, primera=None):
    """Puntos de corte dentro de [a, b] para planos de PLANO_MIN-PLANO_MAX s, en huecos
    entre palabras."""
    puntos = []
    if primera:
        puntos.append(a + primera)
        a = a + primera
    dur = b - a
    n = max(1, math.ceil(dur / config.PLANO_MAX - 1e-6))
    if n > 1 and dur / n < config.PLANO_MIN * 0.85:
        n -= 1
    huecos = [(p["fin"] + q["inicio"]) / 2 for p, q in zip(palabras, palabras[1:])]
    for i in range(1, n):
        ideal = a + i * dur / n
        cerca = [h for h in huecos if abs(h - ideal) <= 0.6]
        t = min(cerca, key=lambda h: abs(h - ideal)) if cerca else ideal
        hueco_min = max(1.2, config.PLANO_MIN * 0.7)
        if t - (puntos[-1] if puntos else a) >= hueco_min and b - t >= hueco_min:
            puntos.append(t)
    return puntos


def planificar_planos(tiempos, total, sin_cortes=()):
    """Lista de planos: {imagen, ini, fin, encuadre, mov, tipo} sobre la rejilla de fotogramas.
    Las escenas de 'sin_cortes' (con infografía) son un solo plano."""
    cortes = cortes_escenas(tiempos)
    fines = cortes[1:] + [total]
    planos = []
    for k, (a, b) in enumerate(zip(cortes, fines)):
        palabras = [p for p in tiempos["palabras"] if p["escena"] == k]
        limites = [a, b] if k in sin_cortes else [a] + _divisiones(a, b, palabras) + [b]
        for i, (x, y) in enumerate(zip(limites, limites[1:])):
            if i == 0:
                encuadre, tipo = GENERAL, ("gancho" if k == 0 else "escena")
            else:
                encuadre, tipo = ENCUADRES[(k + i - 1) % len(ENCUADRES)], "corte"
            mov = "acercar" if tipo == "gancho" else MOVIMIENTOS[(k * 2 + i) % len(MOVIMIENTOS)]
            planos.append({"imagen": k, "ini": x, "fin": y, "encuadre": encuadre,
                           "mov": mov, "tipo": tipo, "lado": 1 if k % 2 else -1,
                           "infografia": k in sin_cortes})
    # Rejilla de fotogramas: cada plano dura un número entero de fotogramas
    fps = config.FPS
    for p in planos:
        p["f0"], p["f1"] = round(p["ini"] * fps), round(p["fin"] * fps)
    planos = [p for p in planos if p["f1"] > p["f0"]]
    return planos, cortes


def _expresiones(p, cifras):
    """(zoom, x, y) como expresiones de ffmpeg con t = tiempo dentro del plano."""
    d = (p["f1"] - p["f0"]) / config.FPS
    Z = config.ZOOM
    mov = p["mov"]
    if mov == "acercar":
        base = f"1+{Z}*t/{d:.3f}"
    elif mov == "alejar":
        base = f"1+{Z}*(1-t/{d:.3f})"
    else:
        base = f"{1 + Z + 0.02:.3f}"            # margen para desplazar la cámara
    # Sin empujones al entrar en cada escena: el movimiento es lento y continuo.
    # Solo el gancho tiene un golpe de zoom suave de entrada (sube y se asienta).
    empuje = ""
    if p["tipo"] == "gancho":
        empuje = "+0.06*sin(PI*min(t,0.9)/0.9)*max(0,1-t/0.9)"
    # Golpe de zoom suave y breve cuando aparece una cifra dentro de este plano
    golpes = ""
    for ini, _, _ in cifras:
        tc = ini - p["f0"] / config.FPS
        if 0 <= tc < d:
            golpes += (f"+0.03*between(t,{tc:.3f},{tc + 0.6:.3f})"
                       f"*sin(PI*(t-{tc:.3f})/0.6)")
    zoom = f"({base}{empuje}{golpes})"

    P = config.PANEO
    if mov == "izquierda":
        fx = f"{P}*(1-2*t/{d:.3f})"
    elif mov == "derecha":
        fx = f"{P}*(2*t/{d:.3f}-1)"
    else:
        fx = "0"
    fy = f"{P}*(1-2*t/{d:.3f})" if mov == "subir" else "0"
    x = f"clip((iw-ow)/2*(1+{fx}),0,iw-ow)"
    y = f"clip((ih-oh)/2*(1+{fy}),0,ih-oh)"
    return zoom, x, y


def montar(guion, tiempos, imagenes, audio, salida, carpeta_trabajo, audio_silencio=False):
    """Crea el .mp4 final. 'audio' es la ruta del .wav (o None con audio_silencio)."""
    if not config.ffmpeg_disponible():
        raise ErrorProyecto("No se encuentra ffmpeg. Instálalo con: winget install Gyan.FFmpeg")

    # Por si el palabras.json es de antes del arreglo: separa «2.209 km» en dos palabras
    tiempos = dict(tiempos, palabras=separar_palabras(tiempos["palabras"]))
    total = round((tiempos["duracion"] + config.COLA_FINAL) * config.FPS) / config.FPS
    infos = {}
    if any((e or {}).get("infografia") for e in guion.get("escenas") or []):
        import infografias
        infos = infografias.escenas_con_infografia(guion)
        if infos:
            # La cifra que ya sale en el gráfico no salta además en grande
            guion = dict(guion, cifras=[c for c in guion.get("cifras") or []
                                        if not infografias.cifra_en_grafico(c, infos)])
    planos, cortes = planificar_planos(tiempos, total, sin_cortes=set(infos))
    crear_ass(guion, tiempos, carpeta_trabajo / "subs.ass", cortes)
    cifras = momentos_cifras(guion, tiempos, avisar=False)
    W, H, fps = config.ANCHO, config.ALTO, config.FPS

    # Una entrada por plano (la misma ilustración puede entrar varias veces, con
    # otro encuadre): así ffmpeg no tiene que guardar fotogramas en memoria.
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-stats"]
    for p in planos:
        img = imagenes[min(p["imagen"], len(imagenes) - 1)]
        cuadros = p["f1"] - p["f0"]
        if p["infografia"]:
            clip = infografias.generar_clip(infos[p["imagen"]], (cuadros + 2) / fps,
                                            carpeta_trabajo / f"info_{p['imagen'] + 1:02d}.mp4")
            info(f"Infografía de la escena {p['imagen'] + 1}: {clip.name}")
            cmd += ["-i", clip.name]
            continue
        cmd += ["-loop", "1", "-framerate", str(fps), "-t", f"{(cuadros + 2) / fps:.3f}",
                "-i", img.name]
    if audio_silencio:
        cmd += ["-f", "lavfi", "-t", f"{total:.3f}", "-i", "anullsrc=r=48000:cl=mono"]
    else:
        cmd += ["-i", audio.name]
    n_in = len(planos)
    filtros = []
    entrada = {j: f"[{j}:v]" for j in range(len(planos))}

    for j, p in enumerate(planos):
        if p["infografia"]:                 # el clip ya es 1080x1920 y va sin zoom
            filtros.append(f"{entrada[j]}trim=end_frame={p['f1'] - p['f0']},"
                           f"setpts=PTS-STARTPTS,setsar=1,fps={fps},format=yuv420p[p{j}]")
            continue
        f, cx, cy = p["encuadre"]
        x0, y0 = max(0.0, min(1 - f, cx - f / 2)), max(0.0, min(1 - f, cy - f / 2))
        zoom, x, y = _expresiones(p, cifras)
        cuadros = p["f1"] - p["f0"]
        recorte = ("" if f >= 1 else
                   f"crop=w='iw*{f:.3f}':h='ih*{f:.3f}':x='iw*{x0:.3f}':y='ih*{y0:.3f}',")
        filtros.append(
            f"{entrada[j]}trim=end_frame={cuadros},setpts=PTS-STARTPTS,{recorte}"
            f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},"
            f"scale=w='2*trunc({W}*{zoom}/2)':h='2*trunc({H}*{zoom}/2)':eval=frame:"
            f"flags=bicubic,"
            f"crop={W}:{H}:x='{x}':y='{y}',setsar=1,fps={fps},format=yuv420p[p{j}]")
    filtros.append("".join(f"[p{j}]" for j in range(len(planos)))
                   + f"concat=n={len(planos)}:v=1:a=0[vcat]")
    filtros.append("[vcat]subtitles=subs.ass,format=yuv420p[vout]")
    filtros.append(f"[{n_in}:a]apad,atrim=0:{total:.3f}[aout]")
    (carpeta_trabajo / "filtro.txt").write_text(";\n".join(filtros), encoding="utf-8")

    cmd += ["-/filter_complex", "filtro.txt", "-map", "[vout]", "-map", "[aout]",
            "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-r", str(fps),
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
            "-movflags", "+faststart", "-t", f"{total:.3f}", str(salida.resolve())]

    media = total / max(len(planos), 1)
    info(f"Montando el vídeo con ffmpeg ({len(imagenes)} escenas, {len(planos)} planos de "
         f"~{media:.1f} s, {total:.1f} s)...")
    r = subprocess.run(cmd, cwd=carpeta_trabajo, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0 or not salida.exists():
        raise ErrorProyecto(f"ffmpeg falló:\n{r.stderr[-1500:]}")
    return salida, total
