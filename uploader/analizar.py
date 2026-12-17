"""
analizar.py — Estadísticas de tus Reels publicados (SOLO LECTURA: no publica, no borra
y no mueve nada).

    python analizar.py --listar-reels     # tus Reels con fecha y enlace
    python analizar.py --stats            # métricas de los Reels de los últimos 14 días
    python analizar.py --stats --dias 30  # otro periodo

Con --stats:
  - Guarda una fila por Reel y por día de consulta en estadisticas\\historial.csv
    (si consultas dos veces el mismo día se actualiza la fila de ese día; los días
    anteriores no se tocan).
  - Muestra un informe corto: tabla ordenada por tiempo medio de visualización y tres
    conclusiones prudentes (con pocos datos son hipótesis, no verdades).
  - Relaciona cada Reel con su carpeta en generator\\salida\\ (o
    salida\\_subidos\\) para saber el tipo de gancho y si tenía foto real, infografía
    o ilustraciones de IA.

El token y el id de la cuenta se leen del .env (config.py) solo para las consultas:
nunca se imprimen ni se guardan. Permiso necesario: instagram_manage_insights.
"""

import argparse
import csv
import json
import re
import subprocess
import sys
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

import config
from uploader import _peticion
from utils import InstagramError, cabecera, info, ok, aviso, error, aviso_caducidad_token

CARPETA_STATS = config.BASE_DIR / "estadisticas"
HISTORIAL = CARPETA_STATS / "historial.csv"
SALIDA_POR_DEFECTO = Path(__file__).resolve().parent.parent / "generator" / "salida"

METRICAS = ["views", "reach", "ig_reels_avg_watch_time", "likes", "comments", "shares",
            "saved", "total_interactions", "ig_reels_video_view_total_time", "reels_skip_rate"]
COLUMNAS = ["fecha_consulta", "id", "titulo", "fecha_publicacion", "vistas", "alcance",
            "tiempo_medio_s", "likes", "comentarios", "compartidos", "guardados",
            "interacciones", "tiempo_total_s", "tasa_salto_pct", "duracion_s", "formato",
            "tipo_gancho", "gancho", "visual", "carpeta", "enlace"]
SIN_DATO = "sin dato"
NUMEROS = {"uno", "una", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho", "nueve",
           "diez", "cien", "mil", "doble", "triple", "mitad", "millon", "millones"}


# --- Utilidades ------------------------------------------------------------------------

def norm(texto):
    t = unicodedata.normalize("NFKD", str(texto).lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9 ]", " ", t).split()


def titulo_de(caption):
    """Primera línea del pie, sin hashtags."""
    linea = (caption or "").strip().splitlines()[0] if (caption or "").strip() else ""
    return re.split(r"\s#", linea, maxsplit=1)[0].strip()


def num_es(v, dec=1):
    if v is None or v == "":
        return SIN_DATO
    if isinstance(v, float) and not v.is_integer():
        return f"{v:.{dec}f}".replace(".", ",")
    return str(int(v))


# --- API (solo GET) ----------------------------------------------------------------------

def listar_reels(maximo=200):
    """Reels publicados, del más reciente al más antiguo."""
    reels, despues = [], None
    while len(reels) < maximo:
        params = {"fields": "id,media_product_type,timestamp,permalink,caption", "limit": 50}
        if despues:
            params["after"] = despues
        r = _peticion("GET", f"{config.ACCOUNT_ID}/media", params=params)
        reels += [m for m in r.get("data", []) if m.get("media_product_type") == "REELS"]
        despues = ((r.get("paging") or {}).get("cursors") or {}).get("after")
        if not despues or not (r.get("paging") or {}).get("next"):
            break
    return reels[:maximo]


def metricas(media_id):
    """{métrica: valor o None}. Si la petición conjunta falla, pide una a una."""
    def leer(r):
        out = {}
        for d in r.get("data", []):
            vals = d.get("values") or [{}]
            out[d.get("name")] = vals[0].get("value") if vals else d.get("total_value")
        return out
    try:
        res = leer(_peticion("GET", f"{media_id}/insights",
                             params={"metric": ",".join(METRICAS)}))
    except InstagramError:
        res = {}
        for m in METRICAS:
            try:
                res.update(leer(_peticion("GET", f"{media_id}/insights",
                                          params={"metric": m}, reintentar=False)))
            except InstagramError:
                pass
    return {m: res.get(m) for m in METRICAS}


# --- Carpeta del vídeo en generator ---------------------------------------------

def carpetas_salida():
    base = config.CURIOSIDADES_SALIDA or SALIDA_POR_DEFECTO
    out = []
    for d in [base, base / config.SALIDA_SUBIDOS_NOMBRE]:
        if d.is_dir():
            out += [x for x in d.iterdir() if (x / "trabajo" / "guion.json").exists()
                    and not x.name.startswith("_")]
    return out


def _cargar(carpeta):
    try:
        return json.loads((carpeta / "trabajo" / "guion.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def buscar_carpeta(titulo, fecha_pub, carpetas):
    """La carpeta cuyo título se parece más al del Reel (y de fecha cercana)."""
    p = set(norm(titulo))
    mejor, nota_mejor = None, 0.0
    for c in carpetas:
        g = _cargar(c)
        if not g:
            continue
        q = set(norm(g.get("titulo", ""))) or set(c.name[11:].split("-"))
        nota = len(p & q) / max(len(p | q), 1)
        m = re.match(r"(\d{4}-\d{2}-\d{2})", c.name)
        if m and fecha_pub:
            dias = abs((datetime.fromisoformat(m.group(1)).date() - fecha_pub).days)
            nota -= 0.05 * max(0, dias - 3)          # penaliza fechas muy lejanas
        if nota > nota_mejor:
            mejor, nota_mejor = c, nota
    return mejor if nota_mejor >= 0.5 else None


def tipo_gancho(gancho):
    n = norm(gancho)
    if n[:2] == ["sabias", "que"]:
        return "¿Sabías que?"
    if "?" in gancho:
        return "pregunta"
    if any(ch.isdigit() for ch in gancho) or NUMEROS & set(n):
        return "cifra/paradoja"
    return "afirmación"


def visual(carpeta, g):
    tipos = []
    txt = next(carpeta.glob("*.txt"), None)
    lineas = txt.read_text(encoding="utf-8").splitlines()[2:] if txt else []
    if any(l.strip().lower().startswith("foto") for l in lineas):
        tipos.append("foto real")
    if any(e.get("infografia") for e in g.get("escenas") or []):
        tipos.append("infografía")
    tipos.append("IA")
    return " + ".join(tipos)


def duracion(carpeta):
    mp4 = next(carpeta.glob("*.mp4"), None)
    if not mp4:
        return None
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                            "-of", "csv=p=0", str(mp4)], capture_output=True, text=True,
                           timeout=30)
        return round(float(r.stdout.strip()), 1)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def datos_carpeta(titulo, fecha_pub, carpetas):
    c = buscar_carpeta(titulo, fecha_pub, carpetas)
    if not c:
        return {"tipo_gancho": "", "gancho": "", "visual": "", "carpeta": "", "duracion_s": "",
                "formato": ""}
    g = _cargar(c)
    gancho = ((g.get("escenas") or [{}])[0].get("texto") or "").strip()
    # "corto" si el guion se generó con --corto (generator); si no, "normal"
    formato = "corto" if g.get("formato") == "corto" else "normal"
    return {"tipo_gancho": tipo_gancho(gancho), "gancho": gancho, "visual": visual(c, g),
            "carpeta": c.name, "duracion_s": duracion(c) or "", "formato": formato}


# --- Historial CSV -----------------------------------------------------------------------

def guardar_historial(filas):
    """Añade las filas de hoy; si ya había fila de hoy para ese Reel, la sustituye."""
    CARPETA_STATS.mkdir(exist_ok=True)
    viejas = []
    if HISTORIAL.exists():
        with HISTORIAL.open(encoding="utf-8-sig", newline="") as f:
            viejas = list(csv.DictReader(f, delimiter=";"))
    hoy = {(f["fecha_consulta"], f["id"]) for f in filas}
    viejas = [v for v in viejas if (v.get("fecha_consulta"), v.get("id")) not in hoy]
    with HISTORIAL.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNAS, delimiter=";", extrasaction="ignore")
        w.writeheader()
        for fila in viejas + filas:
            w.writerow({k: ("" if fila.get(k) is None else
                            str(fila.get(k)).replace(".", ",") if isinstance(fila.get(k), float)
                            else fila.get(k)) for k in COLUMNAS})


# --- Informe -------------------------------------------------------------------------------

def corto(titulo, n=45):
    """Recorta en una palabra completa (y antes de los dos puntos si los hay)."""
    t = titulo.split(":")[0].strip()
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "…"


def _media(xs):
    xs = [x for x in xs if isinstance(x, (int, float))]
    return sum(xs) / len(xs) if xs else None


def conclusiones(filas):
    """(aviso inicial, [hasta 3 conclusiones])."""
    n = len(filas)
    con_t = [f for f in filas if isinstance(f["tiempo_medio_s"], (int, float))]
    previo = (f"Con {n} Reel(s) y una cuenta pequeña, todo son HIPÓTESIS, no verdades: "
              "una o dos visitas de más cambian el orden.")
    recientes = [f for f in filas if f.get("_horas", 99) < 48]
    if recientes:
        previo += (f" Además, {len(recientes)} tienen menos de 48 h y aún se están repartiendo:"
                   " compáralos de nuevo a los 3 días.")
    out = []
    if len(con_t) >= 2:
        a, b = con_t[0], con_t[-1]
        out.append(f"Retención: el que más retiene es «{corto(a['titulo'])}» "
                   f"({num_es(a['tiempo_medio_s'])} s de media) y el que menos «{corto(b['titulo'])}» "
                   f"({num_es(b['tiempo_medio_s'])} s). Media de todos: "
                   f"{num_es(_media([f['tiempo_medio_s'] for f in con_t]))} s.")
    # Formato (corto/normal): se compara por % del vídeo, porque un corto tiene menos
    # segundos que retener. Solo si ya hay Reels de los dos formatos.
    pcts = {}
    for f in con_t:
        if f.get("formato") and f.get("duracion_s"):
            pcts.setdefault(f["formato"], []).append(100 * f["tiempo_medio_s"] / f["duracion_s"])
    if len(pcts) >= 2:
        orden = sorted(pcts.items(), key=lambda kv: -_media(kv[1]))
        out.append("Por formato (% del vídeo visto de media): " + "; ".join(
            f"{k} {num_es(_media(v), 0)} % (n={len(v)})" for k, v in orden)
            + ". Con tan pocos cortos, es solo una pista: repite con varios en la misma franja.")
    for campo, nombre in (("tipo_gancho", "tipo de gancho"), ("visual", "tipo de imagen")):
        grupos = {}
        for f in con_t:
            if f.get(campo):
                grupos.setdefault(f[campo], []).append(f["tiempo_medio_s"])
        if len(grupos) >= 2:
            orden = sorted(grupos.items(), key=lambda kv: -_media(kv[1]))
            out.append(f"Por {nombre} (tiempo medio): " + "; ".join(
                f"{k} {num_es(_media(v))} s (n={len(v)})" for k, v in orden)
                + ". Con tan pocos vídeos por grupo, es solo una pista para probar más.")
    return previo, out[:3]


def informe(filas):
    filas = sorted(filas, key=lambda f: -(f["tiempo_medio_s"]
                                         if isinstance(f["tiempo_medio_s"], (int, float)) else -1))
    cab = ["Reel", "Publ.", "Vistas", "Alcance", "T.medio", "%vídeo", "Likes", "Com.",
           "Comp.", "Guard.", "Salto", "Formato", "Gancho", "Imagen"]
    tabla = []
    for f in filas:
        pct = (f"{100 * f['tiempo_medio_s'] / f['duracion_s']:.0f}%"
               if isinstance(f["tiempo_medio_s"], (int, float)) and f.get("duracion_s")
               else SIN_DATO)
        tabla.append([f["titulo"][:34], f["fecha_publicacion"][5:], num_es(f["vistas"]),
                      num_es(f["alcance"]),
                      (num_es(f["tiempo_medio_s"]) + " s") if f["tiempo_medio_s"] != "" and
                      f["tiempo_medio_s"] is not None else SIN_DATO,
                      pct, num_es(f["likes"]), num_es(f["comentarios"]),
                      num_es(f["compartidos"]), num_es(f["guardados"]),
                      (num_es(f["tasa_salto_pct"]) + " %") if f["tasa_salto_pct"] not in ("", None)
                      else SIN_DATO,
                      f.get("formato") or "", f.get("tipo_gancho") or "",
                      f.get("visual") or ""])
    anchos = [max(len(str(x)) for x in col) for col in zip(cab, *tabla)]
    print()
    print("  " + "  ".join(str(c).ljust(a) for c, a in zip(cab, anchos)))
    print("  " + "  ".join("-" * a for a in anchos))
    for fila in tabla:
        print("  " + "  ".join(str(c).ljust(a) for c, a in zip(fila, anchos)))
    print()
    previo, lista = conclusiones(filas)
    info("Conclusiones (prudentes):")
    print(f"   ⚠ {previo}")
    for i, c in enumerate(lista, 1):
        print(f"   {i}. {c}")
    print()


# --- Modos ---------------------------------------------------------------------------------

def modo_listar():
    cabecera("Tus Reels publicados")
    for m in listar_reels():
        print(f"   {m['timestamp'][:10]}  {m.get('permalink', '')}  {titulo_de(m.get('caption'))}")
    print()
    return 0


def modo_stats(dias):
    cabecera(f"Estadísticas de los Reels de los últimos {dias} días (solo lectura)")
    ahora = datetime.now(timezone.utc)
    limite = ahora - timedelta(days=dias)
    reels = [m for m in listar_reels()
             if datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z") >= limite]
    if not reels:
        aviso(f"No hay Reels publicados en los últimos {dias} días.")
        return 0
    carpetas = carpetas_salida()
    hoy = time.strftime("%Y-%m-%d")
    filas = []
    for m in reels:
        pub = datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z")
        titulo = titulo_de(m.get("caption"))
        info(f"Consultando «{titulo[:50]}»...")
        x = metricas(m["id"])
        ms = lambda v: round(v / 1000, 1) if isinstance(v, (int, float)) else None  # noqa: E731
        fila = {"fecha_consulta": hoy, "id": m["id"], "titulo": titulo,
                "fecha_publicacion": pub.astimezone().strftime("%Y-%m-%d %H:%M"),
                "vistas": x["views"], "alcance": x["reach"],
                "tiempo_medio_s": ms(x["ig_reels_avg_watch_time"]),
                "likes": x["likes"], "comentarios": x["comments"], "compartidos": x["shares"],
                "guardados": x["saved"], "interacciones": x["total_interactions"],
                "tiempo_total_s": ms(x["ig_reels_video_view_total_time"]),
                "tasa_salto_pct": x["reels_skip_rate"], "enlace": m.get("permalink", ""),
                "_horas": (ahora - pub).total_seconds() / 3600}
        fila.update(datos_carpeta(titulo, pub.date(), carpetas))
        filas.append(fila)
    guardar_historial(filas)
    faltan = sorted({k for f in filas for k, v in f.items() if v is None})
    informe(filas)
    if faltan:
        aviso("Métricas sin dato en algún Reel: " + ", ".join(faltan))
    ok(f"Historial actualizado: {HISTORIAL}")
    return 0


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Estadísticas de tus Reels (solo lectura).")
    ap.add_argument("--listar-reels", action="store_true", help="lista tus Reels publicados")
    ap.add_argument("--stats", action="store_true",
                    help="métricas de los Reels recientes, historial CSV e informe")
    ap.add_argument("--dias", type=int, default=14, help="periodo para --stats (14 por defecto)")
    args = ap.parse_args()
    if not (args.listar_reels or args.stats):
        ap.print_help()
        return 0
    if not config.ACCESS_TOKEN or not config.ACCOUNT_ID:
        error("Faltan INSTAGRAM_ACCESS_TOKEN o INSTAGRAM_ACCOUNT_ID en el .env.")
        return 1
    aviso_caducidad_token()
    try:
        if args.listar_reels:
            modo_listar()
        if args.stats:
            modo_stats(max(1, args.dias))
        return 0
    except InstagramError as e:
        error(str(e))
        if getattr(e, "codigo", None) == 10:
            info("Falta el permiso instagram_manage_insights en el token.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
