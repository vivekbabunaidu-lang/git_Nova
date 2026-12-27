import logging

import numpy as np

log = logging.getLogger("nova.speech")


def metallic(audio, rate):
    """Short echoes give a metal ring; playing slower lowers the pitch.
    Returns (audio, playback rate)."""
    x = audio.astype(np.float32)
    out = x.copy()
    for ms, gain in ((7, 0.55), (13, 0.35), (29, 0.2)):
        d = int(rate * ms / 1000)
        if d < len(x):
            out[d:] += gain * x[:-d]
    peak = np.abs(out).max()
    if peak > 0:
        out *= min(30000 / peak, 1.0)
    return out.astype(np.int16), int(rate * 0.86)


class Speech:
    def __init__(self, base, config):
        self.voice_model = base / config["voice"]["model"]
        self.voice_config = base / config["voice"]["config"]
        self.effect = config["voice"].get("effect", "metallic")
        self._engine = None
        self.cancelled = None  # event that cuts playback short

    def speak(self, text):
        if not self.voice_model.exists() or not self.voice_config.exists():
            log.warning("Piper voice missing. Reply was: %s", text)
            return
        import sounddevice as sd
        if self._engine is None:
            from piper import PiperVoice
            self._engine = PiperVoice.load(str(self.voice_model),
                                           config_path=str(self.voice_config))
        chunks = list(self._engine.synthesize(text))
        if chunks:
            audio = np.concatenate([c.audio_int16_array for c in chunks])
            rate = chunks[0].sample_rate
            if self.effect == "metallic":
                audio, rate = metallic(audio, rate)
            # Written in small pieces so an interruption takes effect almost at once.
            step = rate // 10
            with sd.OutputStream(samplerate=rate, channels=1, dtype="int16") as out:
                for start in range(0, len(audio), step):
                    if self.cancelled and self.cancelled.is_set():
                        out.abort()
                        break
                    out.write(audio[start:start + step])
