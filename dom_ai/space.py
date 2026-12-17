"""Read a SUB's KINK_SPACE and work out what Kubla Khan may and may not do.

All decisions about what is in or out of play are made here, in code, from the
KINK_SPACE and the catalog. The model is told the result; the safety layer
enforces it.
"""
from __future__ import annotations

import importlib.util
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import profile

KINK_SPACE_DIR = Path(__file__).resolve().parent.parent / "kink_space"
CATALOG_PATH = KINK_SPACE_DIR / "kink_catalog.json"
NEVER_REMOTE = re.compile(r"never (be directed|direct it) remotely", re.IGNORECASE)
PLAYABLE_MODES = ("remote", "self")
OPEN_STATUSES = ("complete", "in_progress")


def _load_build_module():
    spec = importlib.util.spec_from_file_location("kink_space_build", KINK_SPACE_DIR / "build.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


build = _load_build_module()


@dataclass
class ScopeItem:
    id: str
    name: str
    mode: str
    receiving: str | None  # rating key
    giving: str | None
    caution: str = ""
    note: str = ""         # what she wrote about it on the rating form


@dataclass
class PlayScope:
    """What may happen in play, worked out from the KINK_SPACE."""
    scene_ready: bool
    missing_for_scene: list[str]
    core: list[ScopeItem] = field(default_factory=list)        # Interested or higher
    supporting: list[ScopeItem] = field(default_factory=list)  # Indifferent: supporting element only
    ask_first: list[ScopeItem] = field(default_factory=list)   # Soft limits
    blocked: list[ScopeItem] = field(default_factory=list)     # withheld, hard limits, never-remote
    held: list[ScopeItem] = field(default_factory=list)        # flagged for her health; waiting for her decision
    next_topic: str | None = None
    deferred_topics: list[str] = field(default_factory=list)


def load_catalog() -> dict:
    return json.loads(CATALOG_PATH.read_text())


def load_space(path: str | Path) -> dict:
    return json.loads(Path(path).read_text())


def rating_values(catalog: dict) -> dict[str, int]:
    return {r["key"]: r["value"] for r in catalog["rating_scale"]}


def catalog_items(catalog: dict) -> dict[str, dict]:
    return {i["id"]: i for c in catalog["categories"] for i in c["items"]}


def sub_display_name(space: dict) -> str:
    sub = space.get("sub", {})
    return (sub.get("address") or {}).get("preferred") or sub.get("name") or "Chabi"


def dom_display_name(space: dict) -> str:
    """What the SUB calls the DOM, for labels: her chosen name, else the DOM's own."""
    return space.get("dom", {}).get("honorifics", {}).get("preferred") or space.get("dom", {}).get("name") or "Kubla Khan"


def dom_gender(space: dict) -> str:
    """"male" or "female", as the SUB chose. Male until she says otherwise."""
    return "female" if space.get("dom", {}).get("gender") == "female" else "male"


def set_dom_gender(space: dict, catalog: dict, gender: str) -> None:
    """Record her choice and swap the salutations the DOM answers to. Names she made up are kept;
    a standard title that belongs to the other list ("Sir" for a woman) is cleared."""
    if gender not in ("male", "female"):
        raise ValueError("gender must be male or female")
    dom = space.setdefault("dom", {})
    hon = dom.setdefault("honorifics", {})
    dom["gender"] = gender
    hon["accepted"] = list(catalog["dom"]["female_honorifics" if gender == "female" else "honorifics"])
    usable = {n.lower() for n in hon["accepted"] + hon.get("custom", [])}
    if hon.get("preferred") and hon["preferred"].lower() not in usable:
        hon["preferred"] = None


def dom_address(space: dict) -> str:
    hon = space.get("dom", {}).get("honorifics", {})
    return hon.get("preferred") or ("Ma'am" if dom_gender(space) == "female" else "Sir")


def play_scope(space: dict, catalog: dict | None = None) -> PlayScope:
    catalog = catalog or load_catalog()
    values = rating_values(catalog)
    cat_items = catalog_items(catalog)
    withheld = {w["id"] for w in space.get("withheld_items", [])}
    later = {d["id"] for d in space.get("interview", {}).get("deferred", []) if d.get("scope") == "item"}
    waiting = profile.undecided(space)
    ready, missing = build.scene_readiness(catalog, space)
    phase, next_cid = build.next_category(catalog, space)
    names = {c["id"]: c["name"] for c in space["categories"]}
    scope = PlayScope(scene_ready=ready, missing_for_scene=missing,
                      next_topic=names.get(next_cid) if next_cid else None,
                      deferred_topics=[names.get(d["id"], d["id"]) for d in space.get("interview", {}).get("deferred", [])
                                       if d.get("scope") == "category"])

    for cat in space["categories"]:
        for item in cat["items"]:
            meta = cat_items.get(item["id"], {})
            caution = meta.get("caution", "") or ""
            si = ScopeItem(item["id"], item["name"], item.get("mode", meta.get("mode", "")),
                           item.get("receiving"), item.get("giving"), caution,
                           " ".join((item.get("notes") or "").split()))
            rated = [r for r in (si.receiving, si.giving) if r]
            if (item["id"] in withheld or "hard_limit" in rated
                    or NEVER_REMOTE.search(caution)):
                scope.blocked.append(si)
                continue
            if cat.get("status") not in OPEN_STATUSES or si.mode not in PLAYABLE_MODES or not rated or item["id"] in later:
                continue  # unrated, deferred (even if rated before), declined or in-person: simply not in play
            if item["id"] in waiting:
                scope.held.append(si)
            elif "soft_limit" in rated:
                scope.ask_first.append(si)
            elif max(values[r] for r in rated) >= values["interested"]:
                scope.core.append(si)
            elif max(values[r] for r in rated) == values["indifferent"]:
                scope.supporting.append(si)

    for c in space.get("custom_items", []):
        if c.get("id") in withheld:
            continue
        si = ScopeItem(c.get("id", ""), c.get("name", ""), c.get("mode", ""), c.get("receiving"), c.get("giving"))
        rated = [r for r in (si.receiving, si.giving) if r]
        if "hard_limit" in rated:
            scope.blocked.append(si)
        elif rated and si.mode in PLAYABLE_MODES:
            (scope.ask_first if "soft_limit" in rated else scope.core).append(si)
    return scope


def name_phrases(name: str) -> list[str]:
    """Phrases to look for in a reply when an item is blocked: the item name and
    its slash-separated alternatives, without parentheticals. Single words are
    left out (too many false alarms); safety.json covers the important ones."""
    base = re.sub(r"\([^)]*\)", "", name).strip().lower()
    phrases = [p.strip(" -&,") for p in re.split(r"\s*/\s*", base)]
    return [p for p in phrases if len(p.split()) >= 2]
