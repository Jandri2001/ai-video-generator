"""
infografias.py — Clips de gráfico animado (1080x1920, 30 fps, sin audio) para escenas
con una cifra. Sin IA y sin coste: se dibuja con ffmpeg + libass (lo mismo que los
subtítulos y la portada), sin dependencias nuevas.

Tipos (campo "infografia" de una escena del guion.json):
  - velocimetro: {"tipo": "velocimetro", "valor": 503, "maximo": 600, "unidad": "km/h"}
  - barras:      {"tipo": "barras", "unidad": "km", "items": [
                     {"etiqueta": "Recta", "valor": 7, "texto": "7 km"}, ...], "clave": 0}
  - comparador:  {"tipo": "comparador", "a": 26, "b": 30, "unidad": "psi",
                  "etiquetas": ["Antes", "Después"]}

Estilo: de fondo, la imagen de esa escena (trabajo/img_NN.jpg) desenfocada y oscurecida
un 65 % (si no existe, fondo oscuro liso); misma fuente que los subtítulos
(config.FUENTE_SUBTITULOS), blanco y amarillo #FFD700 para la cifra clave. El gráfico
ocupa una caja de 780 px de alto (y=410-1190, ≈58 % de la altura útil de un Reel,
y≈250-1600, sin la interfaz de Instagram), centrada entre el gancho (arriba) y los
subtítulos (abajo, desde y≈1290). Se anima ~1,5 s (ease-out); después la cifra amarilla
hace un pulso suave (100 % -> 104 % -> 100 %, 1 s) y queda quieta hasta el final.

Regla de datos: los valores (no el "maximo", que es solo la escala) deben estar entre
las cifras del guion de ESA escena (campo "cifras") con fuente_url y verificada: true.
Nunca en la escena 1 (el gancho). Si no, la escena se monta con su imagen, como siempre.

Prueba suelta: python infografias.py demo <carpeta>
"""

import math
import re
import subprocess
import sys
from pathlib import Path

import config
from utils import ErrorProyecto, aviso

W, H, FPS = config.ANCHO, config.ALTO, config.FPS
FONDO = "0x12161C"
AMARILLO = "&H00D7FF&"      # #FFD700 (BGR)
BLANCO = "&HFFFFFF&"
GRIS = "&H9A948E&"          # #8E949A
PISTA = "&H3A332C&"         # #2C333A
OSCURO = "&H1C1612&"        # = fondo
INICIO_ANIM = 0.20          # s tras el corte de escena
DUR_ANIM = 1.5              # s que tarda en animarse
ZONA_ARRIBA, ZONA_ABAJO = 410, 1190   # caja del gráfico (780 px), centrada en y=800
OSCURECER_FONDO = 0.65      # opacidad del velo negro sobre la imagen de fondo
DESENFOQUE = 15             # sigma del desenfoque gaussiano del fondo
# Pulso de la cifra amarilla tras la animación (escala 100 -> 104 -> 100 % en 1 s)
PULSO = "\\t(0,500,\\fscx104\\fscy104)\\t(500,1000,\\fscx100\\fscy100)"


# --- Utilidades --------------------------------------------------------------------------

def _ease(p):
    p = max(0.0, min(1.0, p))
    return 1 - (1 - p) ** 3


def _cs(seg):
    """Tiempo ASS (centésimas, redondeando hacia abajo: cada fotograma cae en su evento)."""
    c = int(math.floor(seg * 100 + 1e-6))
    h, c = divmod(c, 360000)
    m, c = divmod(c, 6000)
    return f"{h}:{m:02d}:{c // 100:02d}.{c % 100:02d}"


def formato_numero(v, decimales=0):
    if decimales:
        return f"{v:.{decimales}f}".replace(".", ",")
    n = int(round(v))
    return f"{n:,}".replace(",", ".") if abs(n) >= 10000 else str(n)


def _decimales(*valores):
    return 1 if any(abs(float(v) - round(float(v))) > 1e-9 for v in valores) else 0


def _poligono(puntos):
    p = [f"{x:.1f} {y:.1f}" for x, y in puntos]
    return f"m {p[0]} l " + " ".join(p[1:])


def _forma(puntos, color, alfa="00"):
    return (f"{{\\an7\\pos(0,0)\\bord0\\shad0\\1c{color}\\1a&H{alfa}&\\p1}}"
            f"{_poligono(puntos)}{{\\p0}}")


def _rect(x0, y0, x1, y1, color, alfa="00"):
    return _forma([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], color, alfa)


def _circulo(cx, cy, r, color):
    return _forma([(cx + r * math.cos(a * math.pi / 24), cy + r * math.sin(a * math.pi / 24))
                   for a in range(48)], color)


def _texto(x, y, txt, tam, color=BLANCO, an=5, alfa="00"):
    return (f"{{\\an{an}\\pos({x:.0f},{y:.0f})\\fs{tam}\\1c{color}\\1a&H{alfa}&"
            f"\\bord0\\shad0}}{txt}")


class _Escena:
    """Acumula eventos ASS: fijos (todo el clip) y por fotograma (la animación)."""

    def __init__(self, duracion):
        self.dur = duracion
        self.eventos = []
        self.n_anim = round(DUR_ANIM * FPS)
        self.f_ini = round(INICIO_ANIM * FPS)

    def fijo(self, capa, texto):
        self.eventos.append((capa, 0.0, self.dur + 1, texto))

    def animado(self, dibujar):
        """dibujar(e) -> [(capa, texto[, pulso])], con e = progreso suavizado 0..1. Un evento
        por fotograma mientras anima; luego el estado final queda quieto, y los textos con
        pulso=True laten una vez (un único evento continuo: sin parpadeo)."""
        ultimo = self.f_ini + self.n_anim
        t = lambda f: f / FPS
        for capa, txt, *_ in dibujar(0.0):
            self.eventos.append((capa, 0.0, t(self.f_ini + 1), txt))
        for f in range(self.f_ini + 1, ultimo):
            e = _ease((f - self.f_ini) / self.n_anim)
            for capa, txt, *_ in dibujar(e):
                self.eventos.append((capa, t(f), t(f + 1), txt))
        for capa, txt, *pulso in dibujar(1.0):
            if pulso and pulso[0]:
                txt = txt.replace("}", PULSO + "}", 1)
            self.eventos.append((capa, t(ultimo), self.dur + 1, txt))

    def despues(self, capa, texto, aparicion=0.3, pulso=False):
        """Aparece (fundido) al terminar la animación; con pulso, late una vez después."""
        ini = (self.f_ini + self.n_anim) / FPS
        ms = int(aparicion * 1000)
        extra = (f"\\t({ms},{ms + 500},\\fscx104\\fscy104)"
                 f"\\t({ms + 500},{ms + 1000},\\fscx100\\fscy100)") if pulso else ""
        self.eventos.append((capa, ini, self.dur + 1,
                             texto.replace("}", f"\\fad({ms},0){extra}}}", 1)))

    def ass(self):
        f = config.FUENTE_SUBTITULOS
        cab = [
            "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {W}", f"PlayResY: {H}",
            "WrapStyle: 2", "ScaledBorderAndShadow: yes", "", "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
            "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
            "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
            f"Style: Info,{f},60,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,"
            "100,100,0,0,1,0,0,5,0,0,0,1",
            "", "[Events]",
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        ]
        ev = [f"Dialogue: {c},{_cs(a)},{_cs(b)},Info,,0,0,0,,{t}"
              for c, a, b, t in sorted(self.eventos, key=lambda x: (x[1], x[0]))]
        return "\n".join(cab + ev) + "\n"


def _paso_bonito(maximo, divisiones=6):
    bruto = maximo / divisiones
    base = 10 ** math.floor(math.log10(bruto))
    for m in (1, 2, 2.5, 5, 10):
        if m * base >= bruto:
            return m * base
    return 10 * base


# --- Tipos ---------------------------------------------------------------------------------

def _velocimetro(esc, d):
    valor, maximo = float(d["valor"]), float(d["maximo"])
    unidad = str(d.get("unidad", "")).upper()
    dec = _decimales(valor)
    # Arco de y=410 (arriba) a y=860 (centro); cifra y unidad debajo, hasta y≈1190
    cx, cy, R, G = 540, ZONA_ARRIBA + 450, 412, 76   # centro, radio medio, grosor del arco
    ro, ri = R + G / 2, R - G / 2

    def punto(r, frac):
        a = math.pi * (1 - frac)
        return cx + r * math.cos(a), cy - r * math.sin(a)

    def banda(f0, f1, color):
        n = max(2, int(abs(f1 - f0) * 90) + 1)
        ext = [punto(ro, f0 + (f1 - f0) * i / n) for i in range(n + 1)]
        inn = [punto(ri, f0 + (f1 - f0) * i / n) for i in range(n, -1, -1)]
        return _forma(ext + inn, color)

    esc.fijo(0, banda(0, 1, PISTA))
    paso = _paso_bonito(maximo)
    k = 0
    while k * paso <= maximo + 1e-9:
        fr = k * paso / maximo
        a = math.pi * (1 - fr)
        nx, ny = math.cos(a), -math.sin(a)
        tx, ty = -ny, nx                       # tangente
        p0, p1 = (cx + (ri - 38) * nx, cy + (ri - 38) * ny), (cx + (ri - 10) * nx, cy + (ri - 10) * ny)
        esc.fijo(1, _forma([(p0[0] + 3 * tx, p0[1] + 3 * ty), (p1[0] + 3 * tx, p1[1] + 3 * ty),
                            (p1[0] - 3 * tx, p1[1] - 3 * ty), (p0[0] - 3 * tx, p0[1] - 3 * ty)],
                           GRIS))
        lx, ly = cx + (ri - 90) * nx, cy + (ri - 90) * ny
        esc.fijo(1, _texto(lx, ly, formato_numero(k * paso, 1 if paso % 1 else 0), 42, GRIS))
        k += 1

    def dibujar(e):
        v = valor * e
        fr = min(1.0, v / maximo)
        capas = []
        if fr > 0.002:
            capas.append((2, banda(0, fr, AMARILLO)))
        a = math.pi * (1 - fr)
        nx, ny = math.cos(a), -math.sin(a)
        tx, ty = -ny, nx
        punta = (cx + (ro - 6) * nx, cy + (ro - 6) * ny)
        capas.append((3, _forma([punta, (cx + 15 * tx, cy + 15 * ty), (cx - 24 * nx, cy - 24 * ny),
                                 (cx - 15 * tx, cy - 15 * ty)], BLANCO)))
        capas.append((4, _circulo(cx, cy, 32, BLANCO)))
        capas.append((5, _circulo(cx, cy, 13, OSCURO)))
        capas.append((3, _texto(cx, cy + 160, formato_numero(v, dec), 250, AMARILLO), True))
        return capas

    esc.animado(dibujar)
    if unidad:
        esc.fijo(3, _texto(cx, cy + 290, unidad, 90, BLANCO))


def _barras(esc, d):
    items = list(d.get("items") or [])[:3]
    if len(items) < 2:
        raise ErrorProyecto("barras necesita 2 o 3 elementos.")
    unidad = str(d.get("unidad", "")).upper()
    clave = int(d.get("clave", 0))
    maximo = max(float(x["valor"]) for x in items)
    dec = _decimales(*[x["valor"] for x in items])
    x0, x1 = 90, 990
    largo = x1 - x0
    n = len(items)
    # Fila de textos + barra (con 2 elementos, barras gruesas; con 3, algo más finas). El
    # hueco entre bloques se ajusta para llenar justo la caja ZONA_ARRIBA-ZONA_ABAJO.
    y_barra, alto_barra, tam_valor, tope_etiq = ((130, 190, 120, 90) if n == 2
                                                 else (110, 125, 100, 80))
    alto_item = y_barra + alto_barra
    bloque = alto_item + (ZONA_ABAJO - ZONA_ARRIBA - n * alto_item) / (n - 1)
    y_ini = ZONA_ARRIBA
    y_txt = y_barra / 2 - 5
    # La etiqueta, lo más grande posible sin chocar con el valor de su misma línea;
    # mismo tamaño para todas.
    letra = 0.56                          # ancho medio de letra (como en portada.py)
    finales = [str(it.get("texto") or f"{formato_numero(float(it['valor']), dec)} {unidad}")
               for it in items]
    tam_etiq = min([tope_etiq] + [int((largo - letra * tam_valor * len(f.strip()) - 50)
                               / (letra * max(len(str(it.get("etiqueta", ""))), 1)))
                           for it, f in zip(items, finales)])
    tam_etiq = max(44, tam_etiq)

    for i, it in enumerate(items):
        y = y_ini + i * bloque
        esc.fijo(0, _texto(x0, y + y_txt, str(it.get("etiqueta", "")).upper(), tam_etiq, BLANCO,
                           an=4))
        esc.fijo(0, _rect(x0, y + y_barra, x1, y + y_barra + alto_barra, PISTA))

    def dibujar(e):
        capas = []
        for i, it in enumerate(items):
            y = y_ini + i * bloque
            v = float(it["valor"])
            ancho = largo * v / maximo * e                 # proporción exacta
            color = AMARILLO if i == clave else BLANCO
            if ancho > 1:
                capas.append((1, _rect(x0, y + y_barra, x0 + ancho, y + y_barra + alto_barra,
                                       color)))
            if it.get("texto"):
                alfa = f"{round(255 * (1 - e)):02X}"
                txt = str(it["texto"]).upper()
            else:
                alfa, txt = "00", f"{formato_numero(v * e, dec)} {unidad}".strip()
            capas.append((1, _texto(x1, y + y_txt, txt, tam_valor, color, an=6, alfa=alfa),
                          i == clave))
        return capas

    esc.animado(dibujar)


def _comparador(esc, d):
    a, b = float(d["a"]), float(d["b"])
    unidad = str(d.get("unidad", "")).upper()
    etiquetas = list(d.get("etiquetas") or ["", ""])[:2] + ["", ""]
    dec = _decimales(a, b)
    base, alto_max, ancho = 1130, 520, 230
    centros = (290, 790)
    mayor = max(abs(a), abs(b)) or 1
    for xc, et in zip(centros, etiquetas):
        esc.fijo(0, _rect(xc - ancho / 2, base - alto_max, xc + ancho / 2, base, PISTA))
        esc.fijo(0, _texto(xc, base + 55, str(et).upper(), 50, GRIS))

    def dibujar(e):
        capas = []
        for xc, v, color in ((centros[0], a, BLANCO), (centros[1], b, BLANCO)):
            h = alto_max * abs(v) / mayor * e              # proporción exacta
            if h > 1:
                capas.append((1, _rect(xc - ancho / 2, base - h, xc + ancho / 2, base, color)))
            capas.append((2, _texto(xc, base - h - 60, formato_numero(v * e, dec), 100, BLANCO)))
        return capas

    esc.animado(dibujar)
    dif = b - a
    signo = "+" if dif > 0 else ("−" if dif < 0 else "")
    txt = f"{signo}{formato_numero(abs(dif), dec)} {unidad}".strip()
    y = base - alto_max - 200
    esc.despues(3, _texto(540, y, txt, 110, AMARILLO), pulso=True)
    # Flecha de la izquierda a la derecha, bajo la diferencia
    ya = y + 95
    esc.despues(3, _forma([(330, ya - 7), (720, ya - 7), (720, ya - 24), (760, ya),
                           (720, ya + 24), (720, ya + 7), (330, ya + 7)], AMARILLO))
    if unidad:
        esc.fijo(0, _texto(540, base + 125, unidad, 56, GRIS))


TIPOS = {"velocimetro": _velocimetro, "barras": _barras, "comparador": _comparador}


# --- Validación: solo cifras del guion -------------------------------------------------

def _numeros(texto):
    """Números de un texto de cifra («2.220 kW» -> 2220, «2,5 s» -> 2.5)."""
    out = []
    for m in re.findall(r"\d[\d.,]*", str(texto)):
        m = m.rstrip(".,")
        if re.fullmatch(r"\d{1,3}(\.\d{3})+", m):
            m = m.replace(".", "")
        out.append(float(m.replace(",", ".")))
    return out


def valores_de(d):
    tipo = d.get("tipo")
    if tipo == "velocimetro":
        return [d["valor"]]
    if tipo == "barras":
        return [x["valor"] for x in d.get("items") or []]
    if tipo == "comparador":
        return [d["a"], d["b"]]
    return []


def problemas(d, escena, guion):
    """Lista de problemas de la infografía de la escena (índice 0). Vacía = se puede usar."""
    tipo = d.get("tipo")
    if tipo not in TIPOS:
        return [f"tipo «{tipo}» desconocido (usa {', '.join(TIPOS)})"]
    try:
        valores = [float(v) for v in valores_de(d)]
        if tipo == "velocimetro" and not 0 < float(d["valor"]) <= float(d["maximo"]):
            return ["el valor debe estar entre 0 y el máximo"]
    except (KeyError, TypeError, ValueError) as e:
        return [f"faltan datos o no son números ({e})"]
    if escena == 0:
        return ["es la escena del gancho"]
    cifras = [c for c in guion.get("cifras") or []
              if int(c.get("escena", 0) or 0) == escena + 1 and c.get("fuente_url")
              and c.get("verificada") is True]
    permitidos = {n for c in cifras for n in _numeros(c.get("frase", ""))}
    sin_fuente = [v for v in valores if not any(abs(v - p) < 1e-9 for p in permitidos)]
    if sin_fuente:
        return [f"valor(es) {sin_fuente} sin cifra verificada con fuente en la escena "
                f"{escena + 1}"]
    return []


def cifra_en_grafico(cifra, infos):
    """True si la cifra (del guion) ya se dibuja en la infografía de su escena."""
    d = infos.get(int(cifra.get("escena", 0) or 0) - 1)
    if not d:
        return False
    valores = [float(v) for v in valores_de(d)]
    return any(abs(n - v) < 1e-9 for n in _numeros(cifra.get("frase", "")) for v in valores)


def escenas_con_infografia(guion, avisar=True):
    """{índice de escena: definición} solo de las infografías válidas."""
    out = {}
    for k, e in enumerate(guion.get("escenas") or []):
        d = e.get("infografia")
        if not d:
            continue
        mal = problemas(d, k, guion)
        if mal:
            if avisar:
                aviso(f"Infografía de la escena {k + 1} descartada ({'; '.join(mal)}): "
                      "se usa la imagen.")
            continue
        out[k] = d
    return out


# --- Render --------------------------------------------------------------------------------

def _fondo_de(salida):
    """Imagen de fondo para info_NN.mp4: img_NN.jpg de la misma carpeta; si no existe
    (la escena con infografía no pide imagen), la de la escena vecina más cercana
    (NN-1, NN+1, NN-2...); si no hay ninguna, None (fondo oscuro liso)."""
    m = re.fullmatch(r"info_(\d+)", salida.stem)
    if not m:
        return None
    n = int(m.group(1))
    for k in [n] + [n + s * d for d in range(1, 30) for s in (-1, 1)]:
        img = salida.parent / f"img_{k:02d}.jpg"
        if k >= 1 and img.exists() and img.stat().st_size > 0:
            return img
    return None


def generar_clip(d, duracion, salida, fondo=None):
    """Crea el .mp4 (sin audio) de la infografía con la duración dada. Devuelve la ruta.
    Fondo: 'fondo' o, si no se da, la imagen de la escena (img_NN.jpg junto al clip),
    desenfocada y oscurecida; si no hay imagen, el fondo oscuro liso de antes."""
    salida = Path(salida)
    esc = _Escena(duracion)
    TIPOS[d["tipo"]](esc, d)
    ass = salida.with_suffix(".ass")
    ass.write_text(esc.ass(), encoding="utf-8")
    fondo = Path(fondo) if fondo else _fondo_de(salida)
    if fondo and fondo.exists():
        entrada = ["-loop", "1", "-framerate", str(FPS), "-t", f"{duracion:.3f}",
                   "-i", str(fondo.resolve())]
        base = (f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,"
                f"crop={W}:{H},gblur=sigma={DESENFOQUE},"
                f"drawbox=x=0:y=0:w=iw:h=ih:color=black@{OSCURECER_FONDO}:t=fill,")
    else:
        entrada = ["-f", "lavfi", "-i", f"color=c={FONDO}:s={W}x{H}:r={FPS}:d={duracion:.3f}"]
        base = ""
    r = subprocess.run(
        ["ffmpeg", "-y", "-v", "error", *entrada,
         "-vf", f"{base}vignette=angle=PI/4,subtitles={ass.name},format=yuv420p",
         "-r", str(FPS), "-t", f"{duracion:.3f}",
         "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-an", salida.name],
        cwd=salida.parent, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0 or not salida.exists():
        raise ErrorProyecto(f"ffmpeg no pudo crear la infografía: {r.stderr[-800:]}")
    return salida


def main():
    if len(sys.argv) < 3 or sys.argv[1] != "demo":
        print(__doc__)
        return 1
    carpeta = Path(sys.argv[2])
    carpeta.mkdir(parents=True, exist_ok=True)
    demos = {
        "demo_velocimetro": {"tipo": "velocimetro", "valor": 503, "maximo": 600, "unidad": "km/h"},
        "demo_barras": {"tipo": "barras", "clave": 1, "items": [
            {"etiqueta": "100 km/h", "valor": 1, "texto": "1x"},
            {"etiqueta": "200 km/h", "valor": 4, "texto": "4x"}]},
        "demo_comparador": {"tipo": "comparador", "a": 26, "b": 30, "unidad": "psi",
                            "etiquetas": ["Baja", "Correcta"]},
    }
    for nombre, d in demos.items():
        print(generar_clip(d, 3.0, carpeta / f"{nombre}.mp4"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
