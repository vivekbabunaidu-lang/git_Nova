"""Instant commands that never touch the language model. They only open things."""
import json
import logging
import os
import re
import subprocess
import webbrowser
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import quote_plus

from .skills import Skills

log = logging.getLogger("nova.commands")

SITES = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "github": "https://github.com",
}
ALIASES = {"vs code": "visual studio code", "explorer": "file explorer"}
USER_FOLDERS = ["Desktop", "Documents", "Downloads", "Pictures", "Videos", "Music"]
SKIP = {"node_modules", "__pycache__", "venv", "appdata", "$recycle.bin"}
# Lead-ins people say before the actual command.
FILLER = re.compile(r"^((okay|ok|so|um+|uh+|well|now|just|hey|nova|jarvis|please|can you|could you|"
                    r"would you|will you|i want you to|i need you to|go ahead and|go and|go)\b[ ,.]*)+")
# Never opened as "files", because opening them would run them.
RUNNABLE = {".exe", ".bat", ".cmd", ".com", ".scr", ".msi", ".ps1", ".vbs", ".js", ".jse",
            ".wsf", ".hta", ".reg", ".py", ".pyw", ".jar", ".lnk", ".url", ".cpl", ".msc"}


def normalise(name):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", name.lower()).split())


def best_match(query, entries):
    """entries is a list of (name, target). Returns the closest entry or None."""
    words = set(query.split())
    best, best_score = None, 0.0
    for name, target in entries:
        key = normalise(name)
        if key == query:
            return name, target
        score = SequenceMatcher(None, query, key).ratio()
        if words and words <= set(key.split()):  # "chrome" matches "Google Chrome"
            score = max(score, 0.8 + 0.1 * len(query) / len(key))
        if score > best_score:
            best, best_score = (name, target), score
    return best if best_score >= 0.75 else None


def installed_apps():
    """Every entry in the Start menu, including Microsoft Store apps."""
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json"],
            capture_output=True, encoding="utf-8", timeout=30, check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        apps = json.loads(out)
        apps = apps if isinstance(apps, list) else [apps]
        return [(a["Name"], "shell:AppsFolder\\" + a["AppID"]) for a in apps]
    except Exception:
        log.exception("Could not list installed apps")
        return []


def scan(roots, max_depth=4):
    """Returns (folders, files) found under the given roots."""
    folders, files = [], []
    for root in roots:
        root = Path(root)
        if not root.is_dir():
            continue
        folders.append((root.name or str(root), str(root)))
        for current, dirs, names in os.walk(root):
            depth = len(Path(current).relative_to(root).parts)
            dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in SKIP]
            folders += [(d, os.path.join(current, d)) for d in dirs]
            for n in names:
                stem, ext = os.path.splitext(n)
                if ext.lower() not in RUNNABLE and not n.startswith((".", "~")):
                    files.append((stem, os.path.join(current, n)))
            if depth >= max_depth - 1:
                dirs[:] = []
    # Shallower paths win when two things share a name.
    for items in (folders, files):
        items.sort(key=lambda e: e[1].count(os.sep))
    return folders, files


def strip_lead_in(text):
    """Drops filler words, including a misheard name such as "Hanoa" for "Nova"."""
    text = FILLER.sub("", text)
    m = re.match(r"([a-z]+)[ ,.]+((open|launch|start)\b.*)", text)
    if m and SequenceMatcher(None, m.group(1), "nova").ratio() >= 0.6:
        return m.group(2)
    return text


class Commands:
    def __init__(self, extra_apps=None, search_folders=None):
        self.extra = list((extra_apps or {}).items())
        home = Path.home()
        self.roots = [base / f for base in (home, home / "OneDrive") for f in USER_FOLDERS]
        self.roots += [Path(p) for p in (search_folders or [])]
        self._apps = None
        self.last_topic = None
        self.skills = Skills()

    def handle(self, text):
        """Returns a spoken reply, or None to let the language model answer."""
        t = text.lower().strip(" .!?,")
        t = strip_lead_in(t)
        t = re.sub(r"[ ,]+(for me|please|now|right now)$", "", t)

        reply = self.skills.handle(t)
        if reply:
            return reply

        if re.fullmatch(r"(what('s| is) the time|what time is it)( now)?", t):
            return "It's " + datetime.now().strftime("%I:%M %p").lstrip("0") + "."
        if re.fullmatch(r"(what('s| is) (the date|today's date)|what day is it)( today)?", t):
            return "Today is " + datetime.now().strftime("%A, %d %B %Y") + "."

        m = re.fullmatch(r"(open up|open|launch|start) (.+)", t)
        if m:
            return self._open(m.group(2))

        m = re.fullmatch(r"(?:do )?(?:a |some )?research (?:for me )?(?:on |about )?(.+)", t)
        if m:
            webbrowser.open("https://www.google.com/search?q=" + quote_plus(m.group(1)))
            self.last_topic = m.group(1)
            return f"I've opened search results for {m.group(1)}."

        m = re.fullmatch(r"(search( the web)? for|google) (.+)", t)
        if m:
            webbrowser.open("https://www.google.com/search?q=" + quote_plus(m.group(3)))
            self.last_topic = m.group(3)
            return f"Searching for {m.group(3)}."
        return None

    def _open(self, request):
        request = re.sub(r"^(the |my |a )+", "", request)
        kind = None
        m = re.fullmatch(r"(.+?) (folder|directory|file|app|application)", request)
        if m:
            request, kind = m.group(1), m.group(2)
        else:
            m = re.fullmatch(r"(folder|file|app) (.+)", request)
            if m:
                kind, request = m.group(1), m.group(2)
        query = normalise(ALIASES.get(request, request))
        if not query:
            return None
        if kind is None and query in SITES:
            webbrowser.open(SITES[query])
            return f"Opening {query}."

        found = None
        if kind in (None, "app", "application"):
            if not self._apps:
                self._apps = installed_apps()
            found = best_match(query, self.extra + self._apps)
        if not found and kind not in ("app", "application"):
            folders, files = scan(self.roots)  # rescanned so new files are found
            if kind != "file":
                found = best_match(query, folders)
            if not found and kind not in ("folder", "directory"):
                found = best_match(query, files)
        if not found:
            return f"I couldn't find {request}."

        name, target = found
        try:
            if target.startswith("shell:"):
                subprocess.Popen(["explorer.exe", target])
            else:
                os.startfile(target)  # Windows only
        except (OSError, AttributeError):
            log.exception("Could not open %s", target)
            return f"I couldn't open {name}."
        log.info("Opened %s", target)
        return f"Opening {name}."
