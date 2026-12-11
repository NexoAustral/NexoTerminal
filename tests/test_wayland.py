# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Wayland nativo: NexoTerminal como cliente Wayland real, sin XWayland.

Arranca un compositor Wayland aislado (``muffin`` o ``mutter`` con ``--wayland
--nested --no-x11``) dentro de un Xephyr privado: D-Bus propio, configuración en
memoria (``GSETTINGS_BACKEND=memory``: no se toca Cinnamon ni GNOME) y
``XDG_RUNTIME_DIR`` temporal. Los clientes se ejecutan sin ``DISPLAY``, así que GTK
solo puede usar Wayland. El teclado es real: XTest en el Xephyr → compositor →
cliente Wayland. Nunca se usa la sesión gráfica del usuario.

Fases (``integracion_wayland.py``): ``app`` (todo lo comprobable en una sesión) y
``persistencia`` (copiar, cerrar NexoTerminal y leer el portapapeles desde otro
cliente). Se omite si no hay Xephyr o compositor; la CI los instala.
"""

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMPOSITOR = next((c for c in ("muffin", "mutter") if shutil.which(c)), None)


def _results(path):
    checks = json.loads(path.read_text())
    for item in checks:
        print(f"  {'OK ' if item['ok'] else 'FALLO'} {item['name']}"
              + ("" if item["ok"] else f" — {item['detail'][:300]}"))
    return checks


@unittest.skipUnless(shutil.which("Xephyr") and COMPOSITOR and shutil.which("dbus-run-session"),
                     "requiere Xephyr y muffin o mutter (compositor Wayland anidado)")
class WaylandSuite(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="nexoterminal-wayland-"))
        self.runtime = self.tmp / "run"
        self.runtime.mkdir(mode=0o700)
        read_fd, write_fd = os.pipe()
        self.xephyr = subprocess.Popen(["Xephyr", "-displayfd", str(write_fd), "-screen",
                                        "1280x800", "-nolisten", "tcp", "-noreset"],
                                       pass_fds=(write_fd,), stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL)
        os.close(write_fd)
        with os.fdopen(read_fd) as pipe:
            number = pipe.readline().strip()
        self.assertTrue(number.isdigit(), "Xephyr no arrancó")
        self.x_display = f":{number}"
        base = {k: v for k, v in os.environ.items()
                if k not in ("WAYLAND_DISPLAY", "DISPLAY", "GDK_BACKEND", "DBUS_SESSION_BUS_ADDRESS",
                             "NEXOTERMINAL_LANGUAGE", "LANGUAGE")}
        base.update(XDG_RUNTIME_DIR=str(self.runtime), GIO_USE_VFS="local")
        self.base = base
        comp_env = dict(base, DISPLAY=self.x_display, GSETTINGS_BACKEND="memory",
                        **{f"{COMPOSITOR.upper()}_DEBUG_DUMMY_MODE_SPECS": "1280x800"})
        self.log = open(self.tmp / "compositor.log", "wb")
        self.compositor = subprocess.Popen(
            ["dbus-run-session", "--", COMPOSITOR, "--wayland", "--nested", "--no-x11"],
            env=comp_env, stdout=self.log, stderr=subprocess.STDOUT, start_new_session=True)
        socket = self.runtime / "wayland-0"
        end = time.monotonic() + 15
        while time.monotonic() < end and not socket.is_socket():
            time.sleep(0.1)
        if not socket.is_socket():
            self.log.flush()
            self.fail(f"{COMPOSITOR} no creó {socket}:\n"
                      + (self.tmp / "compositor.log").read_text(errors="replace")[-1500:])

    def tearDown(self):
        for proc in (getattr(self, "compositor", None),):
            if proc is not None and proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(10)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
        if getattr(self, "xephyr", None) is not None:
            self.xephyr.terminate()
            self.xephyr.wait(10)
        self.log.close()
        gvfs = self.runtime / "gvfs"                  # por si GIO lo montara igualmente
        if os.path.ismount(gvfs):
            subprocess.run(["fusermount", "-u", str(gvfs)], check=False)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def client_env(self, **extra):
        return dict(self.base, WAYLAND_DISPLAY="wayland-0", NEXO_WAYLAND_DIR=str(self.tmp),
                    NEXO_XEPHYR_ENTRADA=self.x_display, **extra)

    def run_phase(self, phase):
        proc = subprocess.run([sys.executable, str(HERE / "integracion_wayland.py")],
                              env=self.client_env(NEXO_WAYLAND_FASE=phase), cwd=HERE,
                              capture_output=True, text=True, timeout=240)
        result = self.tmp / f"resultado-{phase}.json"
        self.assertTrue(result.exists(), f"{phase}: {proc.stderr[-2000:]}")
        print(f"[{COMPOSITOR}, fase {phase}]")
        return _results(result)

    def test_wayland_nativo(self):
        checks = self.run_phase("app")
        self.assertGreaterEqual(len(checks), 25)
        self.assertEqual([c for c in checks if not c["ok"]], [])
        # Persistencia: lo copiado sigue disponible al cerrar NexoTerminal.
        checks = self.run_phase("persistencia")
        self.assertEqual([c for c in checks if not c["ok"]], [])
        reader = subprocess.run([sys.executable, str(HERE / "apoyo_wayland.py"), "leer"],
                                env=self.client_env(), capture_output=True, text=True,
                                timeout=60)
        got = json.loads(reader.stdout.strip().splitlines()[-1] or "{}")
        print(f"  tras cerrar NexoTerminal, otro cliente lee: {got}")
        self.assertTrue(got.get("backend", "").startswith("GdkWayland"), got)
        self.assertIn("PERSISTE_WAYLAND_42", got.get("clipboard") or "",
                      f"{COMPOSITOR} no conservó el portapapeles al cerrar NexoTerminal")


if __name__ == "__main__":
    unittest.main()
