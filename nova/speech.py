import logging

import numpy as np

log = logging.getLogger("nova.speech")


class Speech:
    def __init__(self, base, config):
        self.voice_model = base / config["voice"]["model"]
        self.voice_config = base / config["voice"]["config"]
        self._engine = None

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
            sd.play(audio, samplerate=chunks[0].sample_rate, blocking=True)
