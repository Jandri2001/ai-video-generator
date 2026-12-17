"""
portada.py — Portada del Reel (portada.jpg, 1080x1920) con el gancho en grande.

  - Fondo: la imagen de la primera escena (trabajo/img_01.jpg; si se cambió por una
    foto real, es esa), algo oscurecida para dar contraste.
  - Texto: "portada_texto" del guion.json si existe; si no, el gancho (escenas[0].texto) en mayúsculas con el MISMO estilo que el
    gancho del vídeo (misma fuente, contorno y sombra negros, amarillo #FFD700),
    dibujado con ffmpeg + libass, igual que los subtítulos. La palabra clave o la
    cifra va en amarillo (máx. 3 palabras;
    nunca «¿Sabías que» ni artículos).
  - Zona segura: la cuadrícula del perfil recorta a 3:4 (centro 1080x1440) o a 4:5,
    así que el texto va centrado entre y=300 e y=1620, con 80 px de margen lateral.
  - Máximo 5 líneas: si el gancho es largo, la letra se hace más pequeña.
  - Coste 0,00 €: solo ffmpeg, sin modelos ni imágenes nuevas.

Uso suelto (para vídeos ya montados, SIN re-montarlos):
    python portada.py "salida\\<carpeta>" ["salida\\<otra carpeta>" ...]
"""

import json
import subprocess
import sys
from pathlib import Path

import config
from utils import ErrorProyecto, info, ok, aviso, normalizar
from montaje import AMARILLO_ASS, _esc

ANCHO, ALTO = 1080, 1920
ZONA_ARRIBA, ZONA_ABAJO = 300, 1620     # zona segura vertical (recortes 3:4 y 4:5)
MARGEN = 80                             # margen lateral mínimo
MAX_LINEAS = 5
TAM_MAX = 140                           # tope: tamaños parecidos entre portadas
OSCURECER = 0.35                        # opacidad del velo negro sobre el fondo
# En libass el «tamaño» es el alto de línea (≈1,42 veces el cuerpo de la letra), así que
# una mayúscula de Arial Black mide de media ≈0,50 del tamaño; 0,56 deja margen para
# letras anchas (M, W) y el contorno. Medido sobre las portadas reales.
ANCHO_LETRA = 0.56
ALTO_LINEA = 1.05                       # alto de línea / tamaño
BLANCO_ASS = "&H00FFFFFF&"

NUMEROS = {"uno", "una", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve",
           "diez", "cien", "mil", "doble", "triple", "mitad", "millon", "millones"}
UNIDADES = {"kmh", "km", "kw", "cv", "mph", "kg", "toneladas", "metros", "m", "segundos",
            "s", "psi", "millones", "caballos", "anos", "veces", "litros", "grados"}


def _limpia(palabra):
    return normalizar(palabra.strip("¿?¡!.,;:«»\"'()"))


# Palabras que nunca van en amarillo (artículos, preposiciones, pronombres, relleno)
VACIAS = {"el", "la", "los", "las", "un", "una", "unos", "unas", "lo", "al", "del", "de", "a",
          "en", "con", "por", "para", "sin", "sobre", "entre", "hasta", "desde", "hacia", "y",
          "o", "u", "e", "ni", "que", "se", "su", "sus", "mi", "tu", "le", "les", "me", "te",
          "es", "son", "era", "fue", "ha", "han", "hay", "muy", "mas", "menos", "ya", "no",
          "si", "como", "cuando", "donde", "quien", "alguien", "algo", "esto", "eso", "este",
          "esta", "ese", "esa", "sabias", "dice", "llego", "acaba", "tenia", "tiene", "cada"}
# Verbos y sustantivos «fuertes» que valen como palabra clave aunque no estén en el título
FUERTES = ("mat", "muri", "muert", "prohib", "explot", "record", "ley", "multa", "mito",
           "ilegal", "accident", "peligr")
MAX_CLAVE = 2


def _raiz(x):
    return x[:5] if len(x) > 5 else x


def palabras_resaltadas(gancho, cifras=(), titulo=""):
    """Índices de las palabras que van en amarillo. Prioridad: cifra con su unidad >
    palabra clave del tema (siglas, verbo o sustantivo fuerte, palabras del título) > nada.
    Nunca «¿Sabías que» ni artículos o preposiciones; como mucho 3 palabras."""
    w = gancho.split()
    n = [_limpia(x) for x in w]
    marcadas = set()
    # 1) Cifras del guion que caen en la escena 1, y cualquier palabra con dígitos
    for c in cifras or []:
        if int(c.get("escena", 0) or 0) != 1:
            continue
        objetivo = [_limpia(x) for x in str(c.get("frase", "")).split() if _limpia(x)]
        for i in range(len(n) - len(objetivo) + 1):
            if objetivo and n[i:i + len(objetivo)] == objetivo:
                marcadas |= set(range(i, i + len(objetivo)))
    for i, x in enumerate(w):
        if any(ch.isdigit() for ch in x):
            marcadas.add(i)
            if i + 1 < len(n) and n[i + 1] in UNIDADES:
                marcadas.add(i + 1)
    # 2) Números escritos con letras («cuatro veces», «el doble»)
    if not marcadas:
        for i, x in enumerate(n):
            if x in NUMEROS and x not in VACIAS:
                marcadas.add(i)
                if i + 1 < len(n) and n[i + 1] in UNIDADES:
                    marcadas.add(i + 1)
    if marcadas:
        return set(sorted(marcadas)[:3])
    # 3) Palabra clave: siglas > verbo/sustantivo fuerte > palabras del título
    raices_titulo = {_raiz(t) for t in (_limpia(x) for x in str(titulo).split())
                     if t and t not in VACIAS and len(t) >= 4}
    candidatas = []
    for i, x in enumerate(w):
        if n[i] in VACIAS or len(n[i]) < 3:
            continue
        s = x.strip("¿?¡!.,;:«»\"'()")
        if len(s) >= 2 and s.isalpha() and s.isupper():
            candidatas.append((0, i))
        elif n[i].startswith(FUERTES):
            candidatas.append((1, i))
        elif _raiz(n[i]) in raices_titulo:
            candidatas.append((2, -len(n[i]), i))
    elegidas = [c[-1] for c in sorted(candidatas)[:MAX_CLAVE]]
    return set(elegidas)


def _bloques(palabras):
    """Agrupa una cifra con su unidad («500 KM/H») para que no se separen de línea."""
    bloques, k = [], 0
    while k < len(palabras):
        b = [(k, palabras[k])]
        if (any(ch.isdigit() for ch in palabras[k]) and k + 1 < len(palabras)
                and _limpia(palabras[k + 1]) in UNIDADES):
            b.append((k + 1, palabras[k + 1]))
            k += 1
        bloques.append(b)
        k += 1
    return bloques


def _lineas(palabras, max_letras, por_frases):
    """Reparte en líneas de hasta max_letras; con por_frases, cada frase empieza línea."""
    lineas, actual = [], []
    for b in _bloques(palabras):
        largo = (sum(len(x) for _, x in actual) + len(actual)
                 + sum(len(x) for _, x in b) + len(b) - 1)
        if actual and largo > max_letras:
            lineas.append(actual)
            actual = []
        actual.extend(b)
        if por_frases and b[-1][1].endswith(("?", ".", "!")):
            lineas.append(actual)
            actual = []
    if actual:
        lineas.append(actual)
    return lineas


def maquetar(gancho):
    """Devuelve (lineas [[(índice, palabra)]], tamaño de letra) dentro de la zona segura."""
    palabras = _esc(gancho.upper()).split()
    mejor = None
    for max_letras, por_frases in [(m, f) for f in (True, False) for m in range(12, 40)]:
        lineas = _lineas(palabras, max_letras, por_frases)
        if len(lineas) > MAX_LINEAS:
            continue
        if mejor and not por_frases and mejor[2]:
            break                       # si ya cabe separando frases, se prefiere así
        largo = max(sum(len(x) for _, x in l) + len(l) - 1 for l in lineas)
        por_ancho = (ANCHO - 2 * MARGEN) / (ANCHO_LETRA * largo * 1.08)  # 1.08: contorno
        por_alto = (ZONA_ABAJO - ZONA_ARRIBA) / (ALTO_LINEA * len(lineas))
        tam = int(min(TAM_MAX, por_ancho, por_alto))
        # Penaliza líneas «huérfanas» (una sola palabra corta, como «LOS» o «LEY»)
        huerfana = any(len(l) == 1 and len(l[0][1].strip("¿?¡!.,")) <= 4 for l in lineas)
        nota = tam * (0.8 if huerfana else 1.0)
        if not mejor or (nota > mejor[3] and por_frases == mejor[2]):
            mejor = (lineas, tam, por_frases, nota)
    if not mejor:
        raise ErrorProyecto("El gancho es demasiado largo para la portada.")
    return mejor[0], mejor[1]


def crear_ass(gancho, cifras, ruta, titulo=""):
    lineas, tam = maquetar(gancho)
    amarillas = palabras_resaltadas(gancho, cifras, titulo)
    bord, shad = max(4, round(tam * 0.085)), max(2, round(tam * 0.045))
    texto = "\\N".join(
        " ".join(f"{{\\c{AMARILLO_ASS}}}{p}{{\\c{BLANCO_ASS}}}" if k in amarillas else p
                 for k, p in linea) for linea in lineas)
    f = config.FUENTE_SUBTITULOS
    contenido = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {ANCHO}", f"PlayResY: {ALTO}",
        "WrapStyle: 2", "ScaledBorderAndShadow: yes", "", "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
        "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
        "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Portada,{f},{tam},&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,-1,0,0,0,"
        f"100,100,1,0,1,{bord},{shad},5,{MARGEN},{MARGEN},0,1",
        "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        f"Dialogue: 0,0:00:00.00,0:00:05.00,Portada,,0,0,0,,"
        f"{{\\an5\\pos({ANCHO // 2},{(ZONA_ARRIBA + ZONA_ABAJO) // 2})}}{texto}",
    ]
    ruta.write_text("\n".join(contenido) + "\n", encoding="utf-8")
    return len(lineas), tam, amarillas


def generar_portada(g, carpeta):
    """Crea <carpeta>/portada.jpg. Devuelve la ruta. Lanza ErrorProyecto si falla."""
    carpeta = Path(carpeta)
    trabajo = carpeta / "trabajo"
    fondo = trabajo / "img_01.jpg"
    # Texto propio de la portada (opcional); si no hay, el gancho de la voz
    gancho = (str(g.get("portada_texto") or "").strip()
              or ((g.get("escenas") or [{}])[0].get("texto") or "").strip())
    if not gancho:
        raise ErrorProyecto("El guion no tiene gancho (escena 1).")
    if not fondo.exists():
        raise ErrorProyecto(f"No existe la imagen de la primera escena: {fondo}")
    n, tam, _ = crear_ass(gancho, g.get("cifras"), trabajo / "portada.ass",
                          g.get("titulo", ""))
    salida = (carpeta / "portada.jpg").resolve()
    filtro = (f"scale={ANCHO}:{ALTO}:force_original_aspect_ratio=increase:flags=lanczos,"
              f"crop={ANCHO}:{ALTO},"
              f"drawbox=x=0:y=0:w=iw:h=ih:color=black@{OSCURECER}:t=fill,"
              "subtitles=portada.ass,format=yuvj420p")
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", "img_01.jpg", "-vf", filtro,
                        "-frames:v", "1", "-q:v", "2", str(salida)],
                       cwd=trabajo, capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    if r.returncode != 0 or not salida.exists():
        raise ErrorProyecto(f"ffmpeg no pudo crear la portada: {r.stderr[-500:]}")
    info(f"Portada: {n} línea(s), letra {tam} px -> {salida}")
    return salida


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    fallos = 0
    for ruta in sys.argv[1:]:
        carpeta = Path(ruta).expanduser().resolve()
        try:
            g = json.loads((carpeta / "trabajo" / "guion.json").read_text(encoding="utf-8"))
            ok(f"{carpeta.name}: {generar_portada(g, carpeta).name}")
        except (OSError, ValueError, ErrorProyecto) as e:
            aviso(f"{carpeta.name}: no se pudo crear la portada ({e})")
            fallos += 1
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
