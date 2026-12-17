"""
main.py — Generador de vídeos verticales de curiosidades del motor.

Uso:
    python main.py --tema "por qué los coches tienen fusibles"
    python main.py --sorprendeme          # 5 curiosidades con fuente; eliges una
    python main.py --ideas                # 20 ideas con fuente; eliges cuáles
    python main.py --tema "..." --solo-guion   # solo el guion (para revisarlo)
    python main.py --guion salida\\2026-11-13-mi-video   # continuar desde un guion guardado
    python main.py --dry-run              # prueba SIN gastar: costes + vídeo de prueba local
    python main.py --lote 15              # 15 temas -> los apruebas -> 15 vídeos
    python main.py --lote 2 --dry-run     # ensayo del lote SIN gastar
    python main.py --reanudar-lote salida\lotes\lote-2026-11-13-1830.json
    python main.py --lote 5 --semilla-tema "récords de velocidad"   # lote sobre un asunto
    python main.py ... --salida D:\\videos
    python main.py --tema "..." --fotos   # fotos reales de Wikimedia Commons en 2-3 escenas
    python main.py --lote 5 --fotos       # lo mismo para todo el lote
    python main.py --tema "..." --corto   # experimento: Reel de 30-35 s (4-5 escenas)

Antes de cada gasto se muestra el coste estimado y se pide confirmación.
El tope por vídeo es MAX_COSTE_VIDEO (en euros) en el .env.
"""

import argparse
import json
import sys
from datetime import date
from pathlib import Path

import config
import estilos
import guion as mod_guion
import imagenes as mod_imagenes
import montaje as mod_montaje
import voz as mod_voz
from utils import (ErrorProyecto, CosteExcedido, Presupuesto, cabecera, paso, info,
                   ok, aviso, error, confirmar, preguntar, fmt_eur, slug)


# --- Carpetas y archivos de salida ---------------------------------------------------

def crear_carpeta(base, titulo):
    nombre = f"{date.today().isoformat()}-{slug(titulo)}"
    carpeta, n = base / nombre, 2
    while carpeta.exists():
        carpeta, n = base / f"{nombre}-{n}", n + 1
    (carpeta / "trabajo").mkdir(parents=True)
    return carpeta


def guardar_guion(g, carpeta):
    (carpeta / "trabajo" / "guion.json").write_text(
        json.dumps(g, ensure_ascii=False, indent=2), encoding="utf-8")


def escribir_txt_y_fuentes(g, carpeta, nombre):
    hashtags = " ".join(g.get("hashtags") or [])
    # Créditos de las fotos reales (desde la línea 3), regenerados desde trabajo/fotos.json:
    # así un re-montaje con --guion no los pierde. Sin fotos.json, el .txt es como siempre.
    fotos = mod_imagenes.creditos_fotos(carpeta / "trabajo")
    creditos = "".join(f"{x}\n" for x in mod_imagenes.lineas_credito(fotos))
    (carpeta / f"{nombre}.txt").write_text(f"{g['titulo']}\n{hashtags}\n{creditos}",
                                           encoding="utf-8")
    lineas = [f"FUENTES — {g['titulo']}", f"Tema: {g.get('tema', '')}", "",
              "CIFRAS QUE APARECEN EN EL VÍDEO:"]
    for c in g.get("cifras") or []:
        verif = "sí" if c.get("verificada", True) else "NO (revisar)"
        periodo = f" [datos de {c['periodo']}]" if c.get("periodo") else ""
        lineas += [f"- {c.get('texto_pantalla')} (escena {c.get('escena')}): "
                   f"{c.get('dato')}{periodo}",
                   f"  Fuente: {c.get('fuente_nombre')} — {c.get('fuente_url')}",
                   f"  Consultada en la búsqueda: {verif}"]
    if g.get("afirmaciones"):
        lineas += ["", "AFIRMACIONES CON FECHA (norma, regla, récord...):"]
        for a in g["afirmaciones"]:
            lineas += [f"- Escena {a.get('escena')} ({a.get('anio')}): {a.get('texto')}",
                       f"  Cita: «{a.get('cita')}» — {a.get('fuente_url')}"]
    lineas += ["", "OTRAS FUENTES:"]
    for f in g.get("fuentes") or []:
        lineas.append(f"- {f.get('nombre')}: {f.get('url')} — {f.get('respalda', '')}")
    if not fotos:
        lineas += ["", "Ilustraciones generadas por IA (FLUX schnell, sin fotos reales). Voz "
                       f"generada por IA (Azure, {config.AZURE_VOZ})."]
    else:
        lineas += ["", "Resto de ilustraciones generadas por IA (FLUX schnell). Voz generada "
                       f"por IA (Azure, {config.AZURE_VOZ}).", "",
                   "FOTOS REALES (Wikimedia Commons):"]
        for f in fotos:
            lic = f"{f['licencia']} ({f['licencia_url']})" if f.get("licencia_url") \
                else f["licencia"]
            lineas += [f"- Escena {f['escena']}: {f['archivo']}",
                       f"  Autor: {f['autor']} — Licencia: {lic}", f"  {f['url']}",
                       "  Encuadrada en formato vertical 9:16 (fondo desenfocado) para el vídeo."]
    (carpeta / "fuentes.txt").write_text("\n".join(lineas) + "\n", encoding="utf-8")


def faltan(necesita):
    p = config.problemas(necesita)
    for x in p:
        error(x)
    if p:
        info("Rellena el .env (mira el README.md). No se ha gastado nada.")
    return bool(p)


# --- Costes ----------------------------------------------------------------------------

def mostrar_coste_produccion(g, presupuesto, trabajo=None):
    """Solo cuenta lo que hay que generar: la voz y las imágenes ya hechas se reutilizan."""
    voz_hecha = bool(trabajo and mod_voz.voz_reutilizable(g, trabajo))
    con_info = mod_imagenes.escenas_con_infografia(g)    # no piden imagen
    faltan = [i for i in range(len(g["escenas"]))
              if i not in con_info
              and not (trabajo and (trabajo / f"img_{i + 1:02d}.jpg").exists()
                       and (trabajo / f"img_{i + 1:02d}.jpg").stat().st_size > 0)]
    c_voz = 0.0 if voz_hecha else mod_voz.estimar_coste(g)
    c_img = len(faltan) * config.PRECIO_IMAGEN
    if voz_hecha:
        info("Voz: ya existe para este mismo texto, se reutiliza: 0,00 €")
    else:
        info(f"Voz (Azure, {mod_voz.contar_caracteres(g)} caracteres): {fmt_eur(c_voz)}"
             + ("  (plan gratuito F0)" if config.AZURE_GRATIS else ""))
    reutilizadas = len(g["escenas"]) - len(faltan) - len(con_info)
    info(f"Ilustraciones: {len(faltan)} nuevas × FLUX schnell = {fmt_eur(c_img)}"
         + (f"  ({reutilizadas} ya existen y se reutilizan)" if reutilizadas else "")
         + (f"  ({len(con_info)} con infografía, sin imagen)" if con_info else ""))
    con_foto = [i for i in faltan if g["escenas"][i].get("foto_busqueda")]
    if config.FOTOS_REALES and con_foto:
        info(f"Fotos reales: {len(con_foto)} escena(s) buscarán foto en Wikimedia Commons "
             "(gratis); si no aparece, van con ilustración. El coste cuenta el peor caso.")
    info(f"Ya gastado en este vídeo (guion): {fmt_eur(presupuesto.gastado_usd)}")
    total = presupuesto.gastado_usd + c_voz + c_img
    tope = f"{config.MAX_COSTE_VIDEO:.2f}".replace(".", ",")
    info(f"TOTAL ESTIMADO DEL VÍDEO: {fmt_eur(total)}  (tope MAX_COSTE_VIDEO: {tope} €)")
    return c_voz + c_img


# --- Flujo de un vídeo -------------------------------------------------------------------

def hacer_guion(tema, base, presupuesto):
    """Genera, muestra y guarda el guion. Devuelve (guion, carpeta) o (None, None)."""
    paso(1, f"Guion: {tema}")
    estimado = mod_guion.estimar_coste_guion()
    info(f"Coste estimado del guion (Claude {config.MODELO_GUION} + hasta "
         f"{config.BUSQUEDAS_GUION} búsquedas web): ~{fmt_eur(estimado)}")
    if not confirmar("¿Genero el guion?"):
        info("Cancelado. No se ha gastado nada.")
        return None, None
    g = mod_guion.generar_guion(tema, presupuesto)
    carpeta = crear_carpeta(base, g["titulo"])
    guardar_guion(g, carpeta)
    ok(f"Guion generado. Coste real: {fmt_eur(g['coste_guion_usd'])}")
    mod_guion.mostrar_guion(g)
    info(f"Guardado en: {carpeta / 'trabajo' / 'guion.json'}")
    return g, carpeta


def _limites_duracion(g):
    """(mín, máx) de duración del vídeo según su formato (normal 45-60 s, corto 28-38 s).
    Si el guion.py cargado es de antes de --corto (p. ej. un lote que ya estaba en marcha
    cuando se actualizó el código), usa los límites normales en vez de fallar."""
    if hasattr(mod_guion, "limites"):
        return tuple(mod_guion.limites(g)[3:5])
    return config.DURACION_MIN, config.DURACION_MAX


def producir(g, carpeta, presupuesto, interactivo=True):
    """
    Voz + imágenes + montaje, con confirmación previa del coste.
    interactivo=False (lotes): no pregunta, porque el coste del lote ya se confirmó.
    """
    trabajo = carpeta / "trabajo"
    paso(2, "Coste estimado de la voz y las ilustraciones")
    estimado = mostrar_coste_produccion(g, presupuesto, trabajo)
    presupuesto.comprobar(estimado, "voz e ilustraciones")
    if interactivo and not confirmar("¿Genero la voz y las ilustraciones con este coste?"):
        info(f"Cancelado. El guion queda guardado; continúa luego con: "
             f"python main.py --guion \"{carpeta}\"")
        return None

    # Longitud: se comprueba ANTES de gastar en la voz
    largo = mod_guion.problemas_longitud(g)
    if largo:
        print()
        for x in largo:
            aviso(x)
        if interactivo:
            info(f"Puedes acortarlo en {trabajo / 'guion.json'} y continuar con: "
                 f"python main.py --guion \"{carpeta}\"")
            if not confirmar("¿Genero la voz igualmente con esta longitud?"):
                info("Parado antes de la voz. No se ha gastado nada más.")
                return None
        else:
            aviso("Lo aprobaste en la revisión del lote: se sigue con esta longitud.")

    paso(3, "Voz en off (Azure Speech)")
    info(f"Velocidad {config.AZURE_VELOCIDAD}, pausa tras el gancho {config.PAUSA_GANCHO_MS} ms "
         f"y entre escenas {config.PAUSA_ESCENAS_MS} ms. Duración estimada: "
         f"{mod_voz.estimar_duracion(g):.0f} s")
    wav, tiempos = mod_voz.generar_voz(g, trabajo, presupuesto)
    ok(f"Voz lista: {tiempos['duracion']:.1f} s")
    dur = tiempos["duracion"] + config.COLA_FINAL
    fin_gancho = max((p["fin"] for p in tiempos["palabras"] if p["escena"] == 0), default=0)
    if fin_gancho > 4.0:
        aviso(f"El gancho dura {fin_gancho:.1f} s (objetivo: 4 s o menos).")
    d_min, d_max = _limites_duracion(g)               # normal 45-60 s; corto 28-38 s
    if not d_min <= dur <= d_max:
        aviso(f"El vídeo duraría {dur:.1f} s (objetivo {d_min}-{d_max} s).")
        if interactivo and not confirmar("¿Sigo igualmente con las ilustraciones?"):
            info("Parado antes de las imágenes. Ajusta el guion en trabajo/guion.json "
                 "y continúa con --guion.")
            return None

    paso(4, "Ilustraciones (FLUX schnell en fal.ai)")
    if config.FOTOS_REALES and any(e.get("foto_busqueda") for e in g["escenas"]):
        n_fotos = mod_imagenes.poner_fotos(g, trabajo)
        info(f"Fotos reales en este vídeo: {n_fotos}. El resto, ilustraciones de IA.")
    imgs = mod_imagenes.generar_imagenes(g, trabajo, presupuesto)
    ok(f"{len(imgs)} ilustraciones listas.")

    paso(5, "Montaje (ffmpeg)")
    nombre = carpeta.name
    mp4, total = mod_montaje.montar(g, tiempos, imgs, wav, carpeta / f"{nombre}.mp4", trabajo)
    escribir_txt_y_fuentes(g, carpeta, nombre)
    try:  # portada.jpg con el gancho (0,00 €); si falla, se avisa y se sigue
        import portada as mod_portada
        mod_portada.generar_portada(g, carpeta)
    except Exception as e:  # noqa: BLE001 — la portada nunca debe parar el vídeo
        aviso(f"No se pudo crear la portada ({e}). El vídeo está bien; se publicará sin ella.")
    (trabajo / "costes.json").write_text(json.dumps(
        {"total_usd": round(presupuesto.gastado_usd, 5),
         "detalle": presupuesto.detalle}, ensure_ascii=False, indent=1), encoding="utf-8")
    print()
    ok(f"Vídeo terminado ({total:.1f} s): {mp4}")
    ok(f"Coste total del vídeo: {presupuesto.resumen()}")
    info(f"Texto para publicar: {carpeta / (nombre + '.txt')}")
    info(f"Fuentes: {carpeta / 'fuentes.txt'}")
    return mp4


def flujo_tema(tema, args, base):
    presupuesto = Presupuesto()
    g, carpeta = hacer_guion(tema, base, presupuesto)
    if not g:
        return 1
    if args.solo_guion:
        print()
        ok("Modo --solo-guion: no se genera voz ni imágenes.")
        info(f"Para producir el vídeo con este guion: python main.py --guion \"{carpeta}\"")
        return 0
    if not confirmar("¿Das el guion por bueno (datos y fuentes revisados)?"):
        info(f"Guion guardado sin producir. Puedes editar {carpeta / 'trabajo' / 'guion.json'} "
             f"y continuar con: python main.py --guion \"{carpeta}\"")
        return 0
    return 0 if producir(g, carpeta, presupuesto) else 1


def flujo_guion_guardado(ruta, args):
    ruta = Path(ruta).expanduser().resolve()
    archivo = ruta if ruta.suffix == ".json" else ruta / "trabajo" / "guion.json"
    if not archivo.exists():
        error(f"No encuentro el guion: {archivo}")
        return 1
    g = json.loads(archivo.read_text(encoding="utf-8"))
    mod_guion.validar_guion(g)  # vuelve a comprobar por si lo has editado a mano
    carpeta = archivo.parent.parent
    cabecera(f"Continuar desde guion guardado")
    mod_guion.mostrar_guion(g)
    if args.solo_guion:
        return 0
    if not confirmar("¿Das el guion por bueno (datos y fuentes revisados)?"):
        return 0
    presupuesto = Presupuesto()
    presupuesto.gastado_usd = float(g.get("coste_guion_usd") or 0)
    return 0 if producir(g, carpeta, presupuesto) else 1


# --- Elegir tema ------------------------------------------------------------------------

def mostrar_ideas(ideas):
    for i, idea in enumerate(ideas, 1):
        marca = "✔" if idea.get("verificada") else "✖ fuente no consultada"
        print()
        info(f"{i:>2}. {idea.get('titulo')}")
        info(f"    {idea.get('gancho')}")
        info(f"    {idea.get('resumen')}")
        info(f"    {marca} {idea.get('fuente_nombre')}: {idea.get('fuente_url')}")


def tema_de_idea(idea):
    return (f"{idea.get('titulo')}. {idea.get('resumen')} "
            f"(fuente de partida: {idea.get('fuente_url')})")


def flujo_propuestas(n, args, base):
    cabecera("Modo sorpréndeme" if n == 5 else "Modo ideas")
    estimado = mod_guion.estimar_coste_propuestas(n)
    info(f"Coste estimado de buscar {n} curiosidades con fuente: ~{fmt_eur(estimado)}")
    if not confirmar("¿Busco las propuestas?"):
        info("Cancelado. No se ha gastado nada.")
        return 1
    presupuesto = Presupuesto()
    ideas = mod_guion.proponer(n, presupuesto)
    ok(f"{len(ideas)} propuestas. Coste: {fmt_eur(presupuesto.gastado_usd)}")
    mostrar_ideas(ideas)
    if not ideas:
        return 1

    base.mkdir(parents=True, exist_ok=True)
    archivo = base / f"ideas-{date.today().isoformat()}.txt"
    with archivo.open("a", encoding="utf-8") as f:
        for idea in ideas:
            f.write(f"- {idea.get('titulo')} | {idea.get('gancho')} | {idea.get('resumen')} | "
                    f"{idea.get('fuente_url')}\n")
    info(f"Propuestas guardadas en: {archivo}")

    if n == 5:
        r = preguntar("Elige una (1-5) o deja vacío para salir: ")
        elegidas = [r] if r else []
    else:
        r = preguntar("Escribe los números que quieres convertir en vídeo, separados por "
                      "comas (vacío para salir): ")
        elegidas = [x.strip() for x in r.split(",") if x.strip()]
    indices = []
    for x in elegidas:
        if x.isdigit() and 1 <= int(x) <= len(ideas):
            indices.append(int(x) - 1)
        else:
            aviso(f"«{x}» no es un número válido; se ignora.")
    resultado = 0
    for i in indices:
        resultado |= flujo_tema(tema_de_idea(ideas[i]), args, base)
    return resultado


# --- Dry-run -------------------------------------------------------------------------------

def dry_run(args, base):
    cabecera("MODO PRUEBA (--dry-run): no se llama a ningún servicio de pago")
    if args.guion:
        ruta = Path(args.guion).expanduser().resolve()
        archivo = ruta if ruta.suffix == ".json" else ruta / "trabajo" / "guion.json"
        g = mod_guion.validar_guion(json.loads(archivo.read_text(encoding="utf-8")))
        info(f"Usando el guion guardado: {archivo}")
    else:
        g = mod_guion.guion_ejemplo()
        info("Usando un guion de EJEMPLO (no es contenido real).")
        if getattr(config, "FORMATO_CORTO", False):
            g["formato"] = "corto"
            info("Con --corto: se comprueba con los límites del formato corto (75-90 "
                 "palabras, 28-38 s); el ejemplo es de formato normal, así que avisará.")
            mod_guion.validar_guion(g)

    paso(1, "Configuración")
    for p in config.problemas():
        aviso(f"Para el uso real: {p}")
    if not config.problemas():
        ok("El .env tiene todas las claves (no se han usado).")
    info(f"ffmpeg: {'encontrado' if config.ffmpeg_disponible() else 'NO encontrado'}")
    info(f"Guion: {config.MODELO_GUION} · Voz: {config.AZURE_VOZ} ({config.AZURE_VELOCIDAD}) "
         f"· Imágenes: {config.FAL_MODELO}")
    estilo = mod_imagenes.estilo_actual()
    info(f"Estilo de las ilustraciones: {estilo['descripcion']}")
    info("Prompt de la imagen 1 (lo que se enviaría a FLUX):")
    for i, e in enumerate(g["escenas"], 1):
        pr = mod_imagenes.prompt_imagen(e, g.get("semilla") or 0)
        if i == 1:
            info("   " + pr)
        if len(pr.split()) > estilos.PALABRAS_MAX_PROMPT:
            aviso(f"El prompt de la imagen {i} tiene {len(pr.split())} palabras: FLUX schnell "
                  "puede ignorar el final. Acorta su descripción.")

    paso(2, "Coste estimado de un vídeo real")
    if args.sorprendeme or args.ideas:
        n = 5 if args.sorprendeme else 20
        info(f"Buscar {n} propuestas: ~{fmt_eur(mod_guion.estimar_coste_propuestas(n))}")
    p = Presupuesto()
    if args.guion:
        # Con --guion el guion ya está hecho: solo cuesta lo que falte por generar
        trabajo = archivo.parent
        info("Guion: ya existe, se reutiliza: 0,00 €")
        total = mostrar_coste_produccion(g, p, trabajo)
        info(f"Coste de regenerar este vídeo con --guion: {fmt_eur(total)}")
    else:
        p.gastado_usd = mod_guion.estimar_coste_guion()
        info(f"Guion (estimado, máx. {config.BUSQUEDAS_GUION} búsquedas): "
             f"~{fmt_eur(p.gastado_usd)}")
        mostrar_coste_produccion(g, p)

    paso(3, "Guion")
    mod_guion.mostrar_guion(g)
    if args.solo_guion:
        print()
        ok("Dry-run terminado (solo guion). No se ha gastado nada.")
        return 0

    paso(4, "Vídeo de prueba local (imágenes de relleno, sin voz, tiempos simulados "
            "a la velocidad configurada)")
    if not config.ffmpeg_disponible():
        error("No se encuentra ffmpeg: instálalo con winget install Gyan.FFmpeg")
        return 1
    carpeta = base / "_prueba-dry-run"
    trabajo = carpeta / "trabajo"
    trabajo.mkdir(parents=True, exist_ok=True)
    tiempos = mod_voz.tiempos_simulados(g)
    imgs = mod_imagenes.imagenes_de_prueba(g, trabajo)
    mp4, total = mod_montaje.montar(g, tiempos, imgs, None, carpeta / "prueba.mp4",
                                    trabajo, audio_silencio=True)
    escribir_txt_y_fuentes(g, carpeta, "prueba")
    print()
    ok(f"Vídeo de prueba: {mp4} ({total:.1f} s)")
    ok("Dry-run terminado. No se ha llamado a ningún servicio de pago.")
    return 0


# --- Línea de comandos ---------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description="Vídeos verticales de curiosidades del motor.")
    modo = ap.add_mutually_exclusive_group()
    modo.add_argument("--tema", help="tema concreto del vídeo")
    modo.add_argument("--sorprendeme", action="store_true",
                      help="propone 5 curiosidades con fuente y eliges una")
    modo.add_argument("--ideas", action="store_true",
                      help="propone 20 ideas con fuente y eliges cuáles convertir")
    modo.add_argument("--guion", help="continúa desde un guion guardado (carpeta o guion.json)")
    modo.add_argument("--lote", type=int, metavar="N",
                      help="propone N temas, los apruebas y produce todos los vídeos")
    modo.add_argument("--reanudar-lote", metavar="ARCHIVO",
                      help="continúa un lote a medias (salida\lotes\lote-....json)")
    ap.add_argument("--solo-guion", action="store_true",
                    help="genera y muestra solo el guion (sin voz ni imágenes)")
    ap.add_argument("--dry-run", action="store_true",
                    help="prueba sin gastar: costes estimados y vídeo de prueba local")
    ap.add_argument("--salida", type=Path, default=config.SALIDA_DIR,
                    help="carpeta de salida (una subcarpeta por vídeo)")
    ap.add_argument("--sin-infografias", action="store_true",
                    help="el guionista no propone infografías (también con --lote)")
    ap.add_argument("--fotos", action="store_true",
                    help="fotos reales de Wikimedia Commons (CC0, dominio público o CC BY) "
                         "en 2-3 escenas, con créditos (también con --lote)")
    ap.add_argument("--corto", action="store_true",
                    help="experimento: Reel de 30-35 s (75-90 palabras, 4-5 escenas, 1-2 "
                         "datos clave); también con --lote")
    ap.add_argument("--semilla-tema", metavar="TEXTO",
                    help="con --lote: pide temas sobre un asunto concreto "
                         "(p. ej. \"récords de velocidad\")")
    args = ap.parse_args()
    if args.semilla_tema is not None:
        args.semilla_tema = " ".join(args.semilla_tema.split())
        if args.lote is None:
            ap.error("--semilla-tema solo funciona con --lote N")
        if not 3 <= len(args.semilla_tema) <= 120:
            ap.error("--semilla-tema debe tener entre 3 y 120 caracteres")
    if args.sin_infografias:
        config.INFOGRAFIAS_AUTO = False
    if args.fotos:
        config.FOTOS_REALES = True
    if args.corto:
        config.FORMATO_CORTO = True
    base = args.salida.expanduser().resolve()

    try:
        if args.lote is not None or args.reanudar_lote:
            import lote as mod_lote
            if args.lote is not None and not 1 <= args.lote <= 30:
                ap.error("--lote debe estar entre 1 y 30")
            if args.dry_run:
                return mod_lote.dry_run_lote(args.lote or 2, base, args.semilla_tema)
            necesita = ("guion",) if args.solo_guion else ("guion", "voz", "imagenes")
            if faltan(necesita):
                return 1
            if args.reanudar_lote:
                return mod_lote.reanudar(Path(args.reanudar_lote), args, base)
            return mod_lote.nuevo_lote(args.lote, args, base)
        if args.dry_run:
            return dry_run(args, base)
        if args.guion:
            if not args.solo_guion and faltan(("voz", "imagenes")):
                return 1
            return flujo_guion_guardado(args.guion, args)
        necesita = ("guion",) if args.solo_guion else ("guion", "voz", "imagenes")
        if not (args.tema or args.sorprendeme or args.ideas):
            ap.print_help()
            return 0
        if faltan(necesita):
            return 1
        if args.tema:
            cabecera("Nuevo vídeo")
            return flujo_tema(args.tema, args, base)
        return flujo_propuestas(5 if args.sorprendeme else 20, args, base)
    except CosteExcedido as e:
        error(str(e))
        return 2
    except ErrorProyecto as e:
        error(str(e))
        return 1
    except KeyboardInterrupt:
        print()
        aviso("Cancelado por el usuario.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
