# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Etapa 2.1 — lanza las pruebas de integración (integracion_etapa21.py) en un
proceso aparte y muestra su resultado detallado.

GLib no permite registrar dos GApplication en un mismo proceso, y la batería
de integración de la Etapa 1 (test_integration.py) registra la suya.
"""

import os  # noqa: E402
# Interfaz en español (la aprobada en la beta.5): desde la Etapa 3.2 el inglés es el
# idioma original y el español, una traducción. Estas pruebas la verifican tal cual.
os.environ.setdefault("NEXOTERMINAL_LANGUAGE", "es")

import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
HAS_DISPLAY = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


@unittest.skipUnless(HAS_DISPLAY, "requiere una sesión gráfica")
class Etapa21IntegrationSuite(unittest.TestCase):
    def test_integracion_etapa21(self):
        proc = subprocess.run([sys.executable, "-m", "unittest", "-v", "integracion_etapa21"],
                              cwd=HERE, capture_output=True, text=True, timeout=600)
        # Solo el informe de unittest (sin los avisos del tema GTK del sistema).
        report = "\n".join(line for line in proc.stderr.splitlines()
                           if "Gtk-WARNING" not in line and line.strip())
        sys.stderr.write("\n" + report + "\n" + proc.stdout)
        self.assertNotIn("CRITICAL", proc.stderr, "avisos críticos de GTK/GLib")
        self.assertEqual(proc.returncode, 0, "fallaron pruebas de integración de la Etapa 2.1")


if __name__ == "__main__":
    unittest.main()
