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

    # Long-term memory: facts the user asked NOVA to keep, and search of old chats.
    def _facts_db(self):
        db = sqlite3.connect(self.path)
        db.execute("""CREATE TABLE IF NOT EXISTS facts (
            id INTEGER PRIMARY KEY AUTOINCREMENT, fact TEXT UNIQUE NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")
        return db

    def add_fact(self, fact):
        with self._facts_db() as db:
            db.execute("INSERT OR REPLACE INTO facts(fact) VALUES (?)", (fact,))

    def get_facts(self, limit=40):
        """Newest facts, oldest first, as (fact, date saved)."""
        with self._facts_db() as db:
            rows = db.execute("SELECT fact, date(created_at, 'localtime') FROM facts "
                              "ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return list(reversed(rows))

    def forget(self, words=None):
        """Deletes facts and old messages containing all the words. None removes the last fact.
        Returns the number of facts removed."""
        with self._facts_db() as db:
            if words is None:
                return db.execute("DELETE FROM facts WHERE id = (SELECT MAX(id) FROM facts)").rowcount
            where = " AND ".join(["LOWER({}) LIKE ?"] * len(words))
            args = [f"%{w}%" for w in words]
            count = db.execute("DELETE FROM facts WHERE " + where.format(*["fact"] * len(words)),
                               args).rowcount
            db.execute("DELETE FROM messages WHERE " + where.format(*["content"] * len(words)), args)
        return count

    def forget_all(self):
        with self._facts_db() as db:
            db.execute("DELETE FROM facts")
            db.execute("DELETE FROM messages")

    def recall(self, words, skip_recent=12, limit=3):
        """Older exchanges that share words with the question, as (date, question, answer)."""
        if not words:
            return []
        with sqlite3.connect(self.path) as db:
            rows = db.execute("SELECT role, content, date(created_at, 'localtime') FROM messages "
                              "WHERE role IN ('user', 'assistant') ORDER BY id").fetchall()
        rows = rows[:-skip_recent] if skip_recent else rows
        found = []
        for i, (role, content, day) in enumerate(rows[:-1]):
            if role == "user" and rows[i + 1][0] == "assistant":
                score = len(words & set(content.lower().replace("?", " ").replace(".", " ")
                                        .replace(",", " ").split()))
                if score >= min(2, len(words)):
                    found.append((score, i, day, content, rows[i + 1][1][:300]))
        return [f[2:] for f in sorted(found, reverse=True)[:limit]]
