"""
utils.py — Consola, seguridad (ocultar claves), presupuesto y utilidades.
"""

import os
import re
import sys
import unicodedata

import config

if os.name == "nt":
    os.system("")  # colores ANSI en la consola de Windows
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

VERDE, AMARILLO, ROJO, CIAN = "\033[92m", "\033[93m", "\033[91m", "\033[96m"
NEGRITA, RESET = "\033[1m", "\033[0m"


# --- Seguridad ---------------------------------------------------------------------

def ocultar_secretos(texto):
    """Sustituye cualquier clave del .env por [oculto]."""
    texto = str(texto)
    for s in config.SECRETOS:
        texto = texto.replace(s, "[oculto]")
    return texto


class ErrorProyecto(Exception):
    def __init__(self, mensaje):
        super().__init__(ocultar_secretos(mensaje))


class CosteExcedido(ErrorProyecto):
    pass


# --- Consola ---------------------------------------------------------------------------

def cabecera(texto):
    linea = "=" * 62
    print(f"\n{CIAN}{linea}\n  {NEGRITA}{texto}{RESET}{CIAN}\n{linea}{RESET}\n")


def paso(numero, texto):
    print(f"\n{NEGRITA}{CIAN}{numero}) {texto}{RESET}")


def info(texto):
    print(f"   {ocultar_secretos(texto)}")


def ok(texto):
    print(f"   {VERDE}✔ {ocultar_secretos(texto)}{RESET}")


def aviso(texto):
    print(f"   {AMARILLO}⚠ {ocultar_secretos(texto)}{RESET}")


def error(texto):
    print(f"\n{ROJO}{NEGRITA}✖ ERROR:{RESET} {ROJO}{ocultar_secretos(texto)}{RESET}")


def confirmar(pregunta):
    """Pregunta s/n por consola. Devuelve True solo con 's' o 'si'."""
    try:
        r = input(f"\n   {NEGRITA}{pregunta} [s/n]: {RESET}").strip().lower()
    except EOFError:
        return False
    return r in ("s", "si", "sí", "y", "yes")


def preguntar(texto):
    try:
        return input(f"\n   {NEGRITA}{texto}{RESET}").strip()
    except EOFError:
        return ""


def leer_orden(texto):
    """Como preguntar, pero devuelve None si se cierra la entrada (EOF)."""
    try:
        return input(f"\n   {NEGRITA}{texto}{RESET}").strip()
    except EOFError:
        return None


# --- Dinero ------------------------------------------------------------------------------

def eur(usd):
    return usd * config.EUR_POR_USD


def fmt_eur(usd):
    return f"{eur(usd):.3f} €".replace(".", ",")


class Presupuesto:
    """
    Lleva la cuenta de lo gastado y para si se supera el tope.
    Por defecto es el presupuesto de UN vídeo (MAX_COSTE_VIDEO). Con 'padre'
    (el presupuesto del lote, MAX_COSTE_LOTE) cada gasto se comprueba y se
    anota también en el lote.
    """

    def __init__(self, max_eur=None, nombre="MAX_COSTE_VIDEO", ambito="el vídeo",
                 padre=None):
        self.max_eur = config.MAX_COSTE_VIDEO if max_eur is None else max_eur
        self.nombre, self.ambito, self.padre = nombre, ambito, padre
        self.gastado_usd = 0.0
        self.detalle = []

    def comprobar(self, estimado_usd, concepto):
        """Lanza CosteExcedido si gastar 'estimado_usd' superaría algún tope."""
        total = eur(self.gastado_usd + estimado_usd)
        if total > self.max_eur + 1e-9:
            raise CosteExcedido(
                f"Parado antes de «{concepto}»: {self.ambito} llegaría a "
                f"{total:.3f} € y el tope ({self.nombre}) es {self.max_eur:.2f} €.")
        if self.padre:
            self.padre.comprobar(estimado_usd, concepto)

    def anotar(self, usd, concepto):
        self.gastado_usd += usd
        self.detalle.append((concepto, usd))
        if self.padre:
            self.padre.anotar(usd, concepto)
        if eur(self.gastado_usd) > self.max_eur + 1e-9:
            raise CosteExcedido(
                f"Se ha superado el tope de {self.max_eur:.2f} € ({self.nombre}) en "
                f"{self.ambito} (gastado: {fmt_eur(self.gastado_usd)}). Programa detenido.")

    def resumen(self):
        tope = f"{self.max_eur:.2f}".replace(".", ",")
        return f"{fmt_eur(self.gastado_usd)} de {tope} €"


# --- Texto ---------------------------------------------------------------------------------

def slug(texto, maximo=50):
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    t = re.sub(r"[^a-zA-Z0-9]+", "-", t).strip("-").lower()
    return (t[:maximo].rstrip("-")) or "video"


def normalizar(palabra):
    """Minúsculas, sin acentos ni signos: para comparar palabras."""
    t = unicodedata.normalize("NFKD", palabra.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", t)


def contar_palabras(texto):
    return len(texto.split())
