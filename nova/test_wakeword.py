import sounddevice as sd
import numpy as np
from scipy.signal import resample_poly
from openwakeword.model import Model

print("NEW SCRIPT")
model = Model(wakeword_models=["hey_jarvis"], inference_framework="onnx")

with sd.InputStream(device=9, samplerate=48000, channels=2, dtype="int16", blocksize=3840) as stream:
    print("Say Hey Jarvis. Ctrl+C to stop.")
    while True:
        data, _ = stream.read(3840)
        audio = resample_poly(data[:, 0].astype(np.float32), 1, 3)
        audio = np.clip(audio, -32768, 32767).astype(np.int16)
        rms = np.sqrt(np.mean(audio.astype(np.float32) ** 2))
        score = float(model.predict(audio)["hey_jarvis"])
        print(f"RMS {rms:7.0f}   score {score:.3f}", end="\r" if score < 0.5 else "   DETECTED\n")