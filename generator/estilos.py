"""
estilos.py — ÚNICO sitio donde se define el estilo de las ilustraciones.

Para cambiar de estilo basta con poner en el .env:
    ESTILO_IMAGENES=editorial      (por defecto: ilustración editorial, revista de motor)
    ESTILO_IMAGENES=contornos      (ilustración con contornos gruesos, tipo novela gráfica)
    ESTILO_IMAGENES=cartoon        (el estilo antiguo: cartoon plano vectorial)
o un texto propio en inglés (se usa tal cual como estilo).

Cada estilo tiene:
  - prompt:  cómo se dibuja (en inglés, que es lo que mejor entiende FLUX);
  - paletas: una se elige por vídeo (con su semilla) y se repite en TODAS sus
             imágenes, para que el vídeo tenga una paleta coherente;
  - quitar:  palabras de las descripciones de escena que contradicen el estilo
             (p. ej. "cartoon" en un estilo editorial) y se eliminan.

Las reglas de contenido (cero texto en cualquier superficie, sin logos, sin
dorsales ni matrículas legibles, sin caras en los coches, personas solo como
siluetas o de espaldas) y la época de cada escena son COMUNES a todos los
estilos y se añaden siempre.
"""

import re

# Composición vertical: el subtítulo va abajo (tercio inferior) y la cifra
# grande arriba, así que esas zonas deben quedar tranquilas.
COMPOSICION = (
    "vertical 9:16, subject centred, calm empty top and bottom")

# Se añaden SIEMPRE, sea cual sea el estilo.
# - FLUX schnell (fal.ai) NO admite prompt negativo (es un modelo destilado y su API
#   no tiene "negative_prompt"), así que todo va dentro del prompt: primero en
#   positivo (carrocería lisa de un solo color) y después las prohibiciones.
# - El codificador de texto de FLUX schnell suele trabajar con 256 tokens como
#   máximo (unas 190 palabras): lo que pase de ahí se ignora. Por eso el prompt es
#   compacto y las reglas van JUSTO DESPUÉS de la escena y la época, no al final.
SIN_TEXTO = (
    "plain unmarked bodywork in one solid colour; no text, no letters, no signs, no "
    "banners, no billboards, no readable or pseudo-text anywhere, no numbers on cars, "
    "no stickers, no writing on any surface, no logos, no badges, no legible plates, "
    "no watermark")

PERSONAS = ("people only as dark silhouettes or seen from behind, faces never visible; "
            "cars have no faces or eyes")

REGLAS_IMAGEN = f"{SIN_TEXTO}; {PERSONAS}"

# Límite orientativo de palabras del prompt completo (≈ 256 tokens de FLUX schnell)
PALABRAS_MAX_PROMPT = 190

# Elementos de escena que suelen traer letreros o texto: se quitan de las descripciones.
INVITAN_TEXTO = (
    r"\b((with|and|under|beneath|a|an|the|large|big) )*"
    r"((sign|banner|gantry|arch)(ed)? (with|showing) [^,.]*|"
    r"signs?|signposts?|signboards?|banners?|billboards?|posters?|placards?|scoreboards?|"
    r"name ?plates?|lettering|labels?|captions?|headlines?|newspapers?|"
    r"(race |racing |start(ing)? )?numbers?|numbered)\b")

# --- Época: coches y entorno acordes al año del dato -----------------------------

EPOCAS = {
    1880: "1880s-1890s horseless carriages: high thin wooden-spoked wheels, tiller "
          "steering, open bench seats, no windscreen",
    1900: "1900s veteran automobiles: tall upright bodies, wooden-spoked wheels, brass "
          "lamps and radiators, no roof",
    1910: "1910s brass-era cars: tall narrow bodies, wire or wooden-spoked wheels, "
          "acetylene headlamps, open cockpits",
    1920: "1920s vintage open-top racing cars: tall narrow bodies, wire-spoked wheels, "
          "thin tyres, cycle mudguards, upright radiators, drivers in leather helmets "
          "and goggles; no 1950s or 1960s sports cars",
    1930: "1930s cars: long bonnets, flowing separate wings, running boards, wire "
          "wheels, upright chrome grilles",
    1940: "1940s cars: rounded bulbous bodies, integrated wings, split windscreens",
    1950: "1950s cars: rounded streamlined bodies, chrome bumpers, whitewall tyres, "
          "drum headlamps",
    1960: "1960s cars: low sleek curved sports bodies, slim chrome bumpers, small round "
          "headlamps",
    1970: "1970s cars: angular wedge shapes, wide tyres, long-tail racing prototypes "
          "with big rear wings, square headlamps",
    1980: "1980s cars: boxy angular bodies, pop-up or rectangular headlamps, ground-effect "
          "racing prototypes with enclosed wheels",
    1990: "1990s cars: smooth rounded aerodynamic bodies; low closed-cockpit endurance "
          "prototypes with enclosed wheels and carbon-fibre bodywork",
    2000: "2000s cars: sharp aerodynamic bodies, xenon headlamps; open and closed "
          "carbon-fibre endurance prototypes with large rear wings",
    2010: "2010s cars: sculpted modern bodies, LED headlamps; closed-cockpit hybrid "
          "endurance prototypes with shark fins",
    2020: "present-day cars: modern sculpted bodies, slim LED light bars",
}
ANIO = re.compile(r"\b(1[89]\d\d|20\d\d)\b")
DECADA_TEXTO = {"veinte": 1920, "treinta": 1930, "cuarenta": 1940, "cincuenta": 1950,
                "sesenta": 1960, "setenta": 1970, "ochenta": 1980, "noventa": 1990}


def decadas(epoca):
    """'1923' → [1920]; '1923 y 1971' → [1920, 1970]; 'años noventa' → [1990]."""
    t = str(epoca or "").lower()
    if re.search(r"\b(actual|actualidad|hoy|present|modern[oa]?|today)\b", t):
        return [2020]
    salida = [int(a) // 10 * 10 for a in ANIO.findall(t)]
    salida += [d for n, d in DECADA_TEXTO.items() if re.search(rf"\baños {n}\b", t)]
    salida += [1900 + int(n) for n in re.findall(r"\b(?:años|the) '?([2-9]0)s?\b", t)]
    vistas = []
    for d in salida:
        d = min(max(d, 1880), 2020)
        if d not in vistas:
            vistas.append(d)
    return vistas


def epoca_escena(escena):
    """Época de una escena: su campo 'epoca' del guion o, si no lo tiene, los años que
    dice su narración. Una escena sin fecha no recibe época (no se inventa)."""
    propia = str(escena.get("epoca") or "").strip()
    return propia or " ".join(ANIO.findall(escena.get("texto") or ""))


def prompt_epoca(epoca):
    ds = decadas(epoca)
    if not ds:
        return ""
    if len(ds) == 1:
        d = ds[0]
        nombre = "the present day" if d == 2020 else f"the {d}s"
        return f"period {epoca}, everything accurate for {nombre}: {EPOCAS[d]}"
    partes = "; ".join(EPOCAS[d] for d in ds)
    return f"periods {epoca}, each car accurate for its own period: {partes}"

ESTILOS = {
    "editorial": {
        "descripcion": "Ilustración editorial, tipo revista de motor o documental",
        "prompt": (
            "editorial motoring-magazine illustration, cinematic documentary digital "
            "painting, realistic generic cars true to their period, real materials, "
            "detailed background with depth, side light and rim light, reflections, "
            "soft haze, subtle paper grain, sober mature tone, not a photograph"),
        "paletas": [
            "golden-hour sunset palette: warm amber highlights, long shadows, deep teal shade",
            "blue-hour dusk palette: cool steel blues with warm orange street-light accents",
            "rainy night palette: deep navy, wet reflective asphalt, red tail-light glow",
            "muted earth-tone palette: ochre, olive and warm grey, soft backlight",
            "overcast silver-grey palette with a single deep crimson accent, side light",
            "vintage film palette: sepia, cream and faded teal, low warm sun",
        ],
        "quitar": r"\b(cartoon[- ]?style|cartoonish|cartoon|flat[- ]vector|flat|cute|kawaii|"
                  r"chibi|smiling|happy[- ]looking|anthropomorphic|stylized|stylised)\b",
    },
    "contornos": {
        "descripcion": "Ilustración con contornos gruesos, tipo novela gráfica",
        "prompt": (
            "graphic novel illustration with thick confident ink outlines, realistic but "
            "generic car designs, cel shading with two or three tones, detailed "
            "backgrounds with strong perspective, dramatic lighting and cast shadows, "
            "mature tone, crisp, high detail, illustrated artwork, not a photograph"),
        "paletas": [
            "limited palette of black ink, warm cream and burnt orange",
            "limited palette of black ink, slate blue and pale yellow",
            "limited palette of black ink, olive green, sand and brick red",
            "limited palette of black ink, teal and coral",
        ],
        "quitar": r"\b(cute|kawaii|chibi|smiling|happy[- ]looking|anthropomorphic)\b",
    },
    "cartoon": {
        "descripcion": "Cartoon plano vectorial (el estilo anterior, más infantil)",
        "prompt": (
            "flat vector cartoon illustration, clean bold outlines, flat colors, simple "
            "geometric shapes, soft gradient background, crisp, high quality, "
            "professional explainer-video style"),
        "paletas": [
            "harmonious limited palette of navy, coral and cream",
            "harmonious limited palette of teal, mustard and off-white",
            "harmonious limited palette of purple, peach and mint",
        ],
        "quitar": r"\b(smiling|anthropomorphic)\b",
    },
}

ESTILO_POR_DEFECTO = "editorial"


def obtener(nombre):
    """Devuelve el estilo (dict). Si 'nombre' no es uno de ESTILOS, es un texto propio."""
    clave = (nombre or "").strip().lower()
    if not clave:
        clave = ESTILO_POR_DEFECTO
    if clave in ESTILOS:
        return dict(ESTILOS[clave], nombre=clave)
    return {"nombre": "propio", "descripcion": "Estilo propio (ESTILO_IMAGENES)",
            "prompt": nombre.strip(), "paletas": [], "quitar": r"(?!x)x"}


def paleta(estilo, semilla):
    """Una paleta por vídeo: la misma para todas sus imágenes."""
    if not estilo["paletas"]:
        return ""
    return estilo["paletas"][int(semilla or 0) % len(estilo["paletas"])]


def limpiar_descripcion(texto, estilo):
    """Quita de la descripción de una escena lo que contradice el estilo o las reglas."""
    t = re.sub(r"^\s*(vertical\s+)?([\w-]+\s+)?illustration\s*:\s*", "", texto or "",
               flags=re.I)
    t = re.sub(estilo["quitar"], "", t, flags=re.I)
    t = re.sub(INVITAN_TEXTO, "", t, flags=re.I)
    # Personas: nunca de frente
    t = re.sub(r"\b(cheering|smiling|happy|friendly|waving) (figures?|people|crowd|men|man|"
               r"woman|women|mechanics?|drivers?)\b", r"\2 seen from behind", t, flags=re.I)
    t = re.sub(r"\bcharacters?\b", "figure", t, flags=re.I)
    t = re.sub(r"\bwith (a |an )?(smiling |happy |friendly )?(face|eyes)\b", "", t, flags=re.I)
    # Restos de reglas que ya añadimos nosotros ("No text, no logos.")
    t = re.sub(r"\b(no|without) (readable )?(text|logos?|letters|people'?s? faces|"
               r"license plates?)(, | and | or )?", "", t, flags=re.I)
    t = re.sub(r"\s+([,.])", r"\1", t)
    t = re.sub(r"([,.])(\s*[,.])+", r"\1", t)
    t = re.sub(r"\s{2,}", " ", t).strip(" ,.:")
    return t


def prompt_imagen(descripcion, estilo, semilla, epoca=""):
    pal = paleta(estilo, semilla)
    # Orden: lo importante primero (FLUX schnell ignora lo que pase de ~256 tokens)
    partes = [f"Scene: {limpiar_descripcion(descripcion, estilo)}"]
    if prompt_epoca(epoca):
        partes.append(prompt_epoca(epoca))
    partes += [REGLAS_IMAGEN, estilo["prompt"]]
    if pal:
        partes.append(f"palette: {pal}")
    partes.append(COMPOSICION)
    return ". ".join(partes) + "."
