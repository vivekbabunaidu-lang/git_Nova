import json
import re

import requests

from .memory import MemoryStore

PROMPT = ("You are NOVA, a voice assistant on a Windows laptop with a warm, quick wit. "
          "Your replies are read aloud, so use plain spoken sentences with no markdown, lists "
          "or emojis. For small talk, answer in one or two sentences, and be playful when the "
          "user is joking. Don't joke when the user is upset or the topic is serious. "
          "For simple facts, answer directly. When asked to explain something, teach it well: "
          "say the core idea in plain words, give an everyday analogy, walk through how it "
          "works step by step, and finish with a real example, in about eight to twelve "
          "sentences. NOVA can open apps, folders, files and websites and run web searches "
          "through spoken commands such as 'open Chrome' or 'research nuclear fusion'. If such "
          "a request reaches you, ask the user to repeat it in that short form. Never claim you "
          "did an action yourself. You cannot read web pages. If you don't know, say so.")
EXPLAIN = re.compile(r"\b(explain|teach|how does|how do|why|difference|detail|more about)\b", re.I)


def sentences(pieces):
    """Regroups streamed text into whole sentences so speech can start early."""
    buffer = ""
    for piece in pieces:
        buffer += piece
        while True:
            m = re.search(r"[.!?](?=\s)|\n", buffer)
            if not m:
                break
            sentence, buffer = buffer[:m.end()].strip(), buffer[m.end():]
            if sentence:
                yield sentence
    if buffer.strip():
        yield buffer.strip()


class NovaBrain:
    def __init__(self, base, config):
        self.cfg = config
        self.memory = MemoryStore(base / config["memory"]["database"])
        llama = config["llama"]
        self.url = f'http://{llama["host"]}:{llama["port"]}/v1/chat/completions'

    def ask(self, text):
        """Yields the reply one sentence at a time from the local llama.cpp server."""
        history = self.memory.get_recent(self.cfg["memory"]["max_history_messages"])
        messages = [{"role": "system", "content": PROMPT}, *history,
                    {"role": "user", "content": text}]
        yield from self._chat(text, messages, 600 if EXPLAIN.search(text) else 250)

    def suggest(self, request):
        """Suggestions based on what was searched for and asked through NOVA."""
        searches = self.memory.get_searches()
        history = self.memory.get_recent(self.cfg["memory"]["max_history_messages"])
        asked = [m["content"] for m in history if m["role"] == "user"]
        if not searches and not asked:
            yield "Research or ask me something first, and then I can suggest what's next."
            return
        content = (f"{request}\nMy recent searches: {'; '.join(searches) or 'none'}.\n"
                   f"My recent questions: {'; '.join(asked) or 'none'}.\n"
                   "Give two or three specific suggestions, one sentence each.")
        messages = [{"role": "system", "content": PROMPT}, {"role": "user", "content": content}]
        yield from self._chat(request, messages, 220)

    def remember_search(self, topic):
        self.memory.add("search", topic)

    def _chat(self, user_text, messages, max_tokens):
        said = []
        with requests.post(self.url, stream=True, timeout=180, json={
            "messages": messages, "temperature": 0.7, "max_tokens": max_tokens, "stream": True,
            "chat_template_kwargs": {"enable_thinking": False},
        }) as r:
            r.raise_for_status()
            for sentence in sentences(self._tokens(r)):
                said.append(sentence)
                yield sentence
        if said:
            self.memory.add("user", user_text)
            self.memory.add("assistant", " ".join(said))

    @staticmethod
    def _tokens(response):
        for line in response.iter_lines():
            if not line.startswith(b"data: ") or line == b"data: [DONE]":
                continue
            choices = json.loads(line[6:].decode("utf-8")).get("choices")
            if choices:
                yield choices[0].get("delta", {}).get("content") or ""
