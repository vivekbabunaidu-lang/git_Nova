import json
import re
from datetime import datetime

import requests

from .commands import strip_lead_in
from .memory import MemoryStore

PROMPT = ("You are NOVA, a voice assistant on a Windows laptop with a warm, quick wit. "
          "Your replies are read aloud, so use plain spoken sentences with no markdown, lists "
          "or emojis. For small talk, answer in one or two sentences, and be playful when the "
          "user is joking. Don't joke when the user is upset or the topic is serious. "
          "For simple facts, answer directly. When asked to explain something, teach it well: "
          "say the core idea in plain words, give an everyday analogy, walk through how it "
          "works step by step, and finish with a real example, in about eight to twelve "
          "sentences. In discussions, share your own view, build on the user's ideas, say "
          "when you disagree, and sometimes end with one short question. NOVA can open apps, folders, files and websites and run web searches "
          "through spoken commands such as 'open Chrome' or 'research nuclear fusion'. If such "
          "a request reaches you, ask the user to repeat it in that short form. Never claim you "
          "did an action yourself. You cannot read web pages. If you don't know, say so.")
EXPLAIN = re.compile(r"\b(explain|teach|how does|how do|why|difference|detail|more about)\b", re.I)


STOPWORDS = set("a an and are about can could did do does for from have how i in is it me my of "
                "on or so tell that the this to was we what when where which who why will with "
                "would you your explain please again know".split())


def keywords(text):
    return {w for w in re.findall(r"[a-z0-9']+", text.lower()) if w not in STOPWORDS and len(w) > 2}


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

    def memory_command(self, text):
        """Handles "remember ...", "forget ..." and "what do you remember". Returns a reply
        or None. These never go to the language model, so they are exact."""
        said = text.strip(" .!?,")
        plain = strip_lead_in(said.lower())
        said = said[len(said) - len(plain):]  # same words, original capitals

        if re.fullmatch(r"(what do you (remember|know)( about me)?|what have you remembered)", plain):
            facts = [f for f, _ in self.memory.get_facts(10)]
            return "You told me: " + ". ".join(facts) + "." if facts else \
                "I haven't been asked to remember anything yet."
        if re.fullmatch(r"forget everything( about me)?", plain):
            self.memory.forget_all()
            return "Done. I've cleared everything I had saved."
        if re.fullmatch(r"forget (that|this|the last one)", plain):
            return "Forgotten." if self.memory.forget() else "There's nothing to forget."
        m = re.fullmatch(r"forget (?:that |about )?(.+)", plain)
        if m and keywords(m.group(1)):
            count = self.memory.forget(sorted(keywords(m.group(1))))
            return "Forgotten." if count else "I had no saved note about that."
        m = re.fullmatch(r"remember (?:that |this[:,]? )?(.+)", plain)
        if m:
            fact = said[-len(m.group(1)):]
            self.memory.add_fact(fact)
            return f"Okay, I'll remember that {fact}."
        if re.match(r"(my name is|call me|my favou?rite .+ is) ", plain):
            self.memory.add_fact(said)  # saved quietly; the model still replies
        return None

    def _system_prompt(self, text):
        prompt = PROMPT + f" Today is {datetime.now():%A, %d %B %Y}."
        facts = self.memory.get_facts()
        if facts:
            prompt += ("\nThe user asked you to remember these (their words, so 'I' and 'my' mean "
                       "the user). Use them only when relevant:\n"
                       + "\n".join(f"- {f} (saved {day})" for f, day in facts))
        old = self.memory.recall(keywords(text), self.cfg["memory"]["max_history_messages"])
        if old:
            prompt += "\nEarlier conversations that may be relevant:\n" + "\n".join(
                f"- {day}: the user asked '{q}' and you said '{a}'" for day, q, a in old)
        return prompt

    def _history(self, budget=5000):
        """Recent messages, trimmed so long explanations don't overflow the model's context."""
        kept, used = [], 0
        for m in reversed(self.memory.get_recent(self.cfg["memory"]["max_history_messages"])):
            used += len(m["content"])
            if used > budget:
                break
            kept.append(m)
        return kept[::-1]

    def ask(self, text):
        """Yields the reply one sentence at a time from the local llama.cpp server."""
        reply = self.memory_command(text)
        if reply:
            yield reply
            return
        history = self._history()
        messages = [{"role": "system", "content": self._system_prompt(text)}, *history,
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
        try:
            with requests.post(self.url, stream=True, timeout=180, json={
                "messages": messages, "temperature": 0.7, "max_tokens": max_tokens,
                "stream": True, "chat_template_kwargs": {"enable_thinking": False},
            }) as r:
                r.raise_for_status()
                for sentence in sentences(self._tokens(r)):
                    said.append(sentence)
                    yield sentence
        finally:  # also runs when interrupted, so NOVA remembers what it had said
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
