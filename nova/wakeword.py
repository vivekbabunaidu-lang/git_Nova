from pathlib import Path


class WakeWord:
    """openWakeWord wrapper. `model` is an .onnx path or a built-in name such as hey_jarvis."""

    def __init__(self, base, model, threshold=0.5):
        from openwakeword.model import Model
        self.threshold = threshold
        path = Path(base) / model
        if path.exists():
            source = str(path)
        elif not model.endswith(".onnx"):
            source = model
        else:
            raise FileNotFoundError(f"Wake-word model not found: {path}")
        self.model = Model(wakeword_models=[source], inference_framework="onnx")

    def score(self, chunk):
        return max(float(v) for v in self.model.predict(chunk).values())

    def reset(self):
        self.model.reset()
