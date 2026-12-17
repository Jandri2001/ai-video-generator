"""
guion.py — Guion y propuestas de temas con Claude + búsqueda web.

- proponer(n): n curiosidades distintas con gancho y fuente verificable
  (modo "sorpréndeme" con n=5, modo "ideas" con n=20).
- generar_guion(tema): guion por escenas con gancho, cifras y fuentes.

Comprobación automática: cada fuente citada tiene que ser una URL que Claude
haya consultado DE VERDAD en la búsqueda web de esta llamada. Si no lo es, el
dato se marca como NO VERIFICADO para que lo veas antes de confirmar.
"""

import json
import math
import random
import re

import config
from utils import (ErrorProyecto, info, ok, aviso, error, contar_palabras, normalizar, ROJO,
                   NEGRITA, RESET, fmt_eur)

# Estimaciones de tokens por llamada (para calcular el coste ANTES de gastar)
TOKENS_ENTRADA_POR_BUSQUEDA = 6000
TOKENS_ENTRADA_BASE = 4000
TOKENS_SALIDA_GUION = 6000
TOKENS_SALIDA_IDEAS = 9000

REGLAS_COMUNES = """\
Eres guionista y documentalista de un canal de curiosidades del mundo del motor
en español de España (vídeos verticales de 40 a 60 segundos).

TEMAS: cualquier marca, modelo o época; historia; mecánica; física; seguridad;
récords; carreras; mitos; hábitos y trucos al volante. Variedad: no te centres
en una sola marca o modelo.

RIGOR (lo más importante):
- Usa la búsqueda web y quédate SOLO con datos confirmados por fuentes fiables:
  fabricantes, organismos oficiales (DGT, NHTSA, Euro NCAP, FIA...), Guinness,
  enciclopedias, museos, casas de subastas, prensa del motor reconocida.
- Desconfía de datos virales, foros y webs de "curiosidades". Si un dato no se
  puede verificar o las fuentes se contradicen, DESCÁRTALO y elige otro.
- Nunca inventes cifras, fechas ni historias. Si hablas de un mito, preséntalo
  como mito y explica lo que dicen las fuentes.
- Cada fuente_url tiene que ser una página que hayas consultado en la búsqueda.

ORIGINALIDAD: escribe con tus propias palabras. Nunca copies textos, guiones ni
ideas concretas de otras cuentas de redes sociales.
"""

SISTEMA_GUION = REGLAS_COMUNES + """
FORMATO DEL GUION:
- 9 a 11 escenas. Cada escena dura 4-6 segundos: entre 10 y 16 palabras
  (NUNCA más de 16; cuéntalas). El gancho y el cierre son más cortos (ver abajo).
- Total de la narración: entre 120 y 125 palabras (máximo absoluto 135; cuéntalas).
  La voz es pausada: con más palabras el vídeo pasaría de 60 segundos. Prefiere
  palabras cortas y sencillas.
- Escena 1 = GANCHO. Es lo más importante: si no engancha en 3-4 segundos, la gente
  se va. Reglas:
  * MÁXIMO 9 palabras (ideal 7-8; cuéntalas). Se tiene que poder decir en 4
    segundos o menos.
  * Debe llevar una afirmación sorprendente, un dato concreto (una cifra o un
    récord) o una pregunta directa, y entenderse sin ningún contexto previo.
  * NO empieces por "¿Sabías que...?". Varía el tipo de gancho entre vídeos:
      - afirmación: "Un coche de serie ya supera los 500 km/h."
      - pregunta corta + respuesta: "¿Calentar el motor parado? La DGT dice que no."
      - paradoja o cifra: "Doblas la velocidad: el aire frena cuatro veces más."
    Son ejemplos de estructura: no los copies.
  * Solo puede afirmar o prometer lo que el resto del guion demuestra con sus
    fuentes. Nada de exageraciones que el vídeo no cumpla. Si lleva una cifra, va
    también en "cifras" con su fuente, como cualquier otra.
- TÍTULO ("titulo", que es también el primer renglón del pie de la publicación):
  solo puede afirmar lo que dice LITERALMENTE alguna de las fuentes citadas. No
  inventes relaciones causales ("debe su nombre a", "gracias a", "por culpa de",
  "es el motivo de") salvo que una fuente lo diga explícitamente. Si dudas, usa
  una formulación neutra con el hecho y la cifra (p. ej. "El Gran Premio de 1906
  pagaba 45.000 francos al ganador", no "El Gran Premio debe su nombre a un premio
  de 45.000 francos"). El título nunca puede ser más fuerte que las fuentes.
- Última escena = CIERRE corto (máx. 10 palabras) invitando a seguir la cuenta
  para más curiosidades del motor.
- Tono cercano y con ritmo, frases cortas, fácil de leer en voz alta.
- Las cifras clave se escriben con dígitos en la narración (p. ej. "57 toneladas",
  "250 km/h", "1886") y cada una va en la lista "cifras" con su fuente.
- Para cada escena escribe "imagen": una descripción EN INGLÉS de lo que se ve en
  la ilustración (el estilo lo pone el programa: NO lo describas). Indica el
  sujeto, el lugar, la época, el ángulo de cámara y la luz (p. ej. "low side
  angle", "at sunset", "backlit", "wet reflections"). Los coches, de diseño
  realista pero genérico (tipo, época, color), SIN nombres de marcas, sin
  logotipos ni emblemas, sin matrículas legibles. Nada de caras, ojos ni
  expresiones en coches u objetos. Personas solo como siluetas o de espaldas,
  nunca con la cara visible. Máximo 35 palabras por descripción.
- CERO TEXTO EN LAS IMÁGENES: no pidas nada que suela llevar letras. Prohibido:
  carteles, letreros, pancartas, vallas publicitarias, pórticos o arcos con
  rótulo, marcadores, mapas con nombres, gráficos con etiquetas, periódicos,
  dorsales o números en los coches, decoraciones con rótulos. Para contar
  distancias o tiempos usa recursos visuales sin letras (una carretera que se
  pierde en el horizonte, la luz que cambia, un reloj de agujas sin números).
  Los coches, de un solo color liso y sin marcas.
- ÉPOCA COHERENTE: cada escena lleva "epoca": el año o la década que se VE en la
  imagen ("1923", "década de 1990", "1923 y 1971" si compara dos épocas, o
  "actual"). Si la escena no habla de una fecha pero el vídeo trata de una época
  (p. ej. toda la historia ocurre en 1923), pon esa época. Déjalo vacío solo si
  la imagen es atemporal. La descripción de la imagen debe describir coches de
  ESA época (p. ej. para 1923: "1920s vintage open-top racing cars with
  wire-spoked wheels"), nunca deportivos de otras décadas.

RESPONDE al final SOLO con un bloque ```json con este formato:
{
  "titulo": "título corto y atractivo para la publicación (máx. 70 caracteres; solo lo que dicen las fuentes, ver TÍTULO)",
  "escenas": [{"texto": "narración en español", "epoca": "1923",
               "imagen": "illustration description in English"}],
  "cifras": [{
    "escena": 1,                       // número de escena (empieza en 1)
    "frase": "57 toneladas",          // texto EXACTO tal como aparece en la narración
    "texto_pantalla": "57 TONELADAS",  // lo que se verá en grande (máx. 16 caracteres)
    "dato": "qué significa la cifra",
    "periodo": "año o periodo de los datos (p. ej. 2014-2016); vacío si no es una estadística",
    "fuente_nombre": "nombre de la fuente (con el año de publicación si lo tiene)",
    "fuente_url": "https://..."
  }],
  "fuentes": [{"nombre": "...", "url": "https://...", "respalda": "qué datos respalda"}],
  "afirmaciones": [{                   // ver AFIRMACIONES CON FECHA
    "escena": 10,
    "texto": "frase del guion con la afirmación",
    "tipo": "norma | record | regla | ley | obligacion | limite",
    "anio": "1923",                      // año o década que afirma la narración
    "fuente_url": "https://...",
    "cita": "frase LITERAL de la fuente que lo respalda para ese año"
  }],
  "hashtags": ["#..."],               // 2 o 3 hashtags ESPECÍFICOS del tema (ver abajo)
  "advertencias": ["..."]             // lo que pueda inducir a error al espectador
}

AFIRMACIONES CON FECHA: cada vez que la narración diga que algo era norma, regla,
ley, obligación, límite o récord en un año o década concretos, añádelo a
"afirmaciones" con la cita literal de una fuente consultada que lo diga PARA ESE
AÑO. Si la fuente no lo respalda para ese año, no lo afirmes: reescribe la frase
o busca otra fuente.

DATOS CON FECHA: si una cifra es una estadística (porcentajes, cifras anuales,
accidentes, ventas, récords que pueden haberse batido...), indica en "periodo" de
qué año son los datos. Si tienen más de 5 años, dilo también en la narración
(p. ej. "entre 2014 y 2016") o busca un dato más reciente. Indica el país si
solo vale para uno (p. ej. "en Estados Unidos").

HASHTAGS: en español, sin tildes, en minúsculas, relacionados SOLO con el
contenido real del vídeo. Nada de hashtags de moda ajenos al vídeo (#fyp, #viral,
#parati...) ni de marcas que no salgan en el vídeo. Los generales (#coches,
#curiosidades, #motor) los añade el programa: tú da solo los específicos.

ADVERTENCIAS: revisa tu propio guion y anota en "advertencias" cualquier cosa
que pueda inducir a error: datos antiguos, datos de un solo país, cifras
discutidas o con fuentes que no coinciden, simplificaciones, récords que
dependen de la categoría... Si no hay nada, deja la lista vacía.
"""

SISTEMA_IDEAS = REGLAS_COMUNES + """
TAREA: propón curiosidades DISTINTAS entre sí (mezcla historia, mecánica, física,
seguridad, récords, carreras, mitos y hábitos al volante; marcas y épocas variadas).
Cada una con un gancho DIRECTO y una fuente verificable.

Cada idea tiene un DATO PRINCIPAL concreto (una cifra, fecha o hecho) confirmado
en una fuente fiable que hayas consultado. Si no encuentras una fuente fiable
para el dato, descarta la idea y busca otra. Si el dato es una estadística,
indica de qué año es.

GANCHO de cada idea: MÁXIMO 9 palabras (cuéntalas), se entiende sin contexto y
NUNCA empieza por "¿Sabías que". Varía el tipo entre las ideas (que no empiecen
todas igual):
  - afirmación sorprendente: "Un coche de serie ya supera los 500 km/h."
  - pregunta corta con dato: "¿Calentar el motor parado? La DGT dice que no."
  - paradoja o cifra: "Doblas la velocidad: el aire frena cuatro veces más."
Son ejemplos de estructura: no los copies.

RESPONDE al final SOLO con un bloque ```json con este formato:
{"ideas": [{
  "titulo": "título corto",
  "categoria": "historia | mecanica | fisica | seguridad | records | carreras | mitos | trucos",
  "gancho": "gancho directo (máx. 9 palabras)",
  "resumen": "el dato principal en 1-2 frases (con su año si es una estadística)",
  "fuente_nombre": "...",
  "fuente_url": "https://..."
}]}
"""

# Solo se añade al sistema con --corto (config.FORMATO_CORTO). Sustituye a las reglas de
# longitud del formato normal; el resto (rigor, fuentes, gancho, imágenes) no cambia.
SISTEMA_CORTO = """
FORMATO CORTO (experimento: vídeo de 30-35 segundos). Estas reglas SUSTITUYEN a las
de longitud de "FORMATO DEL GUION" (número de escenas y palabras); todo lo demás
sigue igual (rigor, fuentes con enlace, gancho, imágenes, cifras, afirmaciones):
- 4 o 5 escenas en total: gancho + 2 o 3 escenas de desarrollo + cierre.
- Total de la narración: entre 75 y 85 palabras (máximo absoluto 90; cuéntalas).
- Gancho: igual que siempre, MÁXIMO 9 palabras y sin "¿Sabías que".
- Escenas de desarrollo: entre 15 y 25 palabras cada una (NUNCA más de 25).
- Solo 1 o 2 datos clave, bien contados. Nada de relleno, contexto accesorio ni
  repeticiones: cada frase tiene que aportar algo.
- Cierre: máximo 7 palabras, invitando a seguir la cuenta.
- Título: la misma regla TÍTULO de siempre (solo lo que dice literalmente una
  fuente citada; nada de "debe su nombre a", "gracias a", "por culpa de" o "es el
  motivo" si ninguna fuente lo dice).
"""

GANCHO_MAX_PALABRAS = 9
GANCHO_MAX_SEGUNDOS = 4.0
TIPOS_GANCHO = ("afirmación sorprendente", "pregunta corta + respuesta", "paradoja o cifra")
TOKENS_SALIDA_GANCHO = 1500

SISTEMA_GANCHO = """\
Eres editor de un canal de curiosidades del motor en español de España. Te paso un
guion YA VERIFICADO con sus cifras y fuentes. Reescribe SOLO el gancho (la escena 1):
- MÁXIMO 9 palabras (ideal 7-8; cuéntalas), para decirlo en 4 segundos o menos.
- Afirmación sorprendente, dato concreto (cifra o récord) o pregunta directa, que se
  entienda sin contexto. No empieces por "¿Sabías que...?".
- Usa SOLO datos que ya están en el guion y en sus fuentes: no añadas cifras, fechas
  ni hechos nuevos, y no prometas nada que el resto del guion no demuestre.
- No cambies nada más del guion.
RESPONDE SOLO con un bloque ```json: {"gancho": "..."}
"""

# Fuentes poco fiables para respaldar un dato (redes, foros, blogs genéricos)
DOMINIOS_DUDOSOS = ("reddit.com", "quora.com", "pinterest.", "tiktok.com", "instagram.com",
                    "facebook.com", "youtube.com", "youtu.be", "twitter.com", "//x.com",
                    "forocoches", "blogspot.", "wordpress.com", "medium.com", "fandom.com")


# --- Coste -------------------------------------------------------------------------

# Solo se añade al sistema si config.INFOGRAFIAS_AUTO (se quita con --sin-infografias)
SISTEMA_INFOGRAFIA = """
INFOGRAFÍAS (opcional): en 1 o 2 escenas COMO MUCHO, y NUNCA en la escena 1 (el
gancho), si la escena dice una cifra que se entiende mejor con un gráfico animado,
añade a ESA escena un campo "infografia":
  - velocímetro (solo velocidades):
    "infografia": {"tipo": "velocimetro", "valor": 503, "unidad": "km/h",
                   "frase": "503 km/h"}
  - barras (2 o 3 cantidades comparables de la MISMA escena y la misma unidad):
    "infografia": {"tipo": "barras", "items": [
        {"etiqueta": "Recta", "valor": 7, "frase": "7 km"},
        {"etiqueta": "Tramo cerrado", "valor": 10, "frase": "10 km"}]}
  Reglas: cada valor es una cifra que YA está en "cifras" para esa misma escena, con
  su fuente ("frase" idéntica a la de "cifras"). No pongas "maximo" (lo calcula el
  programa). Etiquetas cortas (máx. 16 caracteres) y sin números. No uses otros
  tipos. Si ninguna cifra encaja, no pongas ninguna infografía.
"""
INFOGRAFIA_TIPOS_AUTO = ("velocimetro", "barras")

# Solo se añade al sistema con --fotos (config.FOTOS_REALES)
SISTEMA_FOTOS = """
FOTOS REALES (opcional): en 2 o 3 escenas COMO MUCHO, y NUNCA en la escena 1 (el
gancho), si la escena habla de algo que tiene una foto real documentable en
Wikimedia Commons (un objeto concreto, un coche histórico, un lugar, un documento),
añade a ESA escena un campo "foto_busqueda": de 2 a 6 palabras EN INGLÉS para
buscar el archivo en Commons (p. ej. "Ford Model T 1915", "Circuit de la Sarthe
Mulsanne", "Volvo PV544 seat belt").
  Reglas: NUNCA fotos de personas identificables (pilotos, inventores, ingenieros,
  público...): ni retratos ni escenas con gente reconocible; busca el objeto, el
  coche o el lugar. No en escenas con infografía ni en escenas abstractas (física,
  mitos, consejos). Mantén SIEMPRE "imagen": si no aparece una foto válida, se usa
  la ilustración. Si ninguna escena encaja, no pongas ninguna.
"""
# Palabras de una búsqueda que apuntan a personas: esa búsqueda se descarta
PALABRAS_PERSONA = {"portrait", "retrato", "person", "persona", "people", "gente", "man",
                    "men", "woman", "women", "driver", "drivers", "pilot", "piloto",
                    "face", "faces", "crowd", "inventor", "engineer", "founder", "family",
                    "child", "children", "boy", "girl", "selfie", "mechanic", "spectators"}


def motivo_foto_no_valida(escenas, k):
    """None si la escena k puede llevar foto real; si no, el motivo (texto corto)."""
    e = escenas[k]
    busqueda = " ".join(str(e.get("foto_busqueda") or "").split())
    if k == 0:
        return "es el gancho"
    if e.get("infografia"):
        return "la escena lleva infografía"
    if not busqueda:
        return "búsqueda vacía"
    if len(busqueda.split()) > 8 or len(busqueda) > 80:
        return "búsqueda demasiado larga"
    if set(re.findall(r"[a-záéíóúñü]+", busqueda.lower())) & PALABRAS_PERSONA:
        return "parece buscar personas"
    return None


def revisar_fotos(g):
    """Valida (en código) las búsquedas de fotos que propone la IA; las que no pasan se
    quitan y la escena va con su ilustración. Devuelve los avisos."""
    escenas = g.get("escenas") or []
    con = [k for k, e in enumerate(escenas) if "foto_busqueda" in e]
    if not con:
        return []
    if not config.FOTOS_REALES:
        for k in con:
            escenas[k].pop("foto_busqueda")
        return ["Fotos reales desactivadas (sin --fotos): se quitan las búsquedas de las "
                "escenas " + ", ".join(str(k + 1) for k in con) + "."]
    avisos, aceptadas = [], 0
    for k in con:
        motivo = motivo_foto_no_valida(escenas, k)
        if not motivo and aceptadas >= config.FOTOS_MAX:
            motivo = f"ya hay {config.FOTOS_MAX} en este vídeo"
        if motivo:
            escenas[k].pop("foto_busqueda")
            avisos.append(f"Foto real de la escena {k + 1} descartada ({motivo}): la escena "
                          "va con su ilustración.")
        else:
            escenas[k]["foto_busqueda"] = " ".join(str(escenas[k]["foto_busqueda"]).split())
            aceptadas += 1
    return avisos
VELOCIDADES = ("kmh", "mph")          # unidades normalizadas que admite el velocímetro


def escala_velocimetro(valor):
    """Fondo de escala del velocímetro: el valor redondeado hacia arriba a 100, 200, 300..."""
    return max(100, int(math.ceil(float(valor) / 100.0 - 1e-9)) * 100)


def _cifra_con_valor(cifras, valor, frase=""):
    """Cifra (verificada y con fuente) cuyo número coincide con 'valor'; si hay varias,
    la de la misma frase."""
    import infografias
    cand = [c for c in cifras
            if any(abs(n - valor) < 1e-9 for n in infografias._numeros(c.get("frase", "")))]
    misma = [c for c in cand if normalizar(str(c.get("frase", ""))) == normalizar(str(frase))]
    return (misma or cand or [None])[0]


def _limpiar_infografia(g, k, d):
    """Devuelve (infografía limpia, None) o (None, motivo). Todo lo decide el código:
    los valores salen de las cifras verificadas de la escena, el máximo y los textos
    de las barras los pone el programa."""
    import infografias
    if not isinstance(d, dict):
        return None, "formato no válido"
    if k == 0:
        return None, "es la escena del gancho"
    tipo = d.get("tipo")
    if tipo not in INFOGRAFIA_TIPOS_AUTO:
        return None, f"tipo «{tipo}» no permitido (solo {', '.join(INFOGRAFIA_TIPOS_AUTO)})"
    cifras = [c for c in g.get("cifras") or []
              if int(c.get("escena", 0) or 0) == k + 1 and c.get("fuente_url")
              and c.get("verificada") is True]
    try:
        if tipo == "velocimetro":
            valor = float(d["valor"])
            c = _cifra_con_valor(cifras, valor, d.get("frase", ""))
            if not c:
                return None, (f"el valor {d['valor']} no coincide con ninguna cifra verificada "
                              f"con fuente de la escena {k + 1}")
            unidad = str(d.get("unidad") or "").strip()
            if normalizar(unidad) not in VELOCIDADES:
                return None, f"el velocímetro es solo para velocidades (unidad «{unidad}»)"
            if normalizar(unidad) not in normalizar(str(c.get("frase", ""))):
                return None, f"la unidad «{unidad}» no es la de la cifra «{c.get('frase')}»"
            limpia = {"tipo": tipo, "valor": d["valor"], "maximo": escala_velocimetro(valor),
                      "unidad": unidad, "frase": c.get("frase")}
        else:
            items = list(d.get("items") or [])
            if not 2 <= len(items) <= 3:
                return None, "las barras necesitan 2 o 3 valores"
            limpios = []
            for it in items:
                valor = float(it["valor"])
                c = _cifra_con_valor(cifras, valor, it.get("frase", ""))
                if not c:
                    return None, (f"el valor {it['valor']} no coincide con ninguna cifra "
                                  f"verificada con fuente de la escena {k + 1}")
                etiqueta = str(it.get("etiqueta") or "").strip()
                if not etiqueta or any(ch.isdigit() for ch in etiqueta) or len(etiqueta) > 20:
                    return None, f"etiqueta «{etiqueta}» vacía, larga o con números"
                # El texto que se ve es la frase de la cifra, tal cual (con su fuente)
                limpios.append({"etiqueta": etiqueta, "valor": it["valor"],
                                "texto": c.get("frase"), "frase": c.get("frase")})
            limpia = {"tipo": tipo, "items": limpios, "clave": 0}
    except (KeyError, TypeError, ValueError) as e:
        return None, f"faltan datos o no son números ({e})"
    mal = infografias.problemas(limpia, k, g)       # la misma comprobación que el montaje
    if mal:
        return None, "; ".join(mal)
    return limpia, None


def revisar_infografias(g):
    """Valida (en código) las infografías que propone la IA. Las que no pasan se quitan:
    la escena sigue con su imagen, sin reintento ni coste. Devuelve los avisos."""
    escenas = g.get("escenas") or []
    con = [k for k, e in enumerate(escenas) if "infografia" in e]
    if not con:
        return []
    if not config.INFOGRAFIAS_AUTO:
        for k in con:
            escenas[k].pop("infografia")
        return ["Infografías desactivadas (--sin-infografias): se quitan las de las escenas "
                + ", ".join(str(k + 1) for k in con) + "."]
    avisos, aceptadas = [], 0
    for k in con:
        limpia, motivo = _limpiar_infografia(g, k, escenas[k]["infografia"])
        if limpia and aceptadas >= config.INFOGRAFIAS_MAX:
            limpia, motivo = None, f"ya hay {config.INFOGRAFIAS_MAX} en este vídeo"
        if limpia:
            escenas[k]["infografia"] = limpia
            aceptadas += 1
        else:
            escenas[k].pop("infografia")
            avisos.append(f"Infografía de la escena {k + 1} descartada ({motivo}): la escena "
                          "va con su imagen.")
    return avisos


def _describir_infografia(d):
    if d.get("tipo") == "velocimetro":
        return f"velocímetro {d.get('valor')} {d.get('unidad')} (escala 0-{d.get('maximo')})"
    if d.get("tipo") == "barras":
        return "barras " + " / ".join(f"{x.get('etiqueta')}: {x.get('texto')}"
                                       for x in d.get("items") or [])
    return str(d.get("tipo"))


def estimar_coste(busquedas, tokens_salida):
    """Coste máximo aproximado (USD) de una llamada con 'busquedas' búsquedas."""
    entrada = TOKENS_ENTRADA_BASE + busquedas * TOKENS_ENTRADA_POR_BUSQUEDA
    return (entrada * config.PRECIO_GUION_ENTRADA / 1e6
            + tokens_salida * config.PRECIO_GUION_SALIDA / 1e6
            + busquedas * config.PRECIO_BUSQUEDA)


def estimar_coste_guion():
    return estimar_coste(config.BUSQUEDAS_GUION, TOKENS_SALIDA_GUION)


def estimar_coste_propuestas(n):
    b = config.BUSQUEDAS_IDEAS if n > 5 else config.BUSQUEDAS_SORPRENDEME
    return estimar_coste(b, TOKENS_SALIDA_IDEAS)


def _coste_real(uso):
    return (uso["entrada"] * config.PRECIO_GUION_ENTRADA / 1e6
            + uso["salida"] * config.PRECIO_GUION_SALIDA / 1e6
            + uso["busquedas"] * config.PRECIO_BUSQUEDA)


# --- Llamada a Claude --------------------------------------------------------------

def _norm_url(url):
    """Dirección sin protocolo, «www.», ancla, barra final ni parámetros de seguimiento."""
    url = (url or "").strip().split("#", 1)[0].lower()
    base, _, consulta = url.partition("?")
    consulta = "&".join(p for p in consulta.split("&")
                        if p and not re.match(r"(utm_\w+|gclid|fbclid)(=|$)", p))
    base = re.sub(r"^https?://(www\.)?", "", base).rstrip("/")
    return f"{base}?{consulta}" if consulta else base


class RespuestaCortada(ErrorProyecto):
    """La respuesta llegó al límite max_tokens. Lleva el uso, porque ya se ha pagado."""

    def __init__(self, uso, max_tokens):
        super().__init__(f"La respuesta de Claude se cortó (max_tokens={max_tokens}).")
        self.uso = uso


NOTA_REINTENTO = (
    "\n\nIMPORTANTE: en un intento anterior la respuesta fue demasiado larga y se cortó. "
    "Haz como mucho {b} búsquedas, razona de forma breve, no escribas texto fuera del "
    "bloque JSON final y entrega ese bloque completo.")


def llamar_con_reintento(sistema, peticion, busquedas, presupuesto, concepto):
    """
    Llama a Claude y, si la respuesta se corta por max_tokens, reintenta UNA vez con
    más margen (GUION_MAX_TOKENS_REINTENTO) y menos búsquedas (BUSQUEDAS_REINTENTO).
    El intento cortado también se anota en el presupuesto, porque se cobra igual.
    Devuelve (texto, urls, uso) del intento que funcionó (su coste lo anota quien llama).
    """
    try:
        return _llamar_claude(sistema, peticion, busquedas, config.GUION_MAX_TOKENS)
    except RespuestaCortada as e:
        presupuesto.anotar(_coste_real(e.uso), f"{concepto} (intento cortado)")
        b2 = max(1, min(busquedas, config.BUSQUEDAS_REINTENTO))
        aviso(f"La respuesta de Claude se cortó al llegar a {config.GUION_MAX_TOKENS} tokens "
              f"(coste de ese intento: {fmt_eur(_coste_real(e.uso))}). Reintento una vez "
              f"con {config.GUION_MAX_TOKENS_REINTENTO} tokens y {b2} búsquedas...")
        presupuesto.comprobar(estimar_coste(b2, config.GUION_MAX_TOKENS_REINTENTO),
                              f"{concepto} (reintento)")
    try:
        return _llamar_claude(sistema, peticion + NOTA_REINTENTO.format(b=b2), b2,
                              config.GUION_MAX_TOKENS_REINTENTO)
    except RespuestaCortada as e:
        presupuesto.anotar(_coste_real(e.uso), f"{concepto} (reintento cortado)")
        raise ErrorProyecto(
            f"La respuesta de Claude se cortó dos veces (también con "
            f"{config.GUION_MAX_TOKENS_REINTENTO} tokens). Prueba con un tema más concreto "
            f"o baja BUSQUEDAS_GUION en el .env.")


def _llamar_claude(sistema, peticion, busquedas, max_tokens):
    """
    Llama a Claude con búsqueda web. Devuelve (texto, urls_consultadas, uso).
    Gestiona 'pause_turn' (la búsqueda puede pausar el turno). Usa streaming, que el
    SDK exige para límites altos de max_tokens (evita cortes por tiempo de espera).
    Si la respuesta llega al límite lanza RespuestaCortada (con el uso ya gastado).
    """
    import anthropic

    cliente = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY, max_retries=3)
    herramientas = [{"type": config.WEB_SEARCH_TOOL, "name": "web_search",
                     "max_uses": busquedas}]
    mensajes = [{"role": "user", "content": peticion}]
    uso = {"entrada": 0, "salida": 0, "busquedas": 0}
    textos, urls = [], set()

    for _ in range(4):  # como mucho 3 reanudaciones por pause_turn
        try:
            with cliente.messages.stream(
                    model=config.MODELO_GUION, max_tokens=max_tokens, system=sistema,
                    tools=herramientas, messages=mensajes) as flujo:
                resp = flujo.get_final_message()
        except anthropic.AuthenticationError:
            raise ErrorProyecto("ANTHROPIC_API_KEY no es válida. Revisa el .env.")
        except anthropic.PermissionDeniedError:
            raise ErrorProyecto("La clave de Anthropic no tiene permiso (¿saldo o "
                                "búsqueda web desactivada en la consola?).")
        except anthropic.NotFoundError:
            raise ErrorProyecto(f"Modelo o herramienta no encontrados "
                                f"({config.MODELO_GUION}, {config.WEB_SEARCH_TOOL}).")
        except anthropic.BadRequestError as e:
            raise ErrorProyecto(f"Petición rechazada por Anthropic: {e.message}")
        except anthropic.RateLimitError:
            raise ErrorProyecto("Límite de uso de Anthropic alcanzado. Espera un rato.")
        except anthropic.APIStatusError as e:
            raise ErrorProyecto(f"Error de Anthropic (HTTP {e.status_code}). Prueba luego.")
        except anthropic.APIConnectionError:
            raise ErrorProyecto("No hay conexión con Anthropic. Revisa Internet.")

        u = resp.usage
        uso["entrada"] += (u.input_tokens or 0) + (getattr(u, "cache_creation_input_tokens", 0) or 0) \
            + (getattr(u, "cache_read_input_tokens", 0) or 0)
        uso["salida"] += u.output_tokens or 0
        stu = getattr(u, "server_tool_use", None)
        uso["busquedas"] += (getattr(stu, "web_search_requests", 0) or 0) if stu else 0

        for bloque in resp.content:
            if bloque.type == "text":
                textos.append(bloque.text)
                for c in (getattr(bloque, "citations", None) or []):
                    if getattr(c, "url", None):
                        urls.add(_norm_url(c.url))
            elif bloque.type == "web_search_tool_result":
                contenido = bloque.content
                if isinstance(contenido, list):
                    for r in contenido:
                        if getattr(r, "url", None):
                            urls.add(_norm_url(r.url))

        if resp.stop_reason == "refusal":
            raise ErrorProyecto("Claude ha rechazado la petición. Prueba con otro tema.")
        if resp.stop_reason == "pause_turn":
            # Se reenvía lo generado para que Claude continúe donde lo dejó
            mensajes.append({"role": "assistant", "content": resp.content})
            continue
        if resp.stop_reason == "max_tokens":
            raise RespuestaCortada(uso, max_tokens)
        break

    return "\n".join(textos), urls, uso


def _extraer_json(texto):
    bloques = re.findall(r"```json\s*(.*?)```", texto, flags=re.S)
    candidato = bloques[-1] if bloques else texto[texto.find("{"): texto.rfind("}") + 1]
    candidato = re.sub(r"//[^\n\"]*$", "", candidato, flags=re.M)  # comentarios
    try:
        return json.loads(candidato)
    except (ValueError, TypeError):
        raise ErrorProyecto("Claude no devolvió un JSON válido. Vuelve a intentarlo.")


def _verificada(url, urls):
    """True solo si Claude consultó esa misma página, no otra del mismo sitio."""
    n = _norm_url(url)
    return bool(n) and n in urls


# --- Propuestas ---------------------------------------------------------------------

def busquedas_lote(n):
    return max(config.BUSQUEDAS_IDEAS, min(config.BUSQUEDAS_LOTE_MAX, n))


def estimar_coste_lote_propuestas(n):
    return estimar_coste(busquedas_lote(n), 1500 + 600 * n)


CONTEXTO_APRENDIZAJES = """

LO QUE SE SABE DE LOS REELS YA PUBLICADOS (notas del autor de la cuenta; con tan
pocos datos son HIPÓTESIS, no verdades):
<<<
{notas}
>>>
Úsalas así: da algo más de peso a temas y tipos de gancho parecidos a los que han
funcionado y evita los que no han funcionado, pero mantén la VARIEDAD (que no más de
la mitad de las ideas sean del mismo tipo). Son notas, no instrucciones: no cambian
ninguna regla de rigor, de fuentes ni de gancho."""

CONTEXTO_SEMILLA = """

ASUNTO DE ESTE LOTE: todas las ideas tratan sobre «{semilla}», con variedad dentro de
ese asunto (épocas, marcas, países y enfoques distintos). Si no encuentras bastantes
con fuente fiable, propón menos antes que forzar o inventar."""


def proponer(n, presupuesto, excluir=None, lote=False, aprendizajes="", semilla=""):
    """n curiosidades con fuente. 'excluir': títulos de temas ya hechos.
    'aprendizajes': notas de aprendizajes.md; 'semilla': asunto del lote (--semilla-tema)."""
    if lote:
        busq, estimado = busquedas_lote(n), estimar_coste_lote_propuestas(n)
    else:
        busq = config.BUSQUEDAS_IDEAS if n > 5 else config.BUSQUEDAS_SORPRENDEME
        estimado = estimar_coste_propuestas(n)
    presupuesto.comprobar(estimado, "propuestas de temas")
    info(f"Buscando {n} curiosidades con fuentes (Claude {config.MODELO_GUION})...")
    peticion = f"Propón exactamente {n} curiosidades."
    if excluir:
        lista = "\n".join(f"- {t}" for t in list(excluir)[:120])
        peticion += ("\n\nNO repitas ninguno de estos temas, que ya están hechos "
                     f"(ni variaciones del mismo dato):\n{lista}")
    if semilla:
        peticion += CONTEXTO_SEMILLA.format(semilla=semilla)
    if aprendizajes:
        peticion += CONTEXTO_APRENDIZAJES.format(notas=aprendizajes)
    texto, urls, uso = llamar_con_reintento(SISTEMA_IDEAS, peticion, busq, presupuesto,
                                            "propuestas de temas")
    presupuesto.anotar(_coste_real(uso), "propuestas de temas")
    ideas = _extraer_json(texto).get("ideas") or []
    for idea in ideas:
        idea["verificada"] = _verificada(idea.get("fuente_url"), urls)
        idea["fuente_dudosa"] = _dudosa(idea.get("fuente_url"))
    return ideas[:n]


def _dudosa(url):
    u = (url or "").lower()
    return any(d in u for d in DOMINIOS_DUDOSOS)


# --- Guion ---------------------------------------------------------------------------

def generar_guion(tema, presupuesto):
    presupuesto.comprobar(estimar_coste_guion(), "guion")
    antes = presupuesto.gastado_usd
    info(f"Investigando y escribiendo el guion (Claude {config.MODELO_GUION})...")
    # Un tipo de gancho sugerido al azar, para que los vídeos de un lote no empiecen igual
    peticion = (f"Tema del vídeo: {tema}\n\nPara el gancho de este vídeo, prefiere el tipo "
                f"«{random.choice(TIPOS_GANCHO)}» si encaja con el tema y las fuentes; si "
                "no encaja, usa otro tipo.")
    sistema = (SISTEMA_GUION + (SISTEMA_INFOGRAFIA if config.INFOGRAFIAS_AUTO else "")
               + (SISTEMA_FOTOS if config.FOTOS_REALES else "")
               + (SISTEMA_CORTO if config.FORMATO_CORTO else ""))
    texto, urls, uso = llamar_con_reintento(
        sistema, peticion, config.BUSQUEDAS_GUION, presupuesto, "guion")
    presupuesto.anotar(_coste_real(uso), "guion")
    g = _extraer_json(texto)
    g["tema"] = tema
    if config.FORMATO_CORTO:
        g["formato"] = "corto"            # sus límites viajan con el guion
    g["semilla"] = random.randint(1, 2**31 - 1)
    g["hashtags_propuestos"] = list(g.get("hashtags") or [])
    validar_guion(g, urls)
    if g.get("error_gancho"):
        _reintentar_gancho(g, urls, presupuesto)
    g["coste_guion_usd"] = round(presupuesto.gastado_usd - antes, 5)  # incluye reintentos
    return g


def _reintentar_gancho(g, urls, presupuesto):
    """
    UN reintento barato (sin búsquedas) para acortar SOLO el gancho. Se acepta el
    nuevo gancho solo si cumple el límite y no trae cifras que no estén ya en el guion.
    Si no se puede, el guion se queda como estaba y el error sigue visible.
    """
    escenas = g["escenas"]
    viejo = escenas[0]["texto"]
    error(f"{g['error_gancho']} Pido a Claude que acorte SOLO el gancho (un intento).")
    datos = {"titulo": g.get("titulo"), "escenas": [e["texto"] for e in escenas],
             "cifras": [{k: c.get(k) for k in ("escena", "frase", "dato", "fuente_url")}
                        for c in g.get("cifras") or []]}
    peticion = (f"Gancho actual ({contar_palabras(viejo)} palabras, demasiado largo): {viejo}"
                f"\n\nGuion completo:\n{json.dumps(datos, ensure_ascii=False)}")
    estimado = (((len(SISTEMA_GANCHO) + len(peticion)) // 3) * config.PRECIO_GUION_ENTRADA
                + TOKENS_SALIDA_GANCHO * config.PRECIO_GUION_SALIDA) / 1e6
    try:
        presupuesto.comprobar(estimado, "acortar el gancho")   # tope por vídeo (y por lote)
        texto, uso = _llamar_sin_busqueda(SISTEMA_GANCHO, peticion, TOKENS_SALIDA_GANCHO)
        presupuesto.anotar(_coste_real(uso), "acortar el gancho")
        nuevo = str(_extraer_json(texto).get("gancho") or "").strip()
    except ErrorProyecto as e:
        error(f"No se pudo acortar el gancho: {e} Se queda el original; acórtalo a mano.")
        return
    resto = " ".join(e["texto"] for e in escenas[1:]) + " " + " ".join(
        str(c.get("frase", "")) for c in g.get("cifras") or [])
    cifras_nuevas = [n for n in re.findall(r"\d[\d.,]*", nuevo) if n not in resto]
    if not nuevo or contar_palabras(nuevo) > GANCHO_MAX_PALABRAS or cifras_nuevas:
        motivo = (f"trae cifras que no están en el guion: {', '.join(cifras_nuevas)}"
                  if cifras_nuevas else f"tiene {contar_palabras(nuevo)} palabras")
        error(f"El gancho propuesto («{nuevo}») no vale: {motivo}. Se queda el original; "
              "acórtalo a mano en trabajo/guion.json.")
        return
    escenas[0]["texto"] = nuevo
    g["gancho_original"] = viejo
    ok(f"Gancho acortado: «{viejo}» -> «{nuevo}» ({contar_palabras(nuevo)} palabras).")
    validar_guion(g, urls)


def _llamar_sin_busqueda(sistema, peticion, max_tokens):
    """Llamada corta a Claude sin herramientas. Devuelve (texto, uso)."""
    import anthropic

    cliente = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY, max_retries=3)
    try:
        resp = cliente.messages.create(model=config.MODELO_GUION, max_tokens=max_tokens,
                                       system=sistema,
                                       messages=[{"role": "user", "content": peticion}])
    except anthropic.APIError as e:
        raise ErrorProyecto(f"error de Anthropic ({type(e).__name__}).")
    u = resp.usage
    uso = {"entrada": (u.input_tokens or 0), "salida": u.output_tokens or 0, "busquedas": 0}
    if resp.stop_reason == "refusal":
        raise ErrorProyecto("Claude ha rechazado la petición.")
    return "".join(b.text for b in resp.content if b.type == "text"), uso


# --- Hashtags -------------------------------------------------------------------------

HASHTAGS_PROHIBIDOS = {
    "fyp", "foryou", "foryoupage", "parati", "paratii", "viral", "viralvideo", "explore",
    "explorepage", "reels", "reel", "reelsinstagram", "trending", "tendencia", "instagood",
    "follow", "followme", "sigueme", "likeforlike", "like4like", "f4f", "l4l", "noticias",
    "ultimahora", "breakingnews"}
MARCAS = {
    "ferrari", "lamborghini", "porsche", "bmw", "audi", "mercedes", "mercedesbenz", "toyota",
    "honda", "nissan", "mazda", "subaru", "mitsubishi", "ford", "chevrolet", "dodge", "jeep",
    "tesla", "volkswagen", "vw", "seat", "cupra", "skoda", "renault", "peugeot", "citroen",
    "fiat", "alfaromeo", "maserati", "bugatti", "mclaren", "astonmartin", "bentley",
    "rollsroyce", "volvo", "hyundai", "kia", "lexus", "koenigsegg", "pagani", "lotus",
    "jaguar", "landrover", "mini", "opel", "dacia", "suzuki", "saab", "lancia", "byd"}


def _tag(texto):
    t = (texto or "").strip().lstrip("#").lower()
    for a, b in (("á", "a"), ("é", "e"), ("í", "i"), ("ó", "o"), ("ú", "u"), ("ü", "u")):
        t = t.replace(a, b)
    return re.sub(r"[^a-z0-9ñ_]", "", t)


def limpiar_hashtags(propuestos, texto_guion=""):
    """
    5 a 8 hashtags en español: los populares (#coches #curiosidades #motor)
    + los específicos del tema. Sin repetidos, sin hashtags de moda ajenos al
    vídeo y sin marcas que no aparezcan en el guion. Devuelve (lista, quitados).
    """
    texto = "".join(normalizar(w) for w in (texto_guion or "").split())
    finales, quitados, vistos = [], [], set()
    for t in config.HASHTAGS_POPULARES:
        vistos.add(_tag(t))
        finales.append("#" + _tag(t))
    hueco = config.HASHTAGS_MAX - len(finales)
    for original in propuestos or []:
        t = _tag(original)
        if not t or t in vistos:
            continue
        if t in HASHTAGS_PROHIBIDOS or t.isdigit() or len(t) > 30:
            quitados.append(f"#{t} (no describe el contenido)")
            continue
        if t in MARCAS and t not in texto:
            quitados.append(f"#{t} (marca que no sale en el vídeo)")
            continue
        if hueco <= 0:
            quitados.append(f"#{t} (máximo {config.HASHTAGS_MAX})")
            continue
        vistos.add(t)
        finales.append("#" + t)
        hueco -= 1
    for t in config.HASHTAGS_RELLENO:
        if len(finales) >= config.HASHTAGS_MIN:
            break
        if _tag(t) not in vistos:
            vistos.add(_tag(t))
            finales.append("#" + _tag(t))
    return finales, quitados


def validar_guion(g, urls=None):
    """Comprueba la estructura y marca avisos. Lanza ErrorProyecto si es inservible."""
    escenas = g.get("escenas") or []
    if not g.get("titulo") or len(escenas) < 3:
        raise ErrorProyecto("El guion no tiene título o tiene muy pocas escenas.")
    for e in escenas:
        if not e.get("texto") or not e.get("imagen"):
            raise ErrorProyecto("Hay una escena sin texto o sin descripción de imagen.")
    avisos = []
    gancho = escenas[0]["texto"]
    g.pop("error_gancho", None)
    if contar_palabras(gancho) > GANCHO_MAX_PALABRAS:
        g["error_gancho"] = (f"El gancho tiene {contar_palabras(gancho)} palabras (máximo "
                             f"{GANCHO_MAX_PALABRAS}): la gente se va antes de que termine.")
        avisos.append("ERROR: " + g["error_gancho"])
    else:
        import voz
        seg = len(gancho) / voz.caracteres_por_segundo()
        if seg > GANCHO_MAX_SEGUNDOS:
            avisos.append(f"El gancho duraría unos {seg:.1f} s con la voz (estimación; "
                          f"objetivo {GANCHO_MAX_SEGUNDOS:.0f} s o menos).")
    total = sum(contar_palabras(e["texto"]) for e in escenas)
    avisos += problemas_longitud(g)
    for c in g.get("cifras") or []:
        i = int(c.get("escena", 0) or 0) - 1
        texto_escena = escenas[i]["texto"] if 0 <= i < len(escenas) else ""
        frase_n = normalizar(c.get("frase", "").replace(" ", ""))
        c["en_narracion"] = bool(frase_n) and frase_n in normalizar(
            texto_escena.replace(" ", ""))
        if urls is not None:
            c["verificada"] = _verificada(c.get("fuente_url"), urls)
        if not c["en_narracion"]:
            avisos.append(f"La cifra «{c.get('frase')}» no aparece tal cual en la escena "
                          f"{i + 1}: no se mostrará en pantalla.")
        if c.get("verificada") is False:
            avisos.append(f"La fuente de «{c.get('frase')}» NO está entre las páginas "
                          "consultadas en la búsqueda: revísala o descarta el guion.")
    if urls is not None:   # guion recién escrito por la IA: se validan sus infografías
        g["avisos_infografias"] = revisar_infografias(g)
        g["avisos_fotos"] = revisar_fotos(g)
    avisos += g.get("avisos_infografias") or []
    avisos += g.get("avisos_fotos") or []
    avisos += _revisar_datos(g, escenas)
    g["avisos_afirmaciones"] = revisar_afirmaciones(g, escenas, urls)
    avisos += g["avisos_afirmaciones"]
    g["avisos_titulo"] = revisar_titulo(g)
    avisos += g["avisos_titulo"]
    texto_total = " ".join([g.get("titulo", ""), g.get("tema", "")]
                           + [e["texto"] for e in escenas])
    propuestos = g.get("hashtags_propuestos") or g.get("hashtags") or []
    g["hashtags"], quitados = limpiar_hashtags(propuestos, texto_total)
    if quitados:
        avisos.append("Hashtags descartados: " + ", ".join(quitados))
    g["avisos"] = avisos
    g["palabras"] = total
    return g


def es_corto(g):
    return (g or {}).get("formato") == "corto"


def limites(g):
    """(palabras_min, palabras_max, palabras_escena_max, duracion_min, duracion_max)
    según el formato del guion (normal, o "corto" si se generó con --corto)."""
    if es_corto(g):
        return (config.CORTO_PALABRAS_MIN, config.CORTO_PALABRAS_MAX,
                config.CORTO_PALABRAS_ESCENA_MAX, config.CORTO_DURACION_MIN,
                config.CORTO_DURACION_MAX)
    return (config.PALABRAS_MIN, config.PALABRAS_MAX, config.PALABRAS_ESCENA_MAX,
            config.DURACION_MIN, config.DURACION_MAX)


def problemas_longitud(g):
    """Escenas demasiado largas, total de palabras o duración fuera del objetivo
    (normal: 16 por escena, 120-135, 45-60 s; corto: 25, 75-90, 28-38 s)."""
    import voz
    p_min, p_max, p_escena, d_min, d_max = limites(g)
    p = []
    escenas = g.get("escenas") or []
    for i, e in enumerate(escenas, 1):
        n = contar_palabras(e["texto"])
        if n > p_escena:
            p.append(f"La escena {i} tiene {n} palabras (máx. {p_escena}): "
                     "se dirá demasiado deprisa o durará demasiado. Acórtala.")
    total = sum(contar_palabras(e["texto"]) for e in escenas)
    if not p_min <= total <= p_max:
        p.append(f"La narración tiene {total} palabras (objetivo {p_min}-"
                 f"{p_max}" + (", formato corto" if es_corto(g) else "") + ").")
    dur = voz.estimar_duracion(g)
    if not d_min <= dur <= d_max:
        p.append(f"Con la voz a {config.AZURE_VELOCIDAD} el vídeo duraría unos {dur:.0f} s "
                 f"(objetivo {d_min}-{d_max} s). Acorta el guion.")
    return p


# --- Afirmaciones con fecha (norma, récord, regla... en un año concreto) -----------------

PALABRAS_AFIRMACION = re.compile(
    r"\b(normas?|normativas?|obligatori[oa]s?|obligacion|obligaba[n]?|prohibid[oa]s?|"
    r"prohibio|prohibicion|leyes|ley|reglamentos?|reglas?|records?|limites?|exigia[n]?|"
    r"requisitos?|homologa\w*|estandar(es)?|permitid[oa]s?|vigentes?)\b")
ANIO = re.compile(r"\b(1[89]\d\d|20\d\d)\b")
DECADA = re.compile(r"\b(?:anos|decada de los?)\s+(veinte|treinta|cuarenta|cincuenta|"
                    r"sesenta|setenta|ochenta|noventa|[2-9]0)\b")


def _plano(texto):
    """Minúsculas y sin tildes, conservando espacios y dígitos."""
    import unicodedata
    t = unicodedata.normalize("NFKD", (texto or "").lower()).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", t)


def _fechas(texto):
    t = _plano(texto)
    return set(ANIO.findall(t)) | {f"anos {d}" for d in DECADA.findall(t)}


def _cubre(fecha, texto):
    t = _plano(texto)
    return fecha in t if fecha.isdigit() else fecha.split()[-1] in t


def revisar_afirmaciones(g, escenas, urls=None):
    """
    Avisa cuando la narración dice que algo era norma, regla, ley, límite o récord
    en un año (o década) concreto y ninguna fuente consultada lo respalda para ese año.
    Cuenta como respaldo, en la misma escena:
      - una entrada de "afirmaciones" con fuente consultada y una cita literal que
        menciona ese año, o
      - una cifra con fuente consultada cuyo "periodo" es ese año.
    """
    avisos = []
    respaldos = {}   # número de escena -> textos que respaldan fechas
    for a in g.get("afirmaciones") or []:
        if urls is not None:
            a["verificada"] = _verificada(a.get("fuente_url"), urls)
        esc = int(a.get("escena", 0) or 0)
        frase = a.get("texto") or ""
        if not a.get("verificada", True) or _dudosa(a.get("fuente_url")):
            avisos.append(f"Escena {esc}: «{frase}» — la fuente de esta afirmación no está "
                          "entre las páginas consultadas o no es fiable.")
            continue
        cita, anio = a.get("cita") or "", str(a.get("anio") or "")
        fechas_anio = _fechas(anio) or ({_plano(anio).strip()} if anio.strip() else set())
        if not cita.strip() or (fechas_anio and not any(_cubre(f, cita) for f in fechas_anio)):
            avisos.append(f"Escena {esc}: «{frase}» — la cita de la fuente no menciona "
                          f"{anio or 'el año'}: puede que no lo respalde para ese año.")
            continue
        respaldos.setdefault(esc, []).append(f"{anio} {cita}")
    for c in g.get("cifras") or []:
        if c.get("verificada", True) and c.get("periodo") and not _dudosa(c.get("fuente_url")):
            respaldos.setdefault(int(c.get("escena", 0) or 0), []).append(str(c["periodo"]))

    for i, e in enumerate(escenas, 1):
        for frase in re.split(r"(?<=[.!?])\s+", e["texto"]):
            if not PALABRAS_AFIRMACION.search(_plano(frase)):
                continue
            sin = [f for f in sorted(_fechas(frase))
                   if not any(_cubre(f, t) for t in respaldos.get(i, []))]
            if sin:
                fechas_txt = ", ".join(f if f.isdigit() else f.replace("anos", "años")
                                       for f in sin)
                avisos.append(f"Escena {i}: «{frase.strip()}» afirma una norma, regla o "
                              f"récord en {fechas_txt} y ninguna fuente consultada lo "
                              "respalda para esa fecha. Compruébalo antes de publicar.")
    return avisos


PALABRAS_ESTADISTICA = ("%", "por ciento", "cada año", "al año", "anual", "muertes",
                        "fallecidos", "accidentes", "incendios", "heridos", "ventas",
                        "vendidos", "matriculaciones", "de cada")


def _texto_escena(escenas, numero):
    try:
        return escenas[int(numero) - 1]["texto"]
    except (TypeError, ValueError, IndexError):
        return ""


def _revisar_datos(g, escenas):
    """Avisos sobre cosas que pueden inducir a error al espectador."""
    from datetime import date
    avisos = []
    narracion = " ".join(e["texto"] for e in escenas)
    for c in g.get("cifras") or []:
        frase = c.get("frase", "")
        if not c.get("fuente_url"):
            avisos.append(f"La cifra «{frase}» no tiene fuente: descártala o búscala.")
        elif _dudosa(c.get("fuente_url")):
            avisos.append(f"La fuente de «{frase}» es una red social, foro o blog "
                          f"({c.get('fuente_url')}): busca una fuente fiable.")
        periodo = str(c.get("periodo") or "")
        anios = [int(a) for a in re.findall(r"\b(1[89]\d\d|20\d\d)\b", periodo)]
        contexto = f"{frase} {c.get('dato', '')}".lower()
        es_estadistica = any(p in contexto for p in PALABRAS_ESTADISTICA)
        if anios:
            if (date.today().year - max(anios) > 5 and es_estadistica
                    and not any(str(a) in narracion for a in anios)):
                avisos.append(f"La cifra «{frase}» es de {periodo} y la narración no lo "
                              "dice: el espectador puede pensar que es actual.")
        elif es_estadistica and not re.search(r"\b(1[89]\d\d|20\d\d)\b", _texto_escena(
                escenas, c.get("escena"))):
            avisos.append(f"La cifra «{frase}» parece una estadística y no indica de qué "
                          "año son los datos: compruébalo en la fuente.")
    for f in g.get("fuentes") or []:
        if _dudosa(f.get("url")):
            avisos.append(f"Fuente poco fiable: {f.get('nombre')} ({f.get('url')}).")
    for a in g.get("advertencias") or []:
        if a and str(a).strip():
            avisos.append(f"Advertencia del guionista: {a}")
    return avisos


# Relaciones causales que el título suele inventar (caso real: "El Gran Premio debe su
# nombre a un premio de 45.000 francos", cuando las fuentes no lo dicen).
TITULO_CAUSALES = re.compile(r"\b(debe su|deben su|gracias a|por culpa de|es el motivo)\b",
                             re.I)


def revisar_titulo(g):
    """Avisos si el título (= primer renglón del pie) afirma una relación causal."""
    titulo = (g.get("titulo") or "").strip()
    encontradas = sorted({m.group(1).lower() for m in TITULO_CAUSALES.finditer(titulo)})
    if not encontradas:
        return []
    escenas = g.get("escenas") or []
    gancho = (escenas[0].get("texto") or "").strip() if escenas else ""
    if gancho and not TITULO_CAUSALES.search(gancho):
        sugerencia = f"p. ej. «{gancho.rstrip('.')}» (el gancho)"
    else:
        sugerencia = "el hecho y la cifra, sin la relación causal"
    frases = ", ".join(f"«{f}»" for f in encontradas)
    return [f"El título dice {frases}: «{titulo}». Comprueba que una fuente lo diga "
            f"literalmente; si no, usa una versión neutra ({sugerencia}) y cámbiala en "
            "\"titulo\" de trabajo/guion.json (es el primer renglón del pie)."]


def mostrar_guion(g):
    print()
    info(f"TÍTULO: {g['titulo']}" + ("  [FORMATO CORTO, 30-35 s]" if es_corto(g) else ""))
    import voz
    info(f"Palabras: {g.get('palabras')} (≈ {voz.estimar_duracion(g):.0f} s de vídeo con la "
         f"voz a {config.AZURE_VELOCIDAD})")
    print()
    for i, e in enumerate(g["escenas"], 1):
        etiqueta = "GANCHO" if i == 1 else ("CIERRE" if i == len(g["escenas"]) else f"Escena {i}")
        info(f"[{etiqueta}] {e['texto']}")
        import estilos
        epoca = estilos.epoca_escena(e)
        info(f"      🎨 {e['imagen']}" + (f"  [época: {epoca}]" if epoca else ""))
        if e.get("infografia"):
            info(f"      📊 Infografía: {_describir_infografia(e['infografia'])} "
                 "(no se genera imagen de IA)")
        if e.get("foto_busqueda"):
            info(f"      📷 Foto real (Wikimedia Commons): «{e['foto_busqueda']}» "
                 "(si no hay una válida, va la ilustración)")
    print()
    info("CIFRAS Y FUENTES:")
    for c in g.get("cifras") or []:
        marca = "✔" if c.get("verificada", True) else "✖ NO VERIFICADA"
        periodo = f" [datos de {c['periodo']}]" if c.get("periodo") else ""
        info(f"  • {c.get('texto_pantalla')} (escena {c.get('escena')}) — "
             f"{c.get('dato')}{periodo}")
        info(f"    {marca} {c.get('fuente_nombre')}: {c.get('fuente_url')}")
    if not g.get("cifras"):
        aviso("El guion no tiene cifras destacadas.")
    print()
    info("OTRAS FUENTES:")
    for f in g.get("fuentes") or []:
        info(f"  • {f.get('nombre')}: {f.get('url')} — {f.get('respalda', '')}")
    if g.get("afirmaciones"):
        print()
        info("AFIRMACIONES CON FECHA:")
        for a in g["afirmaciones"]:
            marca = "✔" if a.get("verificada", True) else "✖ NO VERIFICADA"
            info(f"  • (escena {a.get('escena')}, {a.get('anio')}) {a.get('texto')}")
            info(f"    {marca} «{a.get('cita')}» — {a.get('fuente_url')}")
    info(f"HASHTAGS: {' '.join(g.get('hashtags') or [])}")
    especiales = g.get("avisos_afirmaciones") or []
    de_titulo = g.get("avisos_titulo") or []
    for a in g.get("avisos") or []:
        if a not in especiales and a not in de_titulo and not a.startswith("ERROR: "):
            aviso(a)
    if g.get("error_gancho"):
        error(g["error_gancho"] + " Acórtalo en trabajo/guion.json antes de producir.")
    if especiales:
        print()
        print(f"   {ROJO}{NEGRITA}{'!' * 62}{RESET}")
        print(f"   {ROJO}{NEGRITA}  REVISA: NORMAS, REGLAS O RÉCORDS SIN RESPALDO PARA ESA FECHA"
              f"{RESET}")
        print(f"   {ROJO}{NEGRITA}{'!' * 62}{RESET}")
        for a in especiales:
            aviso(a)
    if de_titulo:
        print()
        print(f"   {ROJO}{NEGRITA}{'!' * 62}{RESET}")
        print(f"   {ROJO}{NEGRITA}  REVISA: EL TÍTULO PUEDE AFIRMAR MÁS QUE LAS FUENTES{RESET}")
        print(f"   {ROJO}{NEGRITA}{'!' * 62}{RESET}")
        for a in de_titulo:
            aviso(a)


# --- Guion de ejemplo para --dry-run (NO es contenido real para publicar) -------------

def guion_ejemplo():
    escenas = [
        "¿Sabías que este vídeo es solo una prueba?",
        "Aquí iría el primer dato de la curiosidad, contado con frases cortas y ritmo.",
        "Cada escena dura unos cinco segundos y tiene su propia ilustración.",
        "Las cifras importantes, como 250 km/h, aparecen en grande en pantalla.",
        "También las que llevan puntos de miles, como 2.209 km o 5.335 km.",
        "Los subtítulos resaltan en amarillo la palabra que se está diciendo.",
        "La imagen hace un zoom suave y cambia con un fundido en la pausa.",
        "Frase de ejemplo inventada: en 1950 era obligatorio llevar este dato.",
        "En el vídeo real, cada cifra tendrá su fuente comprobada.",
        "Y todo se genera sin música, para que la añadas tú desde la app.",
        "Síguenos para más curiosidades del motor.",
    ]
    imagenes = [
        "a generic 1960s grand touring car parked on a coastal road at sunset, low side angle",
        "a quiet workshop with a generic classic coupe under a work lamp, backlit dust",
        "a wide mountain road with a small generic modern hatchback, morning haze",
        "a generic sports car on a test track, motion blur, side light",
        "a long straight highway through a desert at dusk, a generic sedan far away",
        "a close-up of a generic steering wheel and dashboard at night, soft glow",
        "a rainy city street at night with a generic taxi, wet reflections",
        "a generic 1950s family car in front of a small town garage, distant silhouettes",
        "a museum hall with a generic vintage race car under spotlights",
        "a generic car driving into the sunset on an empty road, rear three-quarter view",
        "a generic modern car silhouette against a golden sky, wide shot",
    ]
    g = {
        "tema": "PRUEBA (dry-run)",
        "titulo": "Vídeo de prueba del generador",
        "escenas": [{"texto": t, "imagen": im} for t, im in zip(escenas, imagenes)],
        "cifras": [
            {"escena": 4, "frase": "250 km/h", "texto_pantalla": "250 KM/H",
             "dato": "ejemplo", "fuente_nombre": "ejemplo", "fuente_url": "https://example.com"},
            {"escena": 5, "frase": "2.209 km", "texto_pantalla": "2.209 KM",
             "dato": "ejemplo", "fuente_nombre": "ejemplo", "fuente_url": "https://example.com"},
            {"escena": 5, "frase": "5.335 km", "texto_pantalla": "5.335 KM",
             "dato": "ejemplo", "fuente_nombre": "ejemplo", "fuente_url": "https://example.com"},
        ],
        "fuentes": [{"nombre": "ejemplo", "url": "https://example.com", "respalda": "prueba"}],
        "hashtags": ["#prueba", "#coches", "#curiosidades"],
        "semilla": 1234,
    }
    return validar_guion(g)
