from pathlib import Path
import json
import logging
import subprocess
import sys
import time

import requests
from PySide6.QtWidgets import QApplication, QMessageBox

from nova.audio import AudioListener
from nova.brain import NovaBrain
from nova.commands import Commands
from nova.orb import NovaOrb

BASE = Path(__file__).resolve().parent


def server_ready(url):
    try:
        return requests.get(url, timeout=1).ok
    except requests.RequestException:
        return False


def start_llama(llama):
    """Starts llama-server unless one is already answering. Returns the process or None."""
    health = f'http://{llama["host"]}:{llama["port"]}/health'
    if server_ready(health):
        return None
    exe, model = BASE / llama["executable"], BASE / llama["model"]
    missing = [str(p) for p in (exe, model) if not p.exists()]
    if missing:
        raise FileNotFoundError("Missing files:\n" + "\n".join(missing))
    cmd = [str(exe), "-m", str(model), "--host", llama["host"], "--port", str(llama["port"]),
           "-c", str(llama["context_size"]), "-t", str(llama["threads"])]
    with (BASE / "logs" / "llama-server.log").open("a", encoding="utf-8") as out:
        proc = subprocess.Popen(cmd, cwd=BASE, stdout=out, stderr=subprocess.STDOUT,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    for _ in range(120):
        if proc.poll() is not None:
            raise RuntimeError("llama-server exited. Check logs/llama-server.log")
        if server_ready(health):
            return proc
        time.sleep(1)
    proc.terminate()
    raise RuntimeError("llama-server took too long. Check logs/llama-server.log")


def main():
    (BASE / "logs").mkdir(exist_ok=True)
    logging.basicConfig(filename=BASE / "logs" / "nova.log", level=logging.INFO,
                        encoding="utf-8", format="%(asctime)s %(name)s %(levelname)s %(message)s")
    cfg = json.loads((BASE / "config.json").read_text(encoding="utf-8"))
    app = QApplication(sys.argv)
    app.setApplicationName("NOVA")

    server = None
    try:
        if cfg["startup"].get("launch_llama_server", True):
            server = start_llama(cfg["llama"])
    except Exception as e:
        logging.exception("Startup failed")
        QMessageBox.critical(None, "NOVA could not start", str(e))
        return 1

    try:
        orb = NovaOrb()
        listener = AudioListener(BASE, cfg, NovaBrain(BASE, cfg), Commands(cfg.get("apps"), cfg.get("search_folders")), orb)
        orb.listener = listener
        orb.show()
        listener.start()
        app.aboutToQuit.connect(listener.stop)
        return app.exec()
    finally:
        if server:
            server.terminate()


if __name__ == "__main__":
    raise SystemExit(main())
