"""
voz.py — Voz en off con Azure Speech y marcas de tiempo por palabra.

Se sintetiza toda la narración de una vez (entonación natural) con SSML:
  - <bookmark> al inicio de cada escena -> momento exacto del cambio de imagen.
  - evento WordBoundary -> inicio y duración de cada palabra (subtítulos).

Resultado: voz.wav + palabras.json con
  {"duracion": s, "escenas": [inicio_s, ...], "palabras": [{"texto", "inicio", "fin", "escena"}]}
"""

import json
import re
from xml.sax.saxutils import escape

import config
from utils import ErrorProyecto, info


def pausa_ms(i):
    """Pausa (ms) ANTES de la escena i: más larga después del gancho."""
    if i == 0:
        return 0
    return config.PAUSA_GANCHO_MS if i == 1 else config.PAUSA_ESCENAS_MS


def factor_velocidad():
    """'+8%' -> 1.08, '-5%' -> 0.95. Si no es un porcentaje, 1.0."""
    m = re.fullmatch(r"\s*([+-]?\d+(?:[.,]\d+)?)\s*%\s*", config.AZURE_VELOCIDAD or "")
    return 1 + float(m.group(1).replace(",", ".")) / 100 if m else 1.0


def caracteres_por_segundo():
    return config.CARACTERES_POR_SEGUNDO * factor_velocidad()


def estimar_duracion(guion):
    """Segundos aproximados del vídeo (voz + pausas + cola) ANTES de generar la voz."""
    voz = contar_caracteres(guion) / caracteres_por_segundo()
    pausas = sum(pausa_ms(i) for i in range(len(guion["escenas"]))) / 1000
    return voz + pausas + config.COLA_FINAL


def contar_caracteres(guion):
    return sum(len(e["texto"]) for e in guion["escenas"])


def estimar_coste(guion):
    """USD. Con el plan gratuito de Azure (F0) es 0."""
    if config.AZURE_GRATIS:
        return 0.0
    return contar_caracteres(guion) * config.PRECIO_AZURE_MILLON / 1e6


def _ssml(guion):
    partes = []
    for i, e in enumerate(guion["escenas"]):
        if i:
            partes.append(f'<break time="{pausa_ms(i)}ms"/>')
        partes.append(f'<bookmark mark="e{i}"/>{escape(e["texto"])}')
    return (
        '<speak version="1.0" xmlns="http://www.w3.org/2001/10/synthesis" '
        'xmlns:mstts="https://www.w3.org/2001/mstts" xml:lang="es-ES">'
        f'<voice name="{escape(config.AZURE_VOZ)}">'
        f'<prosody rate="{escape(config.AZURE_VELOCIDAD)}">{" ".join(partes)}</prosody>'
        "</voice></speak>")


def _letras(texto):
    """Solo letras y dígitos, sin tildes: para comparar narraciones."""
    import unicodedata
    t = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in t if c.isalnum() and not unicodedata.combining(c))


def firma(guion):
    """Identifica la narración + voz + velocidad + pausas con que se generó el audio."""
    import hashlib
    return hashlib.sha1(_ssml(guion).encode("utf-8")).hexdigest()[:16]


def voz_reutilizable(guion, carpeta):
    """Devuelve los tiempos guardados si voz.wav y palabras.json corresponden a este
    guion (mismo texto y, si está guardada, misma firma de voz). Si no, None."""
    wav, js = carpeta / "voz.wav", carpeta / "palabras.json"
    if not (wav.exists() and wav.stat().st_size > 0 and js.exists()):
        return None
    try:
        datos = json.loads(js.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return None
    if datos.get("firma"):
        return datos if datos["firma"] == firma(guion) else None
    # palabras.json antiguo sin firma: se compara el texto dicho con el del guion
    dicho = _letras("".join(p["texto"] for p in datos.get("palabras") or []))
    guion_txt = _letras("".join(e["texto"] for e in guion["escenas"]))
    if dicho == guion_txt and len(datos.get("escenas") or []) == len(guion["escenas"]):
        return datos
    return None


def generar_voz(guion, carpeta, presupuesto):
    previa = voz_reutilizable(guion, carpeta)
    if previa:
        info("Voz: ya existía para este mismo texto, se reutiliza (sin coste).")
        return carpeta / "voz.wav", previa
    import azure.cognitiveservices.speech as speechsdk

    coste = estimar_coste(guion)
    presupuesto.comprobar(coste, "voz")
    wav = carpeta / "voz.wav"

    cfg = speechsdk.SpeechConfig(subscription=config.AZURE_SPEECH_KEY,
                                 region=config.AZURE_SPEECH_REGION)
    cfg.set_speech_synthesis_output_format(
        speechsdk.SpeechSynthesisOutputFormat.Riff48Khz16BitMonoPcm)
    # Pedimos los eventos de palabra (activados por defecto en versiones recientes)
    try:
        cfg.set_property(
            speechsdk.PropertyId.SpeechServiceResponse_RequestWordBoundary, "true")
    except AttributeError:
        pass
    sintetizador = speechsdk.SpeechSynthesizer(
        speech_config=cfg, audio_config=speechsdk.audio.AudioOutputConfig(filename=str(wav)))

    palabras, marcas = [], {}

    def al_palabra(evt):
        if evt.boundary_type == speechsdk.SpeechSynthesisBoundaryType.Word:
            inicio = evt.audio_offset / 10_000_000
            palabras.append({"texto": evt.text, "inicio": round(inicio, 3),
                             "fin": round(inicio + evt.duration.total_seconds(), 3),
                             "_pos": getattr(evt, "text_offset", -1)})

    def al_marcador(evt):
        marcas[evt.text] = evt.audio_offset / 10_000_000

    sintetizador.synthesis_word_boundary.connect(al_palabra)
    sintetizador.bookmark_reached.connect(al_marcador)

    info(f"Generando la voz ({config.AZURE_VOZ}, {contar_caracteres(guion)} caracteres)...")
    resultado = sintetizador.speak_ssml_async(_ssml(guion)).get()
    del sintetizador  # libera el archivo .wav

    if resultado.reason != speechsdk.ResultReason.SynthesizingAudioCompleted:
        detalle = ""
        if resultado.reason == speechsdk.ResultReason.Canceled:
            c = resultado.cancellation_details
            detalle = f"{c.reason}: {c.error_details or ''}"
        raise ErrorProyecto(
            f"Azure no pudo generar la voz ({detalle}). Revisa AZURE_SPEECH_KEY, "
            "AZURE_SPEECH_REGION y AZURE_VOZ en el .env.")
    presupuesto.anotar(coste, "voz")

    duracion = resultado.audio_duration.total_seconds()
    n = len(guion["escenas"])
    inicios = [marcas.get(f"e{i}") for i in range(n)]
    if any(t is None for t in inicios):
        inicios = _inicios_por_palabras(guion, palabras)
    inicios[0] = 0.0
    palabras = _quitar_texto_arrastrado(palabras)
    inicios = _corregir_marcadores(guion, palabras, inicios)
    for p in palabras:
        p.pop("_pos", None)
    palabras = separar_palabras(palabras)
    datos = {"duracion": round(duracion, 3), "escenas": [round(t, 3) for t in inicios],
             "palabras": asignar_escenas(palabras, inicios), "firma": firma(guion)}
    (carpeta / "palabras.json").write_text(
        json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    return wav, datos


def separar_palabras(palabras):
    """
    Azure a veces junta varias palabras en un solo evento («2.209 km» o
    «1923 a 5.335 km»). Se separan repartiendo su tiempo según las letras, para
    que los subtítulos y las cifras en pantalla se sincronicen palabra a palabra.
    """
    resultado = []
    for p in palabras:
        trozos = p["texto"].split()
        if len(trozos) <= 1:
            resultado.append(p)
            continue
        total = sum(len(t) for t in trozos) + len(trozos) - 1
        t, dur = p["inicio"], p["fin"] - p["inicio"]
        for k, trozo in enumerate(trozos):
            largo = dur * (len(trozo) + (1 if k < len(trozos) - 1 else 0)) / total
            nuevo = dict(p, texto=trozo, inicio=round(t, 3),
                         fin=round(t + largo * (0.9 if k < len(trozos) - 1 else 1), 3))
            resultado.append(nuevo)
            t += largo
    return resultado


def asignar_escenas(palabras, inicios):
    for p in palabras:
        p["escena"] = max(i for i, t in enumerate(inicios) if p["inicio"] >= t - 0.05) \
            if p["inicio"] >= inicios[0] - 0.05 else 0
    return palabras


def _quitar_texto_arrastrado(palabras):
    """
    Azure a veces devuelve en el evento de una palabra todo el texto que sigue
    («no.  Mucha gente deja ...») y luego repite esas palabras en sus propios eventos.
    Si la segunda palabra del evento coincide con el evento siguiente, el evento
    solo contenía la primera.
    """
    for p, sig in zip(palabras, palabras[1:]):
        trozos = p["texto"].split()
        if len(trozos) > 1 and _letras(trozos[1]) == _letras((sig["texto"].split() or [""])[0]):
            p["texto"] = trozos[0]
    return palabras


def _corregir_marcadores(guion, palabras, inicios):
    """
    Azure a veces devuelve un marcador de escena antes de que acabe la escena anterior
    (la imagen cambiaría en mitad de la frase). Con la posición de cada palabra en el
    SSML se sabe a qué escena pertenece; si el marcador no cae entre la última palabra
    de la escena anterior y la primera de la suya, se pone justo antes de esta última.
    """
    ssml = _ssml(guion)
    pos = [ssml.find(f'<bookmark mark="e{i}"/>') for i in range(len(inicios))]
    if any(x < 0 for x in pos):
        return inicios
    escena, actual = [], 0
    for p in palabras:  # palabra sin posición válida: la escena de la anterior
        if p.get("_pos", -1) >= pos[0]:
            actual = max(i for i, x in enumerate(pos) if x <= p["_pos"])
        escena.append(actual)
    inicios = list(inicios)
    for i in range(1, len(inicios)):
        previas = [p for p, e in zip(palabras, escena) if e == i - 1]
        suyas = [p for p, e in zip(palabras, escena) if e == i]
        if not previas or not suyas:
            continue
        fin_prev, ini_suya = max(p["fin"] for p in previas), suyas[0]["inicio"]
        if not fin_prev - 0.01 <= inicios[i] <= ini_suya + 0.05:
            inicios[i] = round(max(fin_prev, ini_suya - 0.03), 3)
    return inicios


def _inicios_por_palabras(guion, palabras):
    """Plan B si no llegan los marcadores: cuenta palabras por escena."""
    inicios, idx = [], 0
    for e in guion["escenas"]:
        inicios.append(palabras[idx]["inicio"] if idx < len(palabras) else inicios[-1])
        idx += len(e["texto"].split())
    return inicios


# --- Tiempos simulados para --dry-run (sin llamar a Azure) ----------------------------

def tiempos_simulados(guion):
    """Tiempos aproximados a la velocidad configurada (AZURE_VELOCIDAD y pausas)."""
    cps = caracteres_por_segundo()
    palabras, inicios, t = [], [], 0.0
    for i, e in enumerate(guion["escenas"]):
        t += pausa_ms(i) / 1000
        inicios.append(round(t, 3))
        for w in e["texto"].split():
            dur = (len(w) + 1) / cps
            limpio = w.strip("¿?¡!.,;:«»\"")
            if limpio:
                palabras.append({"texto": limpio, "inicio": round(t, 3),
                                 "fin": round(t + dur * 0.9, 3), "escena": i})
            t += dur
    return {"duracion": round(t, 3), "escenas": inicios, "palabras": palabras}
