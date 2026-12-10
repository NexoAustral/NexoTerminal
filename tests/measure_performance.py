# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 NexoAustral
"""Mide CPU y memoria de NexoTerminal frente a GNOME Terminal en condiciones
equivalentes: una ventana, una pestaña con Bash, mismo tamaño de rejilla.

Uso: python3 tests/measure_performance.py [segundos_reposo]   (por defecto 60)

Para GNOME Terminal se inicia una instancia propia de gnome-terminal-server
(--app-id distinto), de modo que no se mezcla con las ventanas del usuario.
"""

import os  # noqa: E402
# Interfaz en español (la aprobada en la beta.5): desde la Etapa 3.2 el inglés es el
# idioma original y el español, una traducción. Estas pruebas la verifican tal cual.
os.environ.setdefault("NEXOTERMINAL_LANGUAGE", "es")

import os
import signal
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TICK = os.sysconf("SC_CLK_TCK")
GNOME_APP_ID = f"com.nexoaustral.PerfComparacion{os.getpid()}"
LOAD_LINES = 2_000_000


def cpu_seconds(pid):
    with open(f"/proc/{pid}/stat") as fh:
        fields = fh.read().rsplit(")", 1)[1].split()
    return (int(fields[11]) + int(fields[12])) / TICK


def memory(pid):
    info = {}
    with open(f"/proc/{pid}/status") as fh:
        for line in fh:
            if line.startswith(("VmRSS", "Threads")):
                key, value = line.split(":")
                info[key] = int(value.split()[0])
    with open(f"/proc/{pid}/smaps_rollup") as fh:
        for line in fh:
            if line.startswith("Pss:"):
                info["Pss"] = int(line.split()[1])
    return info


def measure_idle(pid, seconds):
    c0, t0 = cpu_seconds(pid), time.monotonic()
    time.sleep(seconds)
    c1, t1 = cpu_seconds(pid), time.monotonic()
    return 100.0 * (c1 - c0) / (t1 - t0)


def wait_file(path, timeout=120):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if os.path.exists(path) and os.path.getsize(path) > 0:
            time.sleep(0.2)
            return open(path).read().strip().replace(",", ".")
        time.sleep(0.2)
    return None


def load_command(outfile):
    return (f"LC_ALL=C; TIMEFORMAT=%R; {{ time seq 1 {LOAD_LINES}; }} 2> {outfile}.tmp; "
            f"mv {outfile}.tmp {outfile}")


# ---------------------------------------------------------------- NexoTerminal
_children = []
_servers = []


def spawn(args, **kwargs):
    proc = subprocess.Popen(args, **kwargs)
    _children.append(proc)
    return proc


def stop(proc):
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()


def _isolated_env(tmp):
    """Configuración y estado temporales: la medición usa los valores
    predeterminados y no lee ni escribe ~/.config ni ~/.local/state."""
    env = dict(os.environ)
    env["XDG_CONFIG_HOME"] = os.path.join(tmp, "config")
    env["XDG_STATE_HOME"] = os.path.join(tmp, "state")
    return env


def run_nexo(idle_seconds, outfile):
    env = _isolated_env(os.path.dirname(outfile))
    proc = spawn([sys.executable, os.path.join(HERE, "perf_child.py")],
                 stdout=subprocess.PIPE, text=True, env=env)
    grid = proc.stdout.readline().split()[1]
    time.sleep(3)
    result = {"grid": grid, "start_mem": memory(proc.pid)}
    result["idle_cpu"] = measure_idle(proc.pid, idle_seconds)
    result["idle_mem"] = memory(proc.pid)
    stop(proc)
    # Carga: segunda instancia que ejecuta el comando de carga
    proc = spawn([sys.executable, os.path.join(HERE, "perf_child.py"),
                  load_command(outfile)], stdout=subprocess.PIPE, text=True, env=env)
    proc.stdout.readline()
    c0 = cpu_seconds(proc.pid)
    elapsed = wait_file(outfile)
    result["load_seconds"] = float(elapsed) if elapsed else None
    result["load_cpu_seconds"] = cpu_seconds(proc.pid) - c0
    result["load_mem"] = memory(proc.pid)
    stop(proc)
    return result


# --------------------------------------------------------------- GNOME Terminal
def _name_owned(name):
    return subprocess.run(
        ["gdbus", "call", "--session", "--dest", "org.freedesktop.DBus",
         "--object-path", "/org/freedesktop/DBus",
         "--method", "org.freedesktop.DBus.NameHasOwner", name],
        capture_output=True, text=True).stdout.strip() == "(true,)"


def _has_shell_child(pid, timeout=10):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        out = subprocess.run(["ps", "-o", "comm=", "--ppid", str(pid)],
                             capture_output=True, text=True).stdout.split()
        if "bash" in out:
            return True
        time.sleep(0.2)
    raise RuntimeError("la ventana de GNOME Terminal no pertenece al servidor medido")


def _server_pid(timeout=15):
    """Inicia un gnome-terminal-server propio y espera a que registre su nombre.

    Se lanza directamente (no por activación D-Bus) para que el proceso medido
    sea un hijo visible de este script."""
    server = spawn(["/usr/libexec/gnome-terminal-server", "--app-id", GNOME_APP_ID])
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if _name_owned(GNOME_APP_ID):
            return server.pid
        time.sleep(0.2)
    raise RuntimeError("gnome-terminal-server no registró su nombre")


def _stop_server(pid):
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    end = time.monotonic() + 10
    while time.monotonic() < end and os.path.exists(f"/proc/{pid}"):
        time.sleep(0.2)


def run_gnome(idle_seconds, outfile, grid):
    # El cliente gnome-terminal inicia su propio servidor para un --app-id nuevo.
    geometry = f"--geometry={grid}"
    pid = _server_pid()
    subprocess.run(["gnome-terminal", "--app-id", GNOME_APP_ID, geometry,
                    "--working-directory", os.path.expanduser("~")], check=False)
    _has_shell_child(pid)
    time.sleep(3)
    result = {"start_mem": memory(pid)}
    result["idle_cpu"] = measure_idle(pid, idle_seconds)
    result["idle_mem"] = memory(pid)
    _stop_server(pid)
    end = time.monotonic() + 10
    while time.monotonic() < end and _name_owned(GNOME_APP_ID):
        time.sleep(0.2)

    pid = _server_pid()
    c0 = cpu_seconds(pid)
    subprocess.run(["gnome-terminal", "--app-id", GNOME_APP_ID, geometry, "--",
                    "bash", "-c", load_command(outfile) + "; exec bash"], check=False)
    _has_shell_child(pid)
    elapsed = wait_file(outfile)
    result["load_seconds"] = float(elapsed) if elapsed else None
    result["load_cpu_seconds"] = cpu_seconds(pid) - c0
    result["load_mem"] = memory(pid)
    _stop_server(pid)
    end = time.monotonic() + 10
    while time.monotonic() < end and _name_owned(GNOME_APP_ID):
        time.sleep(0.2)
    return result


def main():
    idle = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    tmp = tempfile.mkdtemp(prefix="nexoterminal-perf-")
    # Historial temporal para los shells de ambas terminales (las órdenes de carga no
    # deben llegar a ~/.bash_history). gnome-terminal pasa este entorno a su servidor.
    os.environ["HISTFILE"] = os.path.join(tmp, "bash_history")
    nexo = run_nexo(idle, os.path.join(tmp, "nexo.txt"))
    gnome = run_gnome(idle, os.path.join(tmp, "gnome.txt"), nexo["grid"])

    def row(label, key, fmt):
        print(f"| {label} | {fmt(nexo)} | {fmt(gnome)} |")

    print(f"\nRejilla del terminal: {nexo['grid']} (igual en ambos). Reposo: {idle} s. "
          f"Carga: seq 1 {LOAD_LINES}.\n")
    print("| Métrica | NexoTerminal | GNOME Terminal |")
    print("|---|---|---|")
    row("CPU en reposo (%)", "idle_cpu", lambda r: f"{r['idle_cpu']:.3f}")
    row("RSS al iniciar (MiB)", "", lambda r: f"{r['start_mem']['VmRSS'] / 1024:.1f}")
    row("PSS al iniciar (MiB)", "", lambda r: f"{r['start_mem']['Pss'] / 1024:.1f}")
    row(f"RSS tras {idle} s en reposo (MiB)", "", lambda r: f"{r['idle_mem']['VmRSS'] / 1024:.1f}")
    row("Hilos", "", lambda r: str(r["idle_mem"]["Threads"]))
    row("Carga: tiempo de seq (s)", "", lambda r: f"{r['load_seconds']:.2f}")
    row("Carga: CPU del emulador (s)", "", lambda r: f"{r['load_cpu_seconds']:.2f}")
    row("RSS tras la carga (MiB)", "", lambda r: f"{r['load_mem']['VmRSS'] / 1024:.1f}")


if __name__ == "__main__":
    try:
        main()
    finally:
        for child in _children:
            stop(child)
        for server in _servers:
            _stop_server(server)
