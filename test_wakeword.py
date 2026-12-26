import sounddevice as sd
import numpy as np
from openwakeword.model import Model

model = Model(wakeword_models=["hey_jarvis"])

print("Listening... Say Hey Jarvis!")
print("Press Ctrl+C to stop.")

while True:
    audio = sd.rec(
        4800,
        samplerate=48000,
        channels=2,
        dtype="int16",
        device=9
    )
    sd.wait()

    audio = audio[:, 0].astype(np.float32)
    audio = audio[::3].astype(np.int16)

    scores = model.predict(audio)
    print(scores)
