import logging
import re
import threading
from collections import deque
from difflib import SequenceMatcher
from math import gcd

import numpy as np
import sounddevice as sd
from scipy.signal import resample_poly

from .commands import strip_lead_in
from .speech import Speech

log = logging.getLogger("nova.audio")
IDLE = "Say Hey Nova"
RATE = 16000
CHUNK = 1280  # 80 ms, the frame size openWakeWord expects
CHUNK_SECONDS = CHUNK / RATE


def to_16k(block, device_rate):
    """First channel of an int16 block, resampled to 16 kHz int16."""
    mono = block[:, 0].astype(np.float32)
    if device_rate != RATE:
        g = gcd(RATE, device_rate)
        mono = resample_poly(mono, RATE // g, device_rate // g)
    return np.clip(mono, -32768, 32767).astype(np.int16)


def level(chunk):
    return float(np.sqrt(np.mean(chunk.astype(np.float32) ** 2))) / 32768


class Recorder:
    """Collects one spoken command and stops when the speaker goes quiet."""

    def __init__(self, noise_floor, max_seconds=12, silence_seconds=1.0, start_seconds=5):
        self.threshold = max(noise_floor * 3, 0.008)
        self.max_chunks = int(max_seconds / CHUNK_SECONDS)
        self.silence_chunks = int(silence_seconds / CHUNK_SECONDS)
        self.start_chunks = int(start_seconds / CHUNK_SECONDS)
        self.chunks = []
        self.quiet = 0
        self.voiced = 0
        self.peak = 0.0

    def add(self, chunk):
        """Returns True when recording is finished."""
        self.chunks.append(chunk)
        loudness = level(chunk)
        self.peak = max(self.peak, loudness)
        # Anything far quieter than the speaker counts as silence, even in a noisy room.
        if loudness >= max(self.threshold, 0.2 * self.peak):
            self.voiced += 1
            self.quiet = 0
        else:
            self.quiet += 1
        count = len(self.chunks)
        if self.voiced < 3:
            return count >= self.start_chunks
        return self.quiet >= self.silence_chunks or count >= self.max_chunks

    def audio(self):
        if self.voiced < 3:
            return None
        return np.concatenate(self.chunks).astype(np.float32) / 32768


END_PHRASES = {"", "stop", "thank you", "thanks", "that's all", "nothing", "bye", "go to sleep"}
EXIT_PHRASES = {"exit", "exit nova", "close nova", "quit nova", "shut down nova", "goodbye nova"}
NAMES = ("nova", "hanoa", "anova", "innova")


def after_name(text):
    """For "Hey Nova, open Chrome" returns "open Chrome". Returns None if the name is absent."""
    m = re.match(r"\W*(?:(?:hey|hi|hello|ok|okay|a)\b\W*)?([a-z]+)\b\W*(.*)", text, re.I | re.S)
    if not m:
        return None
    word = m.group(1).lower()
    if word in NAMES or SequenceMatcher(None, word, "nova").ratio() >= 0.75:
        return m.group(2).strip()
    return None


class AudioListener:
    def __init__(self, base, cfg, brain, commands, orb):
        self.base, self.cfg, self.brain = base, cfg, brain
        self.commands, self.orb = commands, orb
        self.stop_event = threading.Event()
        self.paused = threading.Event()
        self.talk_now = threading.Event()
        self.busy = threading.Event()
        self.stop_talking = threading.Event()
        self.follow_up = False
        self.speech = Speech(base, cfg)
        self._whisper = None
        self._whisper_lock = threading.Lock()

    def start(self):
        threading.Thread(target=self._load_whisper, daemon=True).start()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def stop(self):
        """Closes playback and the microphone before Python exits, to avoid a native crash."""
        self.stop_event.set()
        self.stop_talking.set()
        try:
            sd.stop()
        except Exception:
            log.exception("Could not stop playback")
        self.thread.join(timeout=2)

    def _load_whisper(self):
        with self._whisper_lock:
            if self._whisper is None:
                from faster_whisper import WhisperModel
                sr = self.cfg["speech_recognition"]
                self._whisper = WhisperModel(sr["whisper_model"], device=sr["device"],
                                             compute_type=sr["compute_type"])
        return self._whisper

    def _loop(self):
        try:
            self._listen()
        except Exception:
            log.exception("Microphone loop stopped")
            self.orb.set_status("Mic error - see logs")

    def _listen(self):
        audio_cfg = self.cfg["audio"]
        device = audio_cfg.get("input_device")
        info = sd.query_devices(device, "input")
        device_rate = int(info["default_samplerate"])
        channels = min(2, info["max_input_channels"])
        block = device_rate * CHUNK // RATE
        silent_wait = audio_cfg.get("follow_up_seconds", 7)
        max_seconds = max(audio_cfg.get("command_timeout_seconds", 15), 15)

        def recorder_for(floor):
            return Recorder(floor, max_seconds, audio_cfg.get("silence_seconds", 1.0), silent_wait)

        recorder, needs_name = None, True
        was_busy = False
        skip = 0
        floor = 0.003
        levels = deque(maxlen=50)    # last 4 s, for the noise floor
        preroll = deque(maxlen=6)    # keeps the start of "Hey Nova"
        log.info("Mic: %s at %d Hz", info["name"], device_rate)
        self.orb.set_status(IDLE)

        with sd.InputStream(device=device, samplerate=device_rate, channels=channels,
                            dtype="int16", blocksize=block) as stream:
            while not self.stop_event.is_set():
                data, _ = stream.read(block)
                if self.busy.is_set():  # ignore NOVA's own voice
                    was_busy = True
                    continue
                if was_busy:
                    was_busy, skip = False, 4  # let the speaker's echo die away
                    preroll.clear()
                if skip:
                    skip -= 1
                    continue
                if self.follow_up and not self.paused.is_set():
                    self.follow_up = False
                    recorder, needs_name = recorder_for(floor), False
                    self.orb.set_status("Listening")
                chunk = to_16k(data, device_rate)
                if self.talk_now.is_set():
                    self.talk_now.clear()
                    recorder, needs_name = recorder_for(floor), False
                    self.orb.set_status("Listening")

                if recorder:
                    if recorder.add(chunk):
                        audio, recorder = recorder.audio(), None
                        if audio is None:  # nobody spoke
                            self.orb.set_status(IDLE)
                            continue
                        self.busy.set()
                        threading.Thread(target=self._respond, args=(audio, needs_name),
                                         daemon=True).start()
                    continue

                rms = level(chunk)
                floor = float(np.percentile(levels, 20)) if levels else 0.003
                levels.append(rms)
                preroll.append(chunk)
                if self.paused.is_set():
                    continue
                if rms >= max(floor * 3, 0.008):  # someone started speaking
                    recorder, needs_name = recorder_for(floor), True
                    for old in preroll:
                        recorder.add(old)
                    preroll.clear()

    def _transcribe(self, audio):
        segments, _ = self._load_whisper().transcribe(
            audio, language="en", vad_filter=True, beam_size=1,
            initial_prompt="Hey Nova, open Chrome. Nova, explain nuclear fusion.")
        return " ".join(s.text.strip() for s in segments).strip()

    def _say(self, sentence):
        self.orb.set_status("Speaking")
        self.speech.speak(sentence)

    def _respond(self, audio, needs_name):
        try:
            text = self._transcribe(audio)
            if needs_name:
                text = after_name(text)
                if text is None:
                    return  # not meant for NOVA: don't log or keep it
                if not text.strip(" .!?,"):
                    self._say("Yes?")
                    self.follow_up = True
                    return
            log.info("Heard: %s", text)
            plain = strip_lead_in(text.lower().strip(" .!?,"))
            if plain in EXIT_PHRASES:
                self._say("Goodbye.")
                self.orb.quit_requested.emit()
                return
            if plain in END_PHRASES:
                return
            self.orb.set_status("Thinking")
            self.stop_talking.clear()
            self._answer(text, plain)
            self.follow_up = not self.stop_talking.is_set()
        except Exception:
            log.exception("Could not answer")
            self.orb.set_status("Error - see logs")
        finally:
            self.busy.clear()
            if not self.follow_up:
                self.orb.set_status(IDLE)

    def _answer(self, text, plain):
        if re.search(r"\b(suggest|suggestions?|recommend)\b", plain):
            return self._speak_all(self.brain.suggest(text))
        reply = self.commands.handle(text)
        if not reply:
            return self._speak_all(self.brain.ask(text))
        self._say(reply)
        topic, self.commands.last_topic = self.commands.last_topic, None
        if topic:
            self.brain.remember_search(topic)
            self._speak_all(self.brain.suggest(f"Suggest what to look into next about {topic}."))

    def _speak_all(self, sentences):
        for sentence in sentences:
            if not self.stop_talking.is_set():
                self._say(sentence)  # keep reading the stream so the reply is still saved
