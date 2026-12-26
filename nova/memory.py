import sqlite3
from pathlib import Path

class MemoryStore:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = str(path)
        with sqlite3.connect(self.path) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                role TEXT NOT NULL, content TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")

    def add(self, role, content):
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT INTO messages(role, content) VALUES (?, ?)", (role, content))

    def get_recent(self, limit=12):
        with sqlite3.connect(self.path) as db:
            rows = db.execute(
                "SELECT role, content FROM messages WHERE role IN ('user', 'assistant') "
                "ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [{"role": r, "content": c} for r, c in reversed(rows)]

    def get_searches(self, limit=8):
        with sqlite3.connect(self.path) as db:
            rows = db.execute(
                "SELECT content FROM messages WHERE role = 'search' ORDER BY id DESC LIMIT ?",
                (limit,)).fetchall()
        return [r[0] for r in rows]
