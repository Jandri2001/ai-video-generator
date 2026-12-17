"""Pruebas sin red ni claves. Ejecutar: python -m unittest (dentro de generator/)."""

import unittest

import config
import guion
import imagenes
import montaje
import utils


class TopeDeGasto(unittest.TestCase):
    def test_para_antes_de_gastar(self):
        p = utils.Presupuesto(max_eur=0.30)
        with self.assertRaises(utils.CosteExcedido):
            p.comprobar(10, "imagenes")
        self.assertEqual(p.gastado_usd, 0)

    def test_el_gasto_del_video_cuenta_en_el_lote(self):
        lote = utils.Presupuesto(max_eur=3, nombre="MAX_COSTE_LOTE", ambito="el lote")
        video = utils.Presupuesto(max_eur=0.30, padre=lote)
        video.anotar(0.10, "guion")
        self.assertAlmostEqual(lote.gastado_usd, 0.10)


class ComprobacionDeDatos(unittest.TestCase):
    ESCENAS = [{"texto": "En 1950 era obligatorio llevar este dato."}]

    def test_avisa_si_una_norma_con_fecha_no_tiene_fuente(self):
        self.assertEqual(len(guion.revisar_afirmaciones({}, self.ESCENAS)), 1)

    def test_no_avisa_si_la_cita_menciona_el_anio(self):
        url = "https://example.com/norma"
        g = {"afirmaciones": [{"escena": 1, "texto": "Era obligatorio", "anio": "1950",
                               "cita": "Mandatory since 1950", "fuente_url": url}]}
        consultadas = {guion._norm_url(url)}
        self.assertEqual(guion.revisar_afirmaciones(g, self.ESCENAS, consultadas), [])

    def test_avisa_si_la_fuente_no_se_consulto(self):
        g = {"afirmaciones": [{"escena": 1, "texto": "Era obligatorio", "anio": "1950",
                               "cita": "Mandatory since 1950",
                               "fuente_url": "https://otra.com/x"}]}
        self.assertTrue(guion.revisar_afirmaciones(g, self.ESCENAS, {"example.com/norma"}))

    def test_la_fuente_tiene_que_ser_la_pagina_exacta(self):
        consultadas = {guion._norm_url("https://www.example.com/norma?id=3")}
        self.assertTrue(guion._verificada(
            "http://example.com/norma/?id=3&utm_source=x#cita", consultadas))
        for otra in ("https://example.com", "https://example.com/norma",
                     "https://example.com/norma?id=35", "https://example.com/norma/otra", ""):
            self.assertFalse(guion._verificada(otra, consultadas), otra)


class CifrasEnPantalla(unittest.TestCase):
    def test_encuentra_la_cifra_aunque_este_partida(self):
        for trozos in (["son", "2.209", "km"], ["son", "2.209 km"]):
            palabras = [{"texto": t} for t in trozos]
            objetivo = utils.normalizar("2.209 km".replace(" ", ""))
            self.assertEqual(montaje._buscar_en_palabras(objetivo, palabras)[0], 1)


class LicenciasDeFotos(unittest.TestCase):
    @staticmethod
    def licencia(codigo):
        return imagenes.licencia_valida({"License": {"value": codigo}})[0]

    def test_licencias(self):
        self.assertEqual(self.licencia("cc0"), "CC0")
        self.assertEqual(self.licencia("cc-by-4.0"), "CC BY 4.0")
        for codigo in ("cc-by-sa-4.0", "cc-by-nc-4.0", "cc-by-nd-4.0", ""):
            self.assertIsNone(self.licencia(codigo))


class Secretos(unittest.TestCase):
    def test_las_claves_no_salen_en_los_mensajes(self):
        antes = config.SECRETOS
        config.SECRETOS = ["clave-de-prueba"]
        try:
            self.assertNotIn("clave-de-prueba", utils.ocultar_secretos("fallo: clave-de-prueba"))
        finally:
            config.SECRETOS = antes


if __name__ == "__main__":
    unittest.main()
