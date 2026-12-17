"""
lote.py — Producción de vídeos en lote:  python main.py --lote 15

Fases (el estado se guarda en salida\\lotes\\lote-<fecha>.json, así que si algo
se para puedes seguir con --reanudar-lote sin repetir lo ya hecho ni pagarlo dos
veces):

  1. Propuestas: Claude propone N temas (+ unos de reserva) con gancho, dato
     principal y fuente. Se descartan solos los que no tienen la fuente
     verificada, tienen un gancho de más de 9 palabras (o que empieza por «¿Sabías
     que»), o repiten un tema que ya
     existe (en salida\\ o en la cola/subidos de instagram-uploader).
     Tú apruebas, quitas o cambias temas. Hasta que confirmes no se gasta nada más.
  2. Coste: se muestra el coste total estimado del lote y se espera tu «s».
     Tope: MAX_COSTE_LOTE (y MAX_COSTE_VIDEO por vídeo).
  3. Guiones: uno por tema, con fuentes. Luego los revisas uno a uno (con
     avisos de lo que pueda inducir a error) y decides cuáles se producen.
  4. Producción: voz + ilustraciones + montaje de cada guion aprobado, y copia
     de la carpeta (mp4 + txt + fuentes.txt) a la cola de instagram-uploader.
"""

import json
import re
import shutil
from datetime import datetime
from pathlib import Path

import config
import guion as mod_guion
import imagenes as mod_imagenes
import voz as mod_voz
from utils import (ErrorProyecto, CosteExcedido, Presupuesto, cabecera, paso, info, ok,
                   aviso, error, confirmar, leer_orden, fmt_eur, eur, contar_palabras,
                   normalizar, slug)

CARPETA_LOTES = "lotes"
# Estados de cada tema dentro del lote
PENDIENTE, GUION, APROBADO, DESCARTADO, HECHO = (
    "pendiente", "guion", "aprobado", "descartado", "hecho")
ERROR_GUION, ERROR_PRODUCCION = "error_guion", "error_produccion"


def _main():
    import main  # funciones del flujo de un vídeo (carpetas, producir...)
    return main


# --- Temas que ya existen (para no repetir) ----------------------------------------

VACIAS = {"sabias", "que", "los", "las", "del", "por", "para", "con", "una", "uno", "unos",
          "unas", "como", "coche", "coches", "auto", "autos", "este", "esta", "esto", "sus",
          "tiene", "tienen", "fue", "era", "son", "mas", "muy", "todo", "todos", "porque",
          "cuando", "donde", "hace", "historia", "curiosidad", "curiosidades", "dato"}


def _claves(texto):
    palabras = (normalizar(w) for w in (texto or "").split())
    return {w[:7] for w in palabras if len(w) >= 4 and w not in VACIAS}


def _solape(a, b):
    A, B = _claves(a), _claves(b)
    if not A or not B:
        return 0, 0.0
    comunes = len(A & B)
    return comunes, comunes / min(len(A), len(B))


def parecido(a, b):
    """True si dos títulos tratan casi seguro del mismo tema (se descarta solo)."""
    comunes, ratio = _solape(a, b)
    return comunes >= 1 and ratio >= 0.75


def similar(a, b):
    """True si se parecen algo (se avisa, pero decides tú)."""
    comunes, ratio = _solape(a, b)
    return comunes >= 1 and ratio >= 0.5


def repetido_con(titulo, existentes):
    return next((e for e in existentes if parecido(titulo, e)), None)


def similar_a(titulo, existentes):
    return next((e for e in existentes if similar(titulo, e)), None)


def _primera_linea(ruta):
    try:
        lineas = ruta.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    except OSError:
        return ""
    return lineas[0].strip() if lineas else ""


def _titulo_carpeta(d):
    """Título de un vídeo: el de trabajo\\guion.json o, si no hay, la 1.ª línea del .txt."""
    gj = d / "trabajo" / "guion.json"
    if gj.exists():
        try:
            return json.loads(gj.read_text(encoding="utf-8")).get("titulo", "")
        except ValueError:
            pass
    txt = d / f"{d.name}.txt"
    return _primera_linea(txt) if txt.exists() else ""


def temas_existentes(base):
    """Títulos ya hechos: salida\\, salida\\_subidos\\, lotes en curso y cola/subidos
    de Instagram."""
    temas = []
    if base.is_dir():
        carpetas = [d for d in base.iterdir()
                    if d.is_dir() and not d.name.startswith("_") and d.name != CARPETA_LOTES]
        subidos = base / "_subidos"          # lo ya publicado (cola.py lo mueve aquí)
        if subidos.is_dir():
            carpetas += [d for d in subidos.iterdir() if d.is_dir()]
        temas += [_titulo_carpeta(d) for d in carpetas]
        lotes = base / CARPETA_LOTES
        if lotes.is_dir():
            for f in lotes.glob("lote-*.json"):
                try:
                    datos = json.loads(f.read_text(encoding="utf-8"))
                except ValueError:
                    continue
                temas += [t.get("titulo", "") for t in datos.get("temas", [])
                          if t.get("estado") != DESCARTADO]
    cola = config.COLA_INSTAGRAM
    for carpeta in (cola, cola.parent / "subidos"):
        if carpeta.is_dir():
            for d in carpeta.iterdir():
                if d.is_dir():
                    for t in d.glob("*.txt"):
                        if t.name.lower() != "fuentes.txt":
                            temas.append(_primera_linea(t))
    return list(dict.fromkeys(t for t in temas if t))


# --- Aprendizajes (aprendizajes.md) y asunto del lote (--semilla-tema) -------------------

APRENDIZAJES_MAX = 3000          # caracteres como mucho (para no inflar el coste)


def leer_aprendizajes():
    """Texto de aprendizajes.md sin comentarios HTML, o "" si no existe o está vacío."""
    ruta = config.APRENDIZAJES
    if not ruta.exists():
        return ""
    try:
        texto = ruta.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        aviso(f"No se pudo leer {ruta.name} ({e}); se proponen temas sin él.")
        return ""
    texto = re.sub(r"<!--.*?-->", "", texto, flags=re.S).strip()
    if len(texto) > APRENDIZAJES_MAX:
        aviso(f"{ruta.name} es largo: solo se envían sus primeros {APRENDIZAJES_MAX} "
              "caracteres.")
        texto = texto[:APRENDIZAJES_MAX]
    return texto


def mostrar_contexto(semilla, aprendizajes):
    if semilla:
        info(f"Asunto del lote (--semilla-tema): «{semilla}»")
    if aprendizajes:
        n = sum(1 for x in aprendizajes.splitlines() if x.lstrip().startswith("-"))
        info(f"Aprendizajes: se usan las notas de {config.APRENDIZAJES.name} ({n} punto(s)) "
             "como contexto (hipótesis, no reglas).")
    else:
        info(f"Aprendizajes: no hay {config.APRENDIZAJES.name} (o está vacío): se proponen "
             "temas sin él.")


def pedir_propuestas(k, presupuesto, excluir, semilla=""):
    """Propuestas de temas del lote con aprendizajes.md y el asunto como contexto."""
    return mod_guion.proponer(k, presupuesto, excluir=excluir, lote=True,
                              aprendizajes=leer_aprendizajes(), semilla=semilla)


# --- Revisión automática de las propuestas -----------------------------------------

def problemas_idea(idea, existentes):
    p = []
    if idea.get("propio"):
        return p
    if not idea.get("fuente_url"):
        p.append("sin fuente")
    elif not idea.get("verificada"):
        p.append("la fuente no está entre las páginas consultadas")
    if idea.get("fuente_dudosa"):
        p.append("fuente poco fiable (red social, foro o blog)")
    gancho = (idea.get("gancho") or "").strip()
    if contar_palabras(gancho) > 9:
        p.append(f"gancho de {contar_palabras(gancho)} palabras (máx. 9)")
    if normalizar(gancho).startswith("sabiasque"):
        p.append("el gancho empieza por «¿Sabías que» (debe ser directo)")
    rep = repetido_con(idea.get("titulo", ""), existentes)
    if rep:
        p.append(f"repite un tema ya hecho: «{rep}»")
    else:
        idea["parecido_a"] = similar_a(idea.get("titulo", ""), existentes)
    return p


def clasificar(ideas, n, existentes):
    """Reparte en (lista propuesta, reservas, descartadas con motivo)."""
    lista, reservas, descartadas = [], [], []
    for idea in ideas:
        previos = existentes + [x.get("titulo", "") for x in lista + reservas]
        motivos = problemas_idea(idea, previos)
        if motivos:
            descartadas.append((idea, motivos))
        elif len(lista) < n:
            lista.append(idea)
        else:
            reservas.append(idea)
    return lista, reservas, descartadas


def mostrar_tema(etiqueta, idea):
    if idea.get("propio"):
        info(f"{etiqueta}. {idea['titulo']}   (tema tuyo: el dato y la fuente se "
             "buscarán al hacer el guion)")
        return
    info(f"{etiqueta}. {idea.get('titulo')}  [{idea.get('categoria', '')}]")
    info(f"      Gancho: {idea.get('gancho')}")
    info(f"      Dato:   {idea.get('resumen')}")
    info(f"      ✔ Fuente: {idea.get('fuente_nombre')} — {idea.get('fuente_url')}")
    if idea.get("parecido_a"):
        aviso(f"      Se parece a un tema ya hecho: «{idea['parecido_a']}». Quítalo si es el "
              "mismo.")


def mostrar_propuestas(lista, reservas, descartadas=()):
    print()
    info(f"TEMAS DEL LOTE ({len(lista)}):")
    for i, idea in enumerate(lista, 1):
        mostrar_tema(f"{i:>2}", idea)
    if reservas:
        print()
        info(f"RESERVAS ({len(reservas)}) — añádelas con «r 1», «r 2»...:")
        for i, idea in enumerate(reservas, 1):
            mostrar_tema(f"R{i}", idea)
    if descartadas:
        print()
        aviso(f"DESCARTADAS AUTOMÁTICAMENTE ({len(descartadas)}):")
        for idea, motivos in descartadas:
            info(f"   ✖ {idea.get('titulo')}: {'; '.join(motivos)}")


AYUDA = """\
     ok            aprobar la lista y seguir (muestra el coste antes de gastar)
     q 2,5         quitar los temas 2 y 5
     c 3 <tema>    cambiar el tema 3 por uno tuyo  (ej.: c 3 el origen del cinturón)
     a <tema>      añadir un tema tuyo
     r 1           pasar la reserva R1 a la lista
     m             pedir más propuestas a Claude (pregunta el coste antes)
     x             salir sin gastar nada más"""


def _numeros(texto, maximo):
    nums = []
    for x in texto.replace(" ", "").split(","):
        if x.isdigit() and 1 <= int(x) <= maximo:
            nums.append(int(x) - 1)
        elif x:
            aviso(f"«{x}» no es un número válido.")
    return sorted(set(nums), reverse=True)


def tema_propio(texto, existentes):
    rep = similar_a(texto, existentes)
    if rep:
        aviso(f"Ojo: «{texto}» se parece a un tema ya hecho: «{rep}». Se añade igualmente.")
    return {"titulo": texto.strip(), "propio": True}


def editar_lista(lista, reservas, descartadas, n, existentes, coste_de, pedir_mas=None):
    """
    Bucle de edición. 'coste_de(k)' devuelve el coste estimado (USD) de producir
    k vídeos más lo ya gastado. Devuelve la lista aprobada o None si se sale.
    """
    mostrar_propuestas(lista, reservas, descartadas)
    print()
    info("Órdenes:")
    print(AYUDA)
    while True:
        orden = leer_orden("Orden (ok / q / c / a / r / m / x, ? = ayuda): ")
        if orden is None or orden.lower() in ("x", "salir"):
            info("Lote cancelado. No se ha generado ningún guion.")
            return None
        o = orden.strip()
        cmd, _, resto = o.partition(" ")
        cmd = cmd.lower()
        if cmd in ("?", "ayuda", "h"):
            print(AYUDA)
            continue
        if cmd == "ok":
            if not lista:
                aviso("La lista está vacía.")
                continue
            total = coste_de(len(lista))
            if eur(total) > config.MAX_COSTE_LOTE + 1e-9:
                por_video = (coste_de(1) - coste_de(0)) or 1e-9
                caben = int((config.MAX_COSTE_LOTE / config.EUR_POR_USD - coste_de(0))
                            // por_video)
                tope = f"{config.MAX_COSTE_LOTE:.2f}".replace(".", ",")
                error(f"El lote costaría ~{fmt_eur(total)} y el tope MAX_COSTE_LOTE es "
                      f"{tope} €. Caben unos {max(caben, 0)} vídeos: "
                      "quita temas o sube el tope en el .env.")
                continue
            return lista
        if cmd == "q":
            for i in _numeros(resto, len(lista)):
                info(f"Quitado: {lista.pop(i).get('titulo')}")
        elif cmd == "c":
            num, _, texto = resto.strip().partition(" ")
            if not (num.isdigit() and 1 <= int(num) <= len(lista)) or not texto.strip():
                aviso("Uso: c 3 <tema nuevo>")
                continue
            viejo = lista[int(num) - 1].get("titulo")
            lista[int(num) - 1] = tema_propio(texto, existentes)
            info(f"Cambiado «{viejo}» por «{texto.strip()}».")
        elif cmd == "a":
            if not resto.strip():
                aviso("Uso: a <tema nuevo>")
                continue
            lista.append(tema_propio(resto, existentes))
        elif cmd == "r":
            for i in sorted(_numeros(resto.upper().replace("R", ""), len(reservas))):
                lista.append(reservas[i])
            reservas[:] = [r for r in reservas if r not in lista]
        elif cmd == "m":
            if not pedir_mas:
                aviso("En el modo prueba no se piden más propuestas.")
                continue
            nuevas = pedir_mas(existentes + [x.get("titulo", "") for x in
                                             lista + reservas + [d[0] for d in descartadas]])
            if nuevas:
                _, res2, desc2 = clasificar(nuevas, 0, existentes + [
                    x.get("titulo", "") for x in lista + reservas])
                reservas += res2
                descartadas += desc2
                mostrar_propuestas(lista, reservas, desc2)
                continue
        else:
            aviso("No entiendo esa orden. Escribe ? para ver la ayuda.")
            continue
        mostrar_propuestas(lista, reservas)


# --- Costes ---------------------------------------------------------------------------

def escenas_estimadas():
    return config.CORTO_ESCENAS_ESTIMADAS if config.FORMATO_CORTO else config.ESCENAS_ESTIMADAS


def coste_video_estimado():
    """USD estimados de un vídeo completo (guion + voz + imágenes)."""
    voz = 0.0 if config.AZURE_GRATIS else 900 * config.PRECIO_AZURE_MILLON / 1e6
    return (mod_guion.estimar_coste_guion() + voz
            + escenas_estimadas() * config.PRECIO_IMAGEN)


def mostrar_coste_lote(n, gastado_usd):
    por_video = coste_video_estimado()
    total = gastado_usd + n * por_video
    paso(2, "Coste estimado del lote")
    info(f"Propuestas de temas (ya gastado): {fmt_eur(gastado_usd)}")
    info(f"Por vídeo: guion ~{fmt_eur(mod_guion.estimar_coste_guion())} + voz "
         f"{'0 € (plan gratuito)' if config.AZURE_GRATIS else 'de pago'} + "
         f"{escenas_estimadas()} ilustraciones ~"
         f"{fmt_eur(escenas_estimadas() * config.PRECIO_IMAGEN)} = ~{fmt_eur(por_video)}")
    info(f"{n} vídeos × {fmt_eur(por_video)} = {fmt_eur(n * por_video)}")
    def e(x):
        return f"{x:.2f}".replace(".", ",")
    info(f"TOTAL ESTIMADO DEL LOTE: {fmt_eur(total)}  (tope MAX_COSTE_LOTE: "
         f"{e(config.MAX_COSTE_LOTE)} €; por vídeo MAX_COSTE_VIDEO: "
         f"{e(config.MAX_COSTE_VIDEO)} €)")
    if eur(por_video) > config.MAX_COSTE_VIDEO:
        raise CosteExcedido(f"Un vídeo costaría ~{fmt_eur(por_video)}, más que "
                            f"MAX_COSTE_VIDEO ({config.MAX_COSTE_VIDEO:.2f} €).")
    return total


# --- Archivo del lote ------------------------------------------------------------------

def guardar(lote, ruta):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(lote, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(ruta)


def tema_para_guion(idea):
    if idea.get("propio"):
        return idea["titulo"]
    return _main().tema_de_idea(idea)


# --- Flujo principal --------------------------------------------------------------------

def nuevo_lote(n, args, base):
    cabecera(f"Lote de {n} vídeos" + (" (con fotos reales, --fotos)"
                                      if config.FOTOS_REALES else "")
             + (" (formato corto, --corto)" if config.FORMATO_CORTO else ""))
    semilla = (getattr(args, "semilla_tema", None) or "").strip()
    existentes = temas_existentes(base)
    info(f"Temas ya hechos que se evitarán: {len(existentes)} "
         f"(salida\\, salida\\_subidos\\, lotes en curso y cola/subidos de Instagram).")
    mostrar_contexto(semilla, leer_aprendizajes())

    plote = Presupuesto(config.MAX_COSTE_LOTE, "MAX_COSTE_LOTE", "el lote")
    pedir = n + config.RESERVA_LOTE
    paso(1, "Propuestas de temas")
    estimado = mod_guion.estimar_coste_lote_propuestas(pedir)
    info(f"Coste estimado de buscar {pedir} temas con fuente ({n} + "
         f"{config.RESERVA_LOTE} de reserva): ~{fmt_eur(estimado)}")
    if not confirmar("¿Busco las propuestas?"):
        info("Cancelado. No se ha gastado nada.")
        return 1
    ideas = pedir_propuestas(pedir, plote, existentes, semilla)
    ok(f"{len(ideas)} propuestas. Coste: {fmt_eur(plote.gastado_usd)}")
    lista, reservas, descartadas = clasificar(ideas, n, existentes)
    if len(lista) < n:
        aviso(f"Solo {len(lista)} propuestas pasan la revisión. Puedes pedir más con «m» "
              "o añadir temas tuyos con «a».")

    def pedir_mas(excluir):
        k = max(3, n - len(lista))
        info(f"Pedir {k} propuestas más cuesta ~"
             f"{fmt_eur(mod_guion.estimar_coste_lote_propuestas(k))}.")
        if not confirmar("¿Las pido?"):
            return []
        nuevas = pedir_propuestas(k, plote, excluir, semilla)
        ok(f"{len(nuevas)} propuestas nuevas. Gastado en el lote: {plote.resumen()}")
        return nuevas

    aprobada = editar_lista(lista, reservas, descartadas, n, existentes,
                            lambda k: plote.gastado_usd + k * coste_video_estimado(),
                            pedir_mas)
    if not aprobada:
        return 1

    mostrar_coste_lote(len(aprobada), plote.gastado_usd)
    if not confirmar(f"¿Empiezo el lote de {len(aprobada)} vídeos con este coste estimado?"):
        info(f"Cancelado. Gastado solo en las propuestas: {fmt_eur(plote.gastado_usd)}.")
        return 1

    ahora = datetime.now()
    ruta = base / CARPETA_LOTES / f"lote-{ahora:%Y-%m-%d-%H%M}.json"
    lote = {"creado": ahora.isoformat(timespec="seconds"), "gastado_usd": plote.gastado_usd,
            "fotos": config.FOTOS_REALES,
            "corto": config.FORMATO_CORTO,
            "semilla_tema": semilla or None,
            "temas": [{**idea, "tema": tema_para_guion(idea), "estado": PENDIENTE,
                       "carpeta": None, "error": None} for idea in aprobada]}
    guardar(lote, ruta)
    info(f"Lote guardado en: {ruta}")
    return ejecutar(lote, ruta, base, plote, args, coste_confirmado=True)


def reanudar(ruta, args, base):
    ruta = ruta.expanduser().resolve()
    if not ruta.exists():
        error(f"No encuentro el archivo del lote: {ruta}")
        return 1
    lote = json.loads(ruta.read_text(encoding="utf-8"))
    cabecera(f"Reanudar lote ({ruta.name})")
    if lote.get("fotos") and not config.FOTOS_REALES:
        config.FOTOS_REALES = True        # el lote se creó con --fotos: se mantiene
        info("Este lote se creó con --fotos: se siguen buscando fotos reales.")
    if lote.get("corto") and not config.FORMATO_CORTO:
        config.FORMATO_CORTO = True       # el lote se creó con --corto: se mantiene
        info("Este lote se creó con --corto: los guiones que faltan serán cortos.")
    for t in lote["temas"]:
        if t["estado"] == ERROR_GUION:
            t["estado"] = PENDIENTE
        elif t["estado"] == ERROR_PRODUCCION:
            t["estado"] = APROBADO
    plote = Presupuesto(config.MAX_COSTE_LOTE, "MAX_COSTE_LOTE", "el lote")
    plote.gastado_usd = float(lote.get("gastado_usd") or 0)
    resumen_estados(lote)
    return ejecutar(lote, ruta, base, plote, args, coste_confirmado=False)


def ejecutar(lote, ruta, base, plote, args, coste_confirmado):
    try:
        pendientes = [t for t in lote["temas"] if t["estado"] == PENDIENTE]
        if pendientes and not coste_confirmado:
            mostrar_coste_lote(len(pendientes), plote.gastado_usd)
            if not confirmar(f"¿Genero los {len(pendientes)} guiones pendientes?"):
                return 1
            coste_confirmado = True
        fase_guiones(lote, ruta, base, plote)
        if args.solo_guion:
            print()
            ok("Modo --solo-guion: guiones generados, sin voz ni imágenes.")
            info(f"Para revisarlos y producir los vídeos: "
                 f"python main.py --reanudar-lote \"{ruta}\"")
            return 0
        fase_revision(lote, ruta)
        return fase_produccion(lote, ruta, plote, coste_confirmado)
    finally:
        lote["gastado_usd"] = plote.gastado_usd
        guardar(lote, ruta)
        resumen_final(lote, ruta, plote)


def fase_guiones(lote, ruta, base, plote):
    m = _main()
    pendientes = [t for t in lote["temas"] if t["estado"] == PENDIENTE]
    if not pendientes:
        return
    paso(3, f"Guiones ({len(pendientes)})")
    fallos_seguidos = 0
    for i, t in enumerate(pendientes, 1):
        info("")
        info(f"[{i}/{len(pendientes)}] {t['titulo']}")
        pv = Presupuesto(padre=plote)
        try:
            g = mod_guion.generar_guion(t["tema"], pv)
        except CosteExcedido:
            raise
        except ErrorProyecto as e:
            t["estado"], t["error"] = ERROR_GUION, str(e)
            lote["gastado_usd"] = plote.gastado_usd
            guardar(lote, ruta)
            aviso(f"No se pudo hacer el guion: {e}")
            fallos_seguidos += 1
            if fallos_seguidos >= 2:
                raise ErrorProyecto("Dos guiones seguidos han fallado: se para el lote. "
                                    "Revisa el error y sigue con --reanudar-lote.")
            continue
        fallos_seguidos = 0
        carpeta = m.crear_carpeta(base, g["titulo"])
        m.guardar_guion(g, carpeta)
        t.update(estado=GUION, carpeta=str(carpeta), titulo_video=g["titulo"], error=None)
        lote["gastado_usd"] = plote.gastado_usd
        guardar(lote, ruta)
        n_avisos = len(g.get("avisos") or [])
        ok(f"Guion listo: «{g['titulo']}» ({fmt_eur(g['coste_guion_usd'])}"
           + (f", {n_avisos} aviso(s) para revisar" if n_avisos else "") + ")")
    info(f"Gastado en el lote: {plote.resumen()}")


def _cargar_guion(t):
    archivo = Path(t["carpeta"]) / "trabajo" / "guion.json"
    g = json.loads(archivo.read_text(encoding="utf-8"))
    return mod_guion.validar_guion(g), archivo


def fase_revision(lote, ruta):
    por_revisar = [t for t in lote["temas"] if t["estado"] == GUION]
    if not por_revisar:
        return
    cabecera(f"Revisión de guiones ({len(por_revisar)})")
    info("Lee cada guion con sus fuentes. Los ⚠ marcan lo que puede inducir a error.")
    info("Si quieres corregir uno a mano, responde «p», edita su trabajo\\guion.json "
         "y vuelve con --reanudar-lote.")
    for i, t in enumerate(por_revisar, 1):
        g, archivo = _cargar_guion(t)
        print()
        info(f"══════ GUION {i}/{len(por_revisar)} ══════  ({archivo})")
        mod_guion.mostrar_guion(g)
        if any(c.get("verificada") is False for c in g.get("cifras") or []):
            error("Este guion tiene cifras con la fuente NO verificada. Recomendación: "
                  "descártalo (n) o corrígelo a mano (p).")
        r = leer_orden("¿Producir este vídeo? [s = sí / n = descartar / p = lo dejo "
                       "para después]: ")
        if r is None:
            aviso("Revisión interrumpida. Sigue luego con --reanudar-lote.")
            break
        r = r.lower()
        if r in ("s", "si", "sí"):
            t["estado"] = APROBADO
            # guarda el guion revalidado (hashtags limpios, avisos al día)
            archivo.write_text(json.dumps(g, ensure_ascii=False, indent=2), encoding="utf-8")
        elif r == "n":
            t["estado"] = DESCARTADO
            info("Descartado (el guion se queda guardado en su carpeta).")
        else:
            info("Se queda pendiente de revisión.")
        guardar(lote, ruta)


def fase_produccion(lote, ruta, plote, coste_confirmado):
    m = _main()
    aprobados = [t for t in lote["temas"] if t["estado"] == APROBADO]
    if not aprobados:
        info("No hay guiones aprobados para producir.")
        return 0
    paso(4, f"Producción de {len(aprobados)} vídeo(s)")
    guiones = [_cargar_guion(t)[0] for t in aprobados]
    estimado = sum(mod_voz.estimar_coste(g) + mod_imagenes.estimar_coste(g) for g in guiones)
    info(f"Voz + ilustraciones de {len(aprobados)} vídeo(s): ~{fmt_eur(estimado)}. "
         f"Ya gastado en el lote: {plote.resumen()}")
    plote.comprobar(estimado, "producción del lote")
    if not coste_confirmado and not confirmar("¿Produzco los vídeos con este coste?"):
        return 1

    for i, (t, g) in enumerate(zip(aprobados, guiones), 1):
        cabecera(f"Vídeo {i}/{len(aprobados)}: {g['titulo']}")
        carpeta = Path(t["carpeta"])
        pv = Presupuesto(padre=plote)
        pv.gastado_usd = float(g.get("coste_guion_usd") or 0)  # ya contado en el lote
        try:
            mp4 = m.producir(g, carpeta, pv, interactivo=False)
        except CosteExcedido:
            t["estado"], t["error"] = ERROR_PRODUCCION, "tope de coste"
            raise
        except ErrorProyecto as e:
            t["estado"], t["error"] = ERROR_PRODUCCION, str(e)
            error(f"Falló «{g['titulo']}»: {e}")
            info("Se para el lote aquí. Arregla el problema y sigue con: "
                 f"python main.py --reanudar-lote \"{ruta}\"")
            return 1
        if not mp4:
            t["estado"], t["error"] = ERROR_PRODUCCION, "no se generó el vídeo"
            return 1
        t["mp4"] = str(mp4)
        t["cola"] = copiar_a_cola(carpeta)
        t["estado"], t["error"] = HECHO, None
        lote["gastado_usd"] = plote.gastado_usd
        guardar(lote, ruta)
    return 0


def copiar_a_cola(carpeta):
    """Copia mp4 + txt + fuentes.txt (+ portada.jpg si existe) a la cola de instagram-uploader."""
    cola = config.COLA_INSTAGRAM
    destino = cola / carpeta.name
    if destino.exists() or (cola.parent / "subidos" / carpeta.name).exists():
        aviso(f"«{carpeta.name}» ya está en la cola o en subidos: no se copia otra vez.")
        return None
    mp4 = carpeta / f"{carpeta.name}.mp4"
    txt = carpeta / f"{carpeta.name}.txt"
    if not (mp4.exists() and txt.exists()):
        aviso(f"Falta el .mp4 o el .txt en {carpeta}: no se copia a la cola.")
        return None
    try:
        destino.mkdir(parents=True)
        for f in (mp4, txt, carpeta / "fuentes.txt", carpeta / "portada.jpg"):
            if f.exists():
                shutil.copy2(f, destino / f.name)
    except OSError as e:
        aviso(f"No se pudo copiar a la cola de Instagram ({e}). Cópiala a mano: {carpeta}")
        return None
    ok(f"Copiado a la cola de Instagram: {destino}")
    return str(destino)


# --- Resúmenes -------------------------------------------------------------------------

NOMBRES_ESTADO = {PENDIENTE: "sin guion", GUION: "guion por revisar", APROBADO: "aprobado",
                  DESCARTADO: "descartado", HECHO: "HECHO", ERROR_GUION: "error en el guion",
                  ERROR_PRODUCCION: "error al producir"}


def resumen_estados(lote):
    for i, t in enumerate(lote["temas"], 1):
        info(f"{i:>2}. [{NOMBRES_ESTADO.get(t['estado'], t['estado'])}] "
             f"{t.get('titulo_video') or t['titulo']}"
             + (f" — {t['error']}" if t.get("error") else ""))


def resumen_final(lote, ruta, plote):
    cabecera("Resumen del lote")
    resumen_estados(lote)
    hechos = sum(t["estado"] == HECHO for t in lote["temas"])
    print()
    info(f"Vídeos terminados: {hechos} de {len(lote['temas'])}")
    info(f"Gastado en el lote: {plote.resumen()}")
    info(f"Archivo del lote: {ruta}")
    if any(t["estado"] in (PENDIENTE, GUION, APROBADO, ERROR_GUION, ERROR_PRODUCCION)
           for t in lote["temas"]):
        info(f"Para continuar: python main.py --reanudar-lote \"{ruta}\"")
    if hechos:
        info(f"Cola de Instagram: {config.COLA_INSTAGRAM}")
        info("Para subirlos: cd ..\\instagram-uploader  y  python cola.py --curiosidades "
             "--tanda 6")


# --- Ensayo sin gastar (--lote N --dry-run) -----------------------------------------------

def ideas_ejemplo(n, existentes):
    nombres = ["frenos", "neumáticos", "motores", "faros", "volantes", "radiadores",
               "embragues", "parabrisas", "retrovisores", "baterías", "escapes", "bujías",
               "airbags", "cinturones", "asientos", "puertas", "techos", "maleteros",
               "claxon", "limpiaparabrisas", "llantas", "pedales", "espejos", "intermitentes",
               "depósitos", "chasis", "suspensiones", "turbos", "cajas", "diferenciales",
               "alternadores", "termostatos", "filtros"]
    ideas = [{"titulo": f"[EJEMPLO] Curiosidad ficticia sobre {nombres[i % len(nombres)]}",
              "categoria": "prueba",
              "gancho": "Este tema es solo de ejemplo.",
              "resumen": "Dato inventado para el ensayo: NO es contenido real.",
              "fuente_nombre": "ejemplo", "fuente_url": "https://example.com",
              "verificada": True, "fuente_dudosa": False} for i in range(n)]
    ideas.append({"titulo": "[EJEMPLO] Gancho demasiado largo",
                  "gancho": "Este gancho de ejemplo tiene muchas más palabras de las "
                            "permitidas.", "resumen": "-", "fuente_url": "https://example.com",
                  "verificada": True})
    ideas.append({"titulo": "[EJEMPLO] Gancho con ¿Sabías que",
                  "gancho": "¿Sabías que este gancho ya no vale?", "resumen": "-",
                  "fuente_url": "https://example.com", "verificada": True})
    ideas.append({"titulo": "[EJEMPLO] Fuente sin verificar",
                  "gancho": "Esta fuente de ejemplo no se consultó.", "resumen": "-",
                  "fuente_url": "https://example.org/no-consultada", "verificada": False})
    if existentes:
        ideas.append({"titulo": existentes[0], "gancho": "Este tema de ejemplo ya existe.",
                      "resumen": "-", "fuente_url": "https://example.com", "verificada": True})
    return ideas


def dry_run_lote(n, base, semilla=""):
    m = _main()
    cabecera(f"LOTE de {n} — MODO PRUEBA (--dry-run): no se llama a ningún servicio de pago")
    existentes = temas_existentes(base)
    info(f"Temas ya hechos que se evitarían: {len(existentes)}")
    for t in existentes[:10]:
        info(f"   - {t}")
    mostrar_contexto((semilla or "").strip(), leer_aprendizajes())
    for p in config.problemas():
        aviso(f"Para el uso real: {p}")
    info(f"Cola de Instagram: {config.COLA_INSTAGRAM}")
    pedir = n + config.RESERVA_LOTE
    paso(1, "Propuestas (de EJEMPLO, no son temas reales)")
    info(f"En el uso real, buscar {pedir} temas costaría ~"
         f"{fmt_eur(mod_guion.estimar_coste_lote_propuestas(pedir))}")
    lista, reservas, descartadas = clasificar(ideas_ejemplo(pedir, existentes), n, existentes)
    aprobada = editar_lista(lista, reservas, descartadas, n, existentes,
                            lambda k: k * coste_video_estimado())
    if not aprobada:
        return 0
    mostrar_coste_lote(len(aprobada), 0.0)
    if not confirmar("¿Sigo con el ensayo (vídeos locales de prueba, sin coste)?"):
        return 0

    if not config.ffmpeg_disponible():
        error("No se encuentra ffmpeg.")
        return 1
    carpeta_prueba = base / "_prueba-lote"
    for i, idea in enumerate(aprobada, 1):
        g = mod_guion.guion_ejemplo()
        g["titulo"] = idea["titulo"]
        g["hashtags_propuestos"] = ["#seguridadvial", "#viral", "#ferrari", "#mecanica"]
        mod_guion.validar_guion(g)
        cabecera(f"Ensayo {i}/{len(aprobada)}: {g['titulo']}")
        mod_guion.mostrar_guion(g)
        r = leer_orden("¿Producir este vídeo de prueba? [s/n]: ")
        if not r or r.lower() not in ("s", "si", "sí"):
            info("Saltado.")
            continue
        carpeta = carpeta_prueba / slug(g["titulo"])
        trabajo = carpeta / "trabajo"
        trabajo.mkdir(parents=True, exist_ok=True)
        tiempos = mod_voz.tiempos_simulados(g)
        imgs = mod_imagenes.imagenes_de_prueba(g, trabajo)
        nombre = carpeta.name
        mp4, total = __import__("montaje").montar(
            g, tiempos, imgs, None, carpeta / f"{nombre}.mp4", trabajo, audio_silencio=True)
        m.escribir_txt_y_fuentes(g, carpeta, nombre)
        ok(f"Vídeo de prueba: {mp4} ({total:.1f} s)")
        info(f"En el uso real se copiaría a: {config.COLA_INSTAGRAM / nombre}  "
             "(en el ensayo NO se copia, para que no se suba un vídeo de prueba)")
    print()
    ok("Ensayo del lote terminado. No se ha llamado a ningún servicio de pago.")
    return 0
