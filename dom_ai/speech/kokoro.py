"""Kokoro-82M, a small local voice model. ./setup_voice.sh installs it.

It needs Python packages the app doesn't, so it runs as a helper process in its own
environment. The helper starts with the first spoken reply (about 0.9 GB of memory),
stays ready for the next one, and ends with the app.
"""
from __future__ import annotations

import atexit
import json
import subprocess
import threading
import zipfile
from pathlib import Path

from .base import SpeechEngine, SpeechError, Voice

WORKER = Path(__file__).resolve().parent / "kokoro_worker.py"
ACCENTS = {"a": ("US", "en-us"), "b": ("UK", "en-gb")}   # first letter of a voice id
GENDERS = {"f": "female", "m": "male"}                   # second letter


class KokoroEngine(SpeechEngine):
    label = "Kokoro"
    setup_hint = "Kokoro isn't installed, so the Mac voices are in use. Run ./setup_voice.sh, then restart the app."

    def __init__(self, model_dir: str, base_speed: float = 1.0, timeout_s: float = 90, **kw):
        super().__init__(**kw)
        self.dir = Path(model_dir).expanduser()
        self.model, self.voice_file = self.dir / "kokoro-v1.0.onnx", self.dir / "voices-v1.0.bin"
        self.python = self.dir / "venv" / "bin" / "python"
        self.base_speed, self.timeout_s = base_speed, timeout_s
        self.proc: subprocess.Popen | None = None
        self.lock = threading.Lock()
        atexit.register(self.close)

    def voices(self) -> list[Voice]:
        if not (self.python.exists() and self.model.exists() and self.voice_file.exists()):
            return []
        try:
            with zipfile.ZipFile(self.voice_file) as z:
                ids = sorted(n.removesuffix(".npy") for n in z.namelist())
        except (OSError, zipfile.BadZipFile):
            return []
        return [Voice(i, i[3:].capitalize(), GENDERS[i[1]], ACCENTS[i[0]][0])
                for i in ids if i[0] in ACCENTS and i[1] in GENDERS and i[2] == "_"]

    def synthesize(self, text: str, voice: str, speed: float = 1.0) -> bytes:
        if voice not in {v.id for v in self.voices()}:
            raise SpeechError("that voice isn't installed")
        req = {"text": text.replace("\n", " "), "voice": voice, "lang": ACCENTS[voice[0]][1],
               "speed": round(self.base_speed * speed, 3)}
        with self.lock:
            if self.proc is None or self.proc.poll() is not None:
                self.proc = self._start()
            proc = self.proc
            timer = threading.Timer(self.timeout_s, proc.kill)   # a stuck helper is ended, not waited for
            timer.start()
            try:
                proc.stdin.write(json.dumps(req).encode() + b"\n")
                proc.stdin.flush()
                head = json.loads(proc.stdout.readline() or b"{}")
                audio = proc.stdout.read(head.get("bytes", 0))
            except (OSError, ValueError) as e:
                self._stop()
                raise SpeechError("the voice helper stopped") from e
            finally:
                timer.cancel()
            if "error" in head:
                raise SpeechError(f"Kokoro: {head['error']}")
            if not audio or len(audio) != head["bytes"]:
                self._stop()
                raise SpeechError("the voice helper stopped")
            return audio

    def _start(self) -> subprocess.Popen:
        try:
            return subprocess.Popen([str(self.python), "-I", str(WORKER), str(self.model), str(self.voice_file)],
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError as e:
            raise SpeechError("the voice helper couldn't start") from e

    def _stop(self) -> None:
        proc, self.proc = self.proc, None
        if proc:
            proc.kill()
            proc.wait()
            for pipe in (proc.stdin, proc.stdout):
                try:
                    pipe.close()
                except OSError:
                    pass

    def close(self) -> None:
        self._stop()
