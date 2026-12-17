"""Pruebas sin red ni claves. Ejecutar: python -m unittest (dentro de uploader/)."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cola
import config
import uploader
from utils import InstagramError


class TextoDelReel(unittest.TestCase):
    def test_quita_hashtags_pero_nunca_los_creditos(self):
        credito = "Foto: Autora / CC BY 4.0 / Wikimedia Commons"
        texto, _, quitados, _, _ = cola.montar_texto(
            "Título", [f"#{'a' * 100}{i}" for i in range(30)], [credito])
        self.assertLessEqual(len(texto), config.MAX_CAPTION)
        self.assertTrue(quitados)
        self.assertTrue(texto.endswith(credito))


class Cola(unittest.TestCase):
    def test_salta_una_carpeta_sin_texto(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "video.mp4").write_bytes(b"")
            self.assertIn("problema", cola.analizar_carpeta(Path(d)))


class NoPublicarDosVeces(unittest.TestCase):
    def test_si_ya_se_publico_no_reintenta(self):
        fallo = InstagramError("fallo de red", temporal=True)
        with mock.patch.object(uploader, "_peticion", side_effect=fallo) as peticion, \
                mock.patch.object(uploader, "consultar_estado",
                                  return_value=("PUBLISHED", None)):
            self.assertIsNone(uploader.publicar("1", "2"))
        self.assertEqual(peticion.call_count, 1)


if __name__ == "__main__":
    unittest.main()
