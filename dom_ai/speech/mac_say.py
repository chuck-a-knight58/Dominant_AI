"""The voices built into macOS, through the `say` command."""
from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .base import SpeechEngine, SpeechError, Voice

VOICE_LINE = re.compile(r"^(.+?)\s+([a-z]{2,3}_[A-Z0-9]+)\s+#")
NOVELTY = {"Albert", "Bad News", "Bahh", "Bells", "Boing", "Bubbles", "Cellos", "Good News", "Jester", "Organ",
           "Superstar", "Trinoids", "Whisper", "Wobble", "Zarvox"}


# macOS doesn't report gender through `say`, so known voices are listed here.
MALE = {"Aman", "Daniel", "Eddy", "Evan", "Fred", "Grandpa", "Junior", "Lee", "Nathan", "Oliver", "Ralph", "Reed",
        "Rishi", "Rocko", "Tom", "Aaron", "Alex", "Jamie"}
FEMALE = {"Allison", "Ava", "Fiona", "Flo", "Grandma", "Joelle", "Karen", "Kate", "Kathy", "Matilda", "Moira",
          "Nicky", "Noelle", "Samantha", "Sandy", "Serena", "Shelley", "Stephanie", "Susan", "Tara", "Tessa",
          "Veena", "Victoria", "Zoe"}


class MacSayEngine(SpeechEngine):
    label = "Mac voices"

    def __init__(self, rate: int = 160, language: str = "en", timeout_s: float = 60, **kw):
        super().__init__(**kw)
        self.rate, self.language, self.timeout_s = int(rate), language, timeout_s

    def voices(self) -> list[Voice]:
        """Asked each time, so a voice added in System Settings shows up on the next page load."""
        if not shutil.which("say"):
            return []
        try:
            out = subprocess.run(["say", "-v", "?"], capture_output=True, text=True, timeout=15).stdout
        except (OSError, subprocess.SubprocessError):
            return []
        found = {}
        for m in filter(None, map(VOICE_LINE.match, out.splitlines())):
            full, locale = m.groups()
            if locale.startswith(self.language + "_") and full not in NOVELTY:
                first = full.split(" (")[0]
                name = re.sub(r" \(English \(\w+\)\)$", "", full)   # keeps "(Premium)", "(Enhanced)"
                region = locale.split("_")[1]
                gender = "male" if first in MALE else "female" if first in FEMALE else "other"
                found[full] = Voice(full, name, gender, "UK" if region == "GB" else region)
        return [found[k] for k in sorted(found)]

    def synthesize(self, text: str, voice: str, speed: float = 1.0) -> bytes:
        if voice not in {v.id for v in self.voices()}:
            raise SpeechError("that voice isn't installed")
        # `say` can only write audio to a file: use a private folder that is deleted at once.
        with tempfile.TemporaryDirectory(prefix="dom_ai_speech_") as tmp:
            path = Path(tmp) / "reply.wav"
            cmd = ["say", "-v", voice, "-r", str(round(self.rate * speed)), "-o", str(path), "--data-format=LEI16@22050", "-f", "-"]
            try:
                # The text goes in on stdin, so it never shows up in the system's process list.
                r = subprocess.run(cmd, input=text.encode(), capture_output=True, timeout=self.timeout_s)
            except (OSError, subprocess.SubprocessError) as e:
                raise SpeechError(type(e).__name__) from e
            if r.returncode or not path.exists():
                raise SpeechError(r.stderr.decode(errors="replace").strip()[:200] or "say failed")
            return path.read_bytes()
