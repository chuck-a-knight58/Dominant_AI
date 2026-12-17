"""Runs inside Kokoro's own Python environment, started by kokoro.py. Not imported by the app.

Reads one JSON request per line on stdin: {"text", "voice", "lang", "speed"}.
Writes one JSON line, {"bytes": N} or {"error": "..."}, then N bytes of WAV audio.
Audio never touches the disk. Ends when the app closes stdin.
"""
import io
import json
import os
import sys
import wave

out = os.fdopen(os.dup(1), "wb")
os.dup2(2, 1)   # anything a library prints must not get mixed into the audio

import numpy as np  # noqa: E402
from kokoro_onnx import Kokoro  # noqa: E402

kokoro = Kokoro(sys.argv[1], sys.argv[2])
for line in sys.stdin.buffer:
    try:
        req = json.loads(line)
        samples, rate = kokoro.create(req["text"], voice=req["voice"], speed=req["speed"], lang=req["lang"])
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
        data, head = buf.getvalue(), None
    except Exception as e:
        data, head = b"", {"error": type(e).__name__}   # never the text itself
    out.write(json.dumps(head or {"bytes": len(data)}).encode() + b"\n" + data)
    out.flush()
