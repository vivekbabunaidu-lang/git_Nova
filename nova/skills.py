"""Instant skills that run on this PC: no language model and nothing sent anywhere."""
import ctypes
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
REMINDERS = BASE / "memory" / "reminders.json"

# Privacy: keep what was said out of the log file, and stop the speech library going
# online once its model is already on disk.
logging.getLogger("nova.audio").addFilter(lambda r: not str(r.msg).startswith("Heard"))
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
_models = Path.home() / ".cache" / "huggingface" / "hub"
try:
    _name = json.loads((BASE / "config.json").read_text(encoding="utf-8-sig"))[
        "speech_recognition"]["whisper_model"]
    if (_models / f"models--Systran--faster-whisper-{_name}").exists():
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
except (OSError, KeyError, ValueError):
    pass

KEYS = {"up": 0xAF, "down": 0xAE, "mute": 0xAD, "next": 0xB0, "previous": 0xB1, "play": 0xB3}
PROCESSES = {"chrome": "chrome", "google chrome": "chrome", "edge": "msedge",
             "vs code": "code", "visual studio code": "code", "notepad": "notepad",
             "calculator": "calculatorapp", "word": "winword", "excel": "excel",
             "spotify": "spotify"}
PROTECTED = {"explorer", "python", "pythonw", "system", "csrss", "winlogon", "services",
             "lsass", "svchost", "smss", "wininit", "dwm", "llama-server"}


def press(key, times=1):
    for _ in range(times):
        ctypes.windll.user32.keybd_event(KEYS[key], 0, 0, 0)
        ctypes.windll.user32.keybd_event(KEYS[key], 0, 2, 0)


def powershell(command):
    return subprocess.run(
        ["powershell", "-NoProfile", "-Command", command], capture_output=True, text=True,
        timeout=20, check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()


def notify(message):
    ctypes.windll.user32.MessageBeep(0x40)
    ctypes.windll.user32.MessageBoxW(0, message, "NOVA reminder", 0x40000 | 0x40)


def parse_reminder(t, now):
    """Returns (task, due time) or None."""
    m = re.fullmatch(r"remind me (?:to |about )?(.+?) in (\d+|a|an|one) (second|minute|hour)s?", t)
    if m:
        amount = int(m.group(2)) if m.group(2).isdigit() else 1
        return m.group(1), now + timedelta(**{m.group(3) + "s": amount})
    m = re.fullmatch(r"remind me (?:to |about )?(.+?) at (\d{1,2})(?:[: ](\d{2}))? ?"
                     r"(a\.?m|p\.?m)?\.?", t)
    if m:
        hour, minute = int(m.group(2)), int(m.group(3) or 0)
        half = (m.group(4) or "").replace(".", "")
        if hour > 23 or minute > 59:
            return None
        if half:
            hour = hour % 12 + (12 if half == "pm" else 0)
        due = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        step = timedelta(hours=12 if not half and hour <= 12 else 24)
        while due <= now:
            due += step
        return m.group(1), due
    return None


class Skills:
    def __init__(self, store=REMINDERS):
        self.store = Path(store)
        self.lock = threading.Lock()
        self.confirm = None  # (action, expiry) waiting for the word "confirm"
        threading.Thread(target=self._watch, daemon=True).start()

    def _load(self):
        try:
            return json.loads(self.store.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def _save(self, items):
        self.store.parent.mkdir(exist_ok=True)
        self.store.write_text(json.dumps(items), encoding="utf-8")

    def _watch(self):
        while True:
            with self.lock:
                items = self._load()
                now = time.time()
                due = [i for i in items if i["due"] <= now]
                if due:
                    self._save([i for i in items if i["due"] > now])
            for item in due:
                threading.Thread(target=notify, args=(item["task"],), daemon=True).start()
            time.sleep(2)

    def handle(self, t):
        """t is the lower-case command. Returns a spoken reply or None."""
        try:
            return self._handle(t)
        except Exception:
            logging.getLogger("nova.skills").exception("Skill failed")
            return "Sorry, I couldn't do that on this PC."

    def _handle(self, t):
        pending, self.confirm = self.confirm, None
        if t == "confirm":
            if pending and time.time() < pending[1]:
                return pending[0]()
            return "There's nothing waiting to be confirmed."

        m = re.fullmatch(r"(?:turn (?:the )?)?volume (up|down)|turn (?:it|the volume) (up|down)|"
                         r"(increase|decrease|raise|lower) (?:the )?volume", t)
        if m:
            word = next(g for g in m.groups() if g)
            way = "up" if word in ("up", "increase", "raise") else "down"
            press(way, 5)
            return f"Volume {way}."
        if re.fullmatch(r"(un)?mute( the (volume|sound|laptop))?", t):
            press("mute")
            return "Done."
        m = re.fullmatch(r"(play|pause|resume)( (the )?(music|video|song))?|"
                         r"(next|previous) (song|track|video)", t)
        if m:
            press(m.group(5) or "play")
            return "Done."
        m = re.fullmatch(r"(?:set )?(?:the )?brightness (?:to )?(\d{1,3}) ?(?:%|percent)?", t)
        if m:
            value = min(int(m.group(1)), 100)
            powershell("Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods"
                       " | Invoke-CimMethod -MethodName WmiSetBrightness "
                       f"-Arguments @{{Timeout=1;Brightness={value}}}")
            return f"Brightness set to {value} percent."
        if re.fullmatch(r"lock( (the|my))?( (pc|laptop|computer|screen))?", t):
            ctypes.windll.user32.LockWorkStation()
            return "Locking."

        if t.startswith("remind me"):
            parsed = parse_reminder(t, datetime.now())
            if not parsed:
                return "Say it like: remind me to drink water in 20 minutes, or at 6 PM."
            task, due = parsed
            with self.lock:
                self._save(self._load() + [{"task": task, "due": due.timestamp()}])
            return f"I'll remind you to {task} at {due:%I:%M %p} on {due:%A}."
        if re.fullmatch(r"(what are|read|list) my reminders", t):
            return self._reminder_text()
        if re.fullmatch(r"(clear|delete|cancel) (all )?(my )?reminders", t):
            with self.lock:
                self._save([])
            return "Reminders cleared."
        if re.fullmatch(r"(good morning|(my )?(morning|daily) brief(ing)?)", t):
            return (f"Good morning. It's {datetime.now():%A, %d %B}. "
                    f"{self._reminder_text()} {self._status()}")

        if re.fullmatch(r"(system|pc|laptop) status|how('s| is) my (pc|laptop)", t):
            return self._status()
        if re.fullmatch(r"(show|read) (my )?start ?up apps|what (starts|opens) (up )?(on|at) startup", t):
            names = powershell("(Get-CimInstance Win32_StartupCommand).Name").split("\n")
            return "These start with Windows: " + ", ".join(n.strip() for n in names[:12]) + "."
        m = re.fullmatch(r"(?:close|quit) (?:the )?(.+?)(?: app)?", t)
        if m:
            return self._close(m.group(1))
        if re.fullmatch(r"(clear|clean|delete) (my |the )?(temp|temporary) files", t):
            self.confirm = (self._clear_temp, time.time() + 30)
            return "This deletes temporary files older than a day. Say confirm to go ahead."
        if re.fullmatch(r"(read|what('s| is) (in|on)) (my |the )?clipboard", t):
            text = powershell("Get-Clipboard -Raw")
            return f"Your clipboard says: {text[:400]}" if text else "Your clipboard is empty."
        return None

    def _reminder_text(self):
        with self.lock:
            items = sorted(self._load(), key=lambda i: i["due"])
        if not items:
            return "You have no reminders."
        return "Reminders: " + "; ".join(
            f"{i['task']} at {datetime.fromtimestamp(i['due']):%I:%M %p %A}" for i in items[:5]) + "."

    def _status(self):
        import psutil
        battery = psutil.sensors_battery()
        power = f" Battery {battery.percent:.0f} percent." if battery else ""
        disk = shutil.disk_usage(Path.home().anchor)
        return (f"Processor at {psutil.cpu_percent(interval=0.3):.0f} percent, memory at "
                f"{psutil.virtual_memory().percent:.0f} percent, "
                f"{disk.free / 1e9:.0f} gigabytes free.{power}")

    def _close(self, app):
        import psutil
        name = PROCESSES.get(app, app)
        if name in PROTECTED:
            return f"I won't close {app}."
        running = {(p.info["name"] or "").lower() for p in psutil.process_iter(["name"])}
        if f"{name}.exe" not in running:
            return f"{app} doesn't seem to be running."
        # No /F: apps get the chance to ask about unsaved work.
        subprocess.run(["taskkill", "/IM", f"{name}.exe"], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return f"Asked {app} to close."

    def _clear_temp(self):
        cutoff, removed = time.time() - 86400, 0
        for folder, _, files in os.walk(tempfile.gettempdir()):
            for name in files:
                path = os.path.join(folder, name)
                try:
                    if not os.path.islink(path) and os.path.getmtime(path) < cutoff:
                        os.remove(path)
                        removed += 1
                except OSError:
                    pass  # in use
        return f"Removed {removed} temporary files."
