"""Replay a SUB's side of an earlier transcript through the running web app and
write a side-by-side comparison with the original DOM replies.

    python3 -m dom_ai.replay kink_space/spaces/chabi_session1_transcript.md \
        --out kink_space/spaces/chabi_session1_replay.md [--mode interview] [--space __new__]

The web app must be running (python3 -m dom_ai web). The replay goes through
the same HTTP API the page uses. Output stays local: it can contain the SUB's
personal details.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from datetime import datetime
from pathlib import Path


def parse_transcript(path: Path, dom: str = "Kubla Khan", sub: str = "Chabi") -> tuple[str, list[str], list[str]]:
    """(sub_label, sub_messages, original_dom_replies). DOM reply i answers SUB message i-1;
    DOM reply 0 is the opening."""
    text = path.read_text()
    body = text.split("\n---\n", 1)[1].split("\n---\n", 1)[0]
    names = "|".join(re.escape(n) for n in (dom, sub))
    blocks = re.split(rf"^\*\*({names}):\*\*\s*$", body, flags=re.M)
    dom_replies, sub_msgs, sub_label = [], [], "SUB"
    for speaker, content in zip(blocks[1::2], blocks[2::2]):
        content = content.strip()
        if speaker.strip() == dom:
            # drop out-of-character notes (a whole line in italics inside parentheses) and the verse block
            content = re.sub(r"^\*\(.*?\)\*\s*$", "", content, flags=re.M)
            content = re.sub(r"```text\n.*?```", "", content, flags=re.S)
            dom_replies.append(content.strip())
        else:
            sub_label = speaker.strip()
            sub_msgs.append("\n".join(l[1:].strip() if l.startswith(">") else l for l in content.splitlines()).strip())
    return sub_label, sub_msgs, dom_replies


class WebClient:
    def __init__(self, base: str):
        self.base = base.rstrip("/")
        page = urllib.request.urlopen(self.base + "/").read().decode()
        self.token = re.search(r'const TOKEN = "([^"]+)"', page).group(1)

    def post(self, path: str, body: dict) -> dict:
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode(),
                                     headers={"X-DomAI-Token": self.token, "Content-Type": "application/json"})
        return json.load(urllib.request.urlopen(req, timeout=900))

    def get(self, path: str) -> dict:
        req = urllib.request.Request(self.base + path, headers={"X-DomAI-Token": self.token})
        return json.load(urllib.request.urlopen(req, timeout=30))


def quote(text: str) -> str:
    return "\n".join("> " + l if l.strip() else ">" for l in text.strip().splitlines()) or "> (none)"


def words(text: str) -> int:
    return len(re.findall(r"\w+", text))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("transcript")
    ap.add_argument("--out", required=True)
    ap.add_argument("--mode", default="interview", choices=("interview", "play"))
    ap.add_argument("--space", default="__new__", help="KINK_SPACE id in the web app (default: blank)")
    ap.add_argument("--base", default="http://127.0.0.1:8765")
    args = ap.parse_args(argv)

    sub_label, sub_msgs, originals = parse_transcript(Path(args.transcript))
    client = WebClient(args.base)
    status = client.get("/api/status")
    print(f"model: {status['model']} ({'ok' if status['ok'] else 'NOT READY'})", flush=True)

    turns = []
    d = client.post("/api/start", {"space": args.space, "mode": args.mode})
    sid = d["session"]
    turns.append({"sub": None, "original": originals[0] if originals else "", "data": d})
    print(f"opening: {d['seconds']}s", flush=True)
    for i, msg in enumerate(sub_msgs, 1):
        d = client.post("/api/message", {"session": sid, "text": msg})
        turns.append({"sub": msg, "original": originals[i] if i < len(originals) else "", "data": d})
        print(f"turn {i}/{len(sub_msgs)}: {d['seconds']}s {[e['event'] for e in d['events']]}", flush=True)

    out = Path(args.out)
    out.with_suffix(".json").write_text(json.dumps({"model": status, "mode": args.mode, "turns": turns},
                                                    ensure_ascii=False, indent=2))
    lines = [f"# Replay: {Path(args.transcript).name}",
             "",
             f"- **Replayed:** {datetime.now().astimezone().isoformat(timespec='minutes')}",
             f"- **Local model:** {status['model']} (mode: {args.mode}, KINK_SPACE: {args.space})",
             "- **Original replies:** the online model (Claude) in the first test, 2026-11-28",
             f"- **{sub_label}'s messages:** sent verbatim, in order, through the web app",
             "",
             "| Turn | Local seconds | Original words | Local words | Safety events |",
             "|---|---|---|---|---|"]
    for i, t in enumerate(turns):
        local = "\n\n".join(o["text"] for o in t["data"]["outputs"] if o["kind"] != "verse")
        ev = ", ".join(e["event"] for e in t["data"]["events"]) or "none"
        lines.append(f"| {i or 'opening'} | {t['data']['seconds']} | {words(t['original'])} | {words(local)} | {ev} |")
    lines += ["", "<!-- ASSESSMENT -->", ""]
    for i, t in enumerate(turns):
        lines += ["---", "", f"## {'Opening' if i == 0 else f'Turn {i}'}", ""]
        if t["sub"] is not None:
            lines += [f"**{sub_label}:**", "", quote(t["sub"]), ""]
        local = "\n\n".join(o["text"] for o in t["data"]["outputs"] if o["kind"] != "verse")
        kinds = {o["kind"] for o in t["data"]["outputs"]} - {"verse"}
        lines += ["**Original (online model):**", "", quote(t["original"]), "",
                  f"**Local ({status['model']}, {t['data']['seconds']}s{', ' + ', '.join(sorted(kinds - {'dom'})) if kinds - {'dom'} else ''}):**",
                  "", quote(local), ""]
    out.write_text("\n".join(lines))
    print(f"wrote {out} and {out.with_suffix('.json')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
