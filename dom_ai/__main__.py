"""Command line for Dominant AI.

  python3 -m dom_ai serve   [--model PROFILE]        start the local model server (foreground)
  python3 -m dom_ai status  [--model PROFILE]        is the model reachable?
  python3 -m dom_ai models                           list model profiles
  python3 -m dom_ai chat    SPACE [--model PROFILE] [--transcript FILE]
  python3 -m dom_ai prompt  SPACE [--mode interview] print Kubla Khan's instructions for SPACE
  python3 -m dom_ai web     [--port 8765] [--model PROFILE] [--space NAME]   one-page web app at http://127.0.0.1:8765/

SPACE is a KINK_SPACE file, e.g. kink_space/spaces/chabi.json.
PROFILE defaults to "active" in dom_ai/config/models.json (or $DOM_AI_MODEL).
"""
from __future__ import annotations

import argparse
import sys

from . import runtime
from .llm import ModelError, get_profile, load_config, load_model
from .persona import interview_prompt, system_prompt
from .session import Session
from .space import dom_address, load_catalog, load_space, play_scope


def cmd_models(_args) -> int:
    cfg = load_config()
    for name, p in cfg["profiles"].items():
        mark = "*" if name == cfg["active"] else " "
        print(f"{mark} {name:24} {p['backend']:18} {p.get('model', '')}")
        if p.get("notes"):
            print(f"    {p['notes']}")
    return 0


def cmd_status(args) -> int:
    name, _ = get_profile(args.model)
    ok, detail = load_model(args.model).health()
    print(f"{name}: {'OK' if ok else 'NOT READY'} - {detail}")
    return 0 if ok else 1


def cmd_serve(args) -> int:
    try:
        return runtime.serve(args.model)
    except ModelError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


def cmd_prompt(args) -> int:
    space = load_space(args.space)
    if args.mode == "interview":
        print(interview_prompt(space, load_catalog()))
    else:
        print(system_prompt(space, play_scope(space, load_catalog())))
    return 0


def cmd_web(args) -> int:
    from . import web
    return web.run(args.port, args.model, args.space)


def cmd_chat(args) -> int:
    session = Session(args.space, profile=args.model, transcript_path=args.transcript, mode=args.mode)
    ok, detail = session.model.health()
    if not ok:
        print(f"The model isn't ready ({detail}).\nStart it in another terminal with: python3 -m dom_ai serve")
        return 1
    dom = session.space.get("dom", {}).get("name", "Kubla Khan")
    you = dom_address(session.space)
    print("(Type your messages. /quit to leave.)\n")
    for out in session.open():
        _show(out, dom)
    while True:
        try:
            text = input("\nYou: ")
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if text.strip().lower() in ("/quit", "/exit"):
            break
        print(f"({you} is typing...)", end="\r", flush=True)
        for out in session.respond(text):
            _show(out, dom)
    return 0


def _show(out, dom: str) -> None:
    if out.kind == "verse":
        print(out.text + "\n")
    elif out.kind == "notice":
        print(out.text)
    else:
        print(f"{dom}: {out.text}" + " " * 10)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python3 -m dom_ai", description="Dominant AI: Kubla Khan")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("serve", "status"):
        s = sub.add_parser(name)
        s.add_argument("--model", help="model profile name")
    sub.add_parser("models")
    s = sub.add_parser("prompt")
    s.add_argument("space")
    s.add_argument("--mode", choices=("play", "interview"), default="play")
    s = sub.add_parser("web")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--space", help="KINK_SPACE to select when the page opens, e.g. wren")
    s.add_argument("--model", help="model profile name")
    s = sub.add_parser("chat")
    s.add_argument("space")
    s.add_argument("--model", help="model profile name")
    s.add_argument("--transcript", help="append the conversation to this .jsonl file (kept local)")
    s.add_argument("--mode", choices=("play", "interview"), default="play")
    args = p.parse_args(argv)
    return {"serve": cmd_serve, "status": cmd_status, "models": cmd_models,
            "prompt": cmd_prompt, "chat": cmd_chat, "web": cmd_web}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
