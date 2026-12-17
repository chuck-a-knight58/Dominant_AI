#!/usr/bin/env python3
"""KINK_SPACE tooling (standard library only).

  python3 build.py                     compile source/ -> kink_catalog.json, then regenerate the template + KINK_CATALOG.md
  python3 build.py validate FILE       validate a filled-in KINK_SPACE against the catalog
  python3 build.py form FILE           write FILE's rating form (spaces/<name>_form.html) for the SUB to fill in
  python3 build.py import FILE ANSWERS merge a saved answers file from the form into the KINK_SPACE FILE
  python3 build.py summary FILE        print a DOM-facing summary (progress, deferred items, limits, likes)

Edit source/catalog.dsl (items) and source/meta.json (scale, sources, exclusions); never edit generated files.
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE_DSL = HERE / "source" / "catalog.dsl"
SOURCE_META = HERE / "source" / "meta.json"
CATALOG = HERE / "kink_catalog.json"
TEMPLATE = HERE / "kink_space_template.json"
CATALOG_MD = HERE / "KINK_CATALOG.md"
PAGE_TEMPLATE = HERE / "source" / "catalog_page.html"
FORM_TEMPLATE = HERE / "source" / "form_page.html"
CATALOG_HTML = HERE / "KINK_CATALOG.html"
GUIDE_MD = HERE / "CATALOG_GUIDE.md"
MODES = {"remote", "self", "in_person"}
MODE_TAG = {"remote": "R", "self": "S", "in_person": "P"}


MODE_CODES = {"r": "remote", "s": "self", "p": "in_person"}
NON_CATALOG_DEFERRABLE = {"dom.honorifics": "Salutation for the DOM", "sub.address": "What the DOM calls the SUB"}
CATEGORY_STATUSES = ("not_started", "in_progress", "complete", "declined", "deferred")


def ask_for(item):
    """Which ratings the interview asks for an item.

    once      non-directional: one answer, stored in giving and receiving
    receiving in-person directional kinks: only receiving is asked; giving stays null by design
    both      everything else
    """
    if not item["directional"]:
        return "once"
    return "receiving" if item["mode"] == "in_person" else "both"


def questions_for(item):
    return 2 if item["ask"] == "both" else 1


def slug(s):
    s = s.lower().replace("&", "and").replace("'", "")
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")[:48].rstrip("_")


def compile_source():
    """Parse source/catalog.dsl + source/meta.json into the catalog dict.

    DSL lines:  @ category_id | Category Name | description | gate question
                item name | mode[n] | description | caution
    mode: r=remote, s=self, p=in_person; trailing n = non-directional.
    """
    cats, cur, errors = [], None, []
    for lineno, raw in enumerate(SOURCE_DSL.read_text().splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("@"):
            parts = [p.strip() for p in line[1:].split("|")]
            if len(parts) != 4 or not all(parts):
                errors.append(f"catalog.dsl:{lineno}: category needs id | name | description | gate question")
                continue
            cid, name, desc, gate = parts
            cur = {"id": cid, "name": name, "description": desc, "gate_question": gate, "items": []}
            cats.append(cur)
            continue
        parts = [p.strip() for p in line.split("|")] + ["", "", ""]
        name, mode, desc, caution = parts[:4]
        if cur is None or not mode or mode[0] not in MODE_CODES or set(mode[1:]) - {"n"}:
            errors.append(f"catalog.dsl:{lineno}: bad line: {raw!r}")
            continue
        item = {"id": f"{cur['id']}.{slug(name)}", "name": name,
                "mode": MODE_CODES[mode[0]], "directional": "n" not in mode[1:]}
        if desc:
            item["description"] = desc
        if caution:
            item["caution"] = caution
        item["ask"] = ask_for(item)
        cur["items"].append(item)
    if errors:
        raise SystemExit("SOURCE ERRORS:\n  " + "\n  ".join(errors))
    meta = json.loads(SOURCE_META.read_text())
    return {**meta, "categories": cats}


def load_catalog():
    return json.loads(CATALOG.read_text())


def rating_keys(cat):
    return [r["key"] for r in cat["rating_scale"]]


def check_catalog(cat):
    errors, ids, cat_ids = [], set(), set()
    for c in cat["categories"]:
        if c["id"] in cat_ids:
            errors.append(f"duplicate category id {c['id']}")
        cat_ids.add(c["id"])
        for i in c["items"]:
            if i["id"] in ids:
                errors.append(f"duplicate item id {i['id']}")
            ids.add(i["id"])
            if not i["id"].startswith(c["id"] + "."):
                errors.append(f"{i['id']} not prefixed by its category {c['id']}")
            if i["mode"] not in MODES:
                errors.append(f"{i['id']}: bad mode {i['mode']}")
            if i.get("ask") != ask_for(i):
                errors.append(f"{i['id']}: ask should be {ask_for(i)}")
        if not c.get("gate_question"):
            errors.append(f"category {c['id']} has no gate_question")
    if not cat.get("dom", {}).get("name"):
        errors.append("meta.json: dom.name is required")
    if not cat.get("sub_defaults", {}).get("name"):
        errors.append("meta.json: sub_defaults.name is required")
    if not cat.get("startup_text"):
        errors.append("meta.json: startup_text is required")
    if not cat.get("dom", {}).get("honorifics"):
        errors.append("meta.json: dom.honorifics must list at least one salutation")
    if not cat.get("dom", {}).get("female_honorifics"):
        errors.append("meta.json: dom.female_honorifics must list at least one salutation")
    planned = [cid for ph in cat.get("interview_plan", {}).get("phases", []) for cid in ph["categories"]]
    for cid in set(planned) - cat_ids:
        errors.append(f"interview_plan references unknown category {cid}")
    for cid in cat_ids - set(planned):
        errors.append(f"category {cid} is not in the interview_plan")
    for cid, n in Counter(planned).items():
        if n > 1:
            errors.append(f"category {cid} appears {n} times in the interview_plan")
    grouped = [cid for g in cat.get("category_groups", []) for cid in g["categories"]]
    if cat.get("category_groups"):
        for cid in set(grouped) - cat_ids:
            errors.append(f"category_groups references unknown category {cid}")
        for cid in cat_ids - set(grouped):
            errors.append(f"category {cid} is not in any category_group")
        for cid, n in Counter(grouped).items():
            if n > 1:
                errors.append(f"category {cid} is in {n} category_groups")
    return errors


def build_guide(cat):
    """Markdown explanation of the catalog: drill-down, long-distance modes, in-person-only list."""
    cats = {c["id"]: c for c in cat["categories"]}
    items = [i for c in cat["categories"] for i in c["items"]]
    n = len(items)
    tot = Counter(i["mode"] for i in items)
    pct = lambda x, t: round(100 * x / t) if t else 0  # noqa: E731
    ex_cat = cats["bondage"]
    ex = next((i for i in ex_cat["items"] if i["name"].startswith("Gags (ball")), ex_cat["items"][0])
    ex_group = next(g for g in cat["category_groups"] if "bondage" in g["categories"])
    scale = " › ".join(r["label"] for r in cat["rating_scale"])
    never = [i["name"] for i in items if "remotely" in i.get("caution", "")]

    out = [
        "# The Kink Catalog: A Guide", "",
        f"**DOM:** {cat['dom']['name']}. Answers to: {', '.join(cat['dom']['honorifics'])}"
        + (", or a custom name the SUB chooses." if cat["dom"].get("allow_custom_honorifics", True) else "."), "",
        f"_Catalog v{cat['catalog_version']}. Generated by `build.py`; do not edit by hand. "
        "An interactive version is in [KINK_CATALOG.html](KINK_CATALOG.html)._", "",
        "Every SUB's KINK_SPACE is built from this catalog. The DOM goes through it with the SUB during "
        "the first interview. Each category opens with a gate question, and the SUB rates each kink for "
        "**giving** and **receiving** (in-person kinks: receiving only). This guide explains how the catalog is organized and which kinks can actually "
        "happen in a long-distance relationship.", "",
        f"**{n} kinks** in **{len(cat['categories'])} categories** and **{len(cat['category_groups'])} groups**. "
        f"Remote: {tot['remote']} ({pct(tot['remote'], n)}%), "
        f"self-directed: {tot['self']} ({pct(tot['self'], n)}%), "
        f"in person only: {tot['in_person']} ({pct(tot['in_person'], n)}%).", "",
        "## How it drills down", "",
        "The catalog has four levels. Groups and categories only organize the list; the kink is the "
        "thing that gets rated.", "",
        "| Level | What it is | Example |", "|---|---|---|",
        f"| 1. Group | {len(cat['category_groups'])} groups that keep related categories together. | {ex_group['name']} |",
        f"| 2. Category | {len(cat['categories'])} categories. The interview goes through one at a time, opening each with a gate question. | {ex_cat['name']}: \"{ex_cat['gate_question']}\" |",
        f"| 3. Kink | The thing being rated, with its distance mode and any safety caution. | {ex['name']} ({ex['mode']})"
        + (f". ⚠ {ex['caution']}" if ex.get("caution") else "") + " |",
        f"| 4. The SUB's rating | Giving and Receiving, each on the scale {scale}; in-person kinks are rated for Receiving only. Plus \"tried before?\" and notes. | Giving: Like · Receiving: Interested in Trying |",
        "",
        "An unrated kink means it hasn't been discussed yet. It is never permission. Kinks marked ↔ are "
        "non-directional: they are rated once and the same rating applies to giving and receiving.", "",
        "### The interview", "",
        "- **Gate first.** Each category opens with a yes/no question. **Yes**: go through its kinks. "
        "**No**: the whole category is declined, and its kinks stay unrated and off-limits. "
        "**Later**: the category is deferred.",
        "- **\"Let's do it later\"** works at any point: at a gate, partway through a category, or on a "
        "single kink. That part of the KINK_SPACE stays unrated, and the DOM circles back at the end of "
        "the pass and at the start of each later session, never pushing.",
        f"- **Size:** at most {len(cat['categories'])} gate questions + {sum(questions_for(i) for i in items)} ratings "
        f"({sum(i['ask'] == 'both' for i in items)} kinks asked both ways, "
        f"{sum(i['ask'] == 'receiving' for i in items)} in-person kinks asked for receiving only, "
        f"{sum(i['ask'] == 'once' for i in items)} asked once). Every declined category shrinks it.",
        "",
        "### Interview order", "",
        cat["interview_plan"]["description"]
        + f" After phase {cat['interview_plan']['scene_ready_after_phase']} (and the safety basics) the DOM "
        "can offer a first scene, playing only within what has been rated.", "",
    ]
    cats_by_id = {c["id"]: c for c in cat["categories"]}
    for ph in cat["interview_plan"]["phases"]:
        out.append(f"- **{ph['name']}.** {ph['goal']} "
                   + ", ".join(cats_by_id[cid]["name"] for cid in ph["categories"]) + ".")
    out += [
        "",
        "### Groups and categories", "",
        "| Group | Category | Kinks | Remote | Self | In person | Works at a distance | Max ratings |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for g in cat["category_groups"]:
        for k, cid in enumerate(g["categories"]):
            c = cats[cid]
            m = Counter(i["mode"] for i in c["items"])
            ln = len(c["items"])
            out.append(f"| {'**' + g['name'] + '**' if k == 0 else ''} | {c['name']} | {ln} | {m['remote']} | "
                       f"{m['self']} | {m['in_person']} | {pct(m['remote'] + m['self'], ln)}% | "
                       f"{sum(questions_for(i) for i in c['items'])} |")
    out += [
        "", "## What works at a distance", "",
        "Each kink has one of three modes that says how it can happen in a long-distance relationship. "
        "The mode doesn't limit what the SUB can like; it tells the DOM what it can actually direct.", "",
        "| Mode | Count | At a distance? | Meaning |", "|---|---:|---|---|",
        f"| **Remote** | {tot['remote']} | Yes | Done entirely through words, rules, text, voice, photos or "
        "video. The DOM can direct it any time. |",
        f"| **Self** | {tot['self']} | Yes | Physical, but the SUB does it to themselves when the DOM tells "
        "them to, such as wearing a plug, edging or self-bondage. Safety cautions matter most here. |",
        f"| **In person** | {tot['in_person']} | No | Needs another person's body in the room. It can be rated "
        "(for receiving only), roleplayed or planned for a future meeting, but not done in the sLDR. |",
        "", "### Never directed remotely, whatever the rating", "",
        ", ".join(f"**{x}**" for x in never) + ". Doing these alone is a leading cause of accidental death, "
        "so the DOM never directs them, even when the SUB rates them highly.", "",
        "## In person only (not available long-distance)", "",
        "These kinks need a physical partner or a third party. In the sLDR they are rated for receiving only, and can be "
        "talked about, used in roleplay or fantasy, and planned for a future meeting. ⚠ marks a safety caution.",
        "",
    ]
    for c in cat["categories"]:
        ps = [i for i in c["items"] if i["mode"] == "in_person"]
        if ps:
            out.append(f"**{c['name']}** ({len(ps)} of {len(c['items'])}): "
                       + ", ".join(i["name"] + (" ⚠" if i.get("caution") else "") for i in ps))
            out.append("")
    out += ["## What isn't in the catalog", "", "### Excluded", "", cat["excluded"]["policy"], ""]
    out += [f"- {x}" for x in cat["excluded"]["items"]]
    if cat.get("omitted"):
        out += ["", "### Omitted", "", cat["omitted"]["policy"], ""]
        out += [f"- {x}" for x in cat["omitted"]["items"]]
    out += ["", "The full kink-by-kink list is in [KINK_CATALOG.md](KINK_CATALOG.md)."]
    return "\n".join(out) + "\n"


def build_html(cat):
    """Fill source/catalog_page.html with a compact copy of the catalog."""
    code = {v: k for k, v in MODE_CODES.items()}
    data = {
        "version": cat["catalog_version"],
        "dom": cat["dom"]["name"],
        "scale": [{"key": r["key"], "label": r["label"]} for r in cat["rating_scale"]],
        "groups": cat["category_groups"],
        "categories": [
            {"id": c["id"], "name": c["name"], "description": c["description"], "gate": c["gate_question"],
             "items": [[i["name"], code[i["mode"]], i["directional"],
                        i.get("description", ""), i.get("caution", "")] for i in c["items"]]}
            for c in cat["categories"]
        ],
        "excluded": cat["excluded"],
        "omitted": cat.get("omitted", {"policy": "", "items": []}),
        "sources": cat["sources"],
    }
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    page = PAGE_TEMPLATE.read_text()
    assert "/*__DATA__*/null" in page, "data placeholder missing from catalog_page.html"
    return page.replace("/*__DATA__*/null", blob)


def build_template(cat):
    return {
        "kink_space_version": "1.1.0",
        "catalog_version": cat["catalog_version"],
        "sub": {"name": cat["sub_defaults"]["name"], "pronouns": "",
                "address": {"custom": [], "preferred": None, "public": [], "private": []},
                "timezone": ""},
        "dom": {"name": cat["dom"]["name"], "gender": None,
                "honorifics": {"accepted": list(cat["dom"]["honorifics"]), "custom": [], "preferred": None}},
        "created_at": None,
        "updated_at": None,
        "interview": {"status": "not_started", "current_category": None, "deferred": []},
        "safety": {
            "safewords": {"stop": "Red", "slow_down": "Yellow", "all_good": "Green"},
            "nonverbal_signal": "",
            "body_part_words": "",
            "forbidden_words": [],
            "allergies": [],
            "medical_conditions": "",
            "medications": "",
            "mental_health_notes": "",
            "phobias": [],
            "emotional_triggers": [],
            "aftercare_preferences": "",
            "experience_level": None,
            "privacy_constraints": "",
            "none_reported": [],
            "health_kept": {},
        },
        "categories": [
            {
                "id": c["id"],
                "name": c["name"],
                "gate_question": c["gate_question"],
                "status": "not_started",
                "items": [
                    {"id": i["id"], "name": i["name"], "mode": i["mode"], "ask": i["ask"],
                     "giving": None, "receiving": None, "tried": None, "notes": "", "rated_at": None}
                    for i in c["items"]
                ],
            }
            for c in cat["categories"]
        ],
        "withheld_items": [],
        "custom_items": [],
        "general_notes": "",
        "revision_log": [],
    }


def build_markdown(cat):
    n_items = sum(len(c["items"]) for c in cat["categories"])
    out = [f"# {cat['title']}", "",
           f"Catalog v{cat['catalog_version']}: {len(cat['categories'])} categories, {n_items} items.",
           "Generated from `kink_catalog.json` by `build.py`. Do not edit this file by hand.", "",
           "## Rating scale (each item is rated for Giving and for Receiving)", "",
           "| Value | Rating | Meaning |", "|---|---|---|"]
    out += [f"| {r['value']} | **{r['label']}** | {r['meaning']} |" for r in cat["rating_scale"]]
    d = cat["directions"]
    out += ["", f"- **Giving:** {d['giving']}", f"- **Receiving:** {d['receiving']}",
            f"- {d['non_directional_note']} These items are marked ↔.",
            "- In-person (P) kinks are asked for **receiving only**; their giving rating stays blank by design.",
            "- Each category opens with a **gate question**. If the SUB says no, the whole category is declined; "
            "if they say later, it is deferred.", "",
            "## Mode (what is possible at a distance)", ""]
    out += [f"- **{MODE_TAG[k]}** = {k}: {v}" for k, v in cat["modes"].items()]
    out += ["- ⚠ = has a safety caution", "", "## Contents", ""]
    out += [f"{n}. [{c['name']}](#{c['id']}) ({len(c['items'])})" for n, c in enumerate(cat["categories"], 1)]
    for c in cat["categories"]:
        out += ["", f'<a id="{c["id"]}"></a>', f"## {c['name']}", "", f"_{c['description']}_", "",
                f"> **Gate:** {c['gate_question']}", "",
                "| Kink | Mode | Notes |", "|---|---|---|"]
        for i in c["items"]:
            name = i["name"] + (" ↔" if not i["directional"] else "")
            notes = " ".join(filter(None, [i.get("description", ""),
                                            ("⚠ " + i["caution"]) if i.get("caution") else ""]))
            out.append(f"| {name} | {MODE_TAG[i['mode']]} | {notes} |")
    ex = cat["excluded"]
    out += ["", "## Excluded (never part of a KINK_SPACE)", "", ex["policy"], ""]
    out += [f"- {x}" for x in ex["items"]]
    if cat.get("omitted"):
        om = cat["omitted"]
        out += ["", "## Omitted from the source lists (not activities to rate)", "", om["policy"], ""]
        out += [f"- {x}" for x in om["items"]]
    out += ["", "## Sources", ""] + [f"- {s}" for s in cat["sources"]]
    return "\n".join(out) + "\n"


def validate_space(cat, space):
    errors, warnings = [], []
    keys = set(rating_keys(cat)) | {None}
    catalog_items = {i["id"]: i for c in cat["categories"] for i in c["items"]}
    seen = set()
    for c in space.get("categories", []):
        for it in c.get("items", []):
            iid = it.get("id")
            if iid not in catalog_items:
                errors.append(f"unknown item id {iid} (put new kinks in custom_items)")
                continue
            seen.add(iid)
            for f in ("giving", "receiving"):
                if it.get(f) not in keys:
                    errors.append(f"{iid}.{f}: invalid rating {it.get(f)!r}")
            if catalog_items[iid]["ask"] == "once" and it.get("giving") != it.get("receiving"):
                warnings.append(f"{iid}: non-directional item has different giving/receiving ratings")
    missing = set(catalog_items) - seen
    if missing:
        warnings.append(f"{len(missing)} catalog items are missing from this KINK_SPACE "
                        f"(an older catalog version?) e.g. {sorted(missing)[:3]}")
    for it in space.get("custom_items", []):
        if not str(it.get("id", "")).startswith("custom."):
            errors.append(f"custom item id must start with 'custom.': {it.get('id')}")
        for f in ("giving", "receiving"):
            if it.get(f) not in keys:
                errors.append(f"{it.get('id')}.{f}: invalid rating {it.get(f)!r}")
    status = space.get("interview", {}).get("status")
    if status not in ("not_started", "in_progress", "complete"):
        errors.append(f"interview.status invalid: {status!r}")
    for w in space.get("withheld_items", []):
        if w.get("id") not in catalog_items:
            errors.append(f"withheld_items: unknown item {w.get('id')}")
        if not w.get("reason"):
            errors.append(f"withheld_items: {w.get('id')} needs a reason")
    if space.get("dom", {}).get("gender") not in (None, "male", "female"):
        errors.append("dom.gender must be male, female or null")
    errors += validate_honorifics(cat, space)
    errors += validate_sub_names(space)
    cat_ids = {c["id"] for c in cat["categories"]}
    for c in space.get("categories", []):
        if c.get("status") not in CATEGORY_STATUSES:
            errors.append(f"category {c.get('id')}: status must be one of {CATEGORY_STATUSES}")
    deferred_cats = set()
    for d in space.get("interview", {}).get("deferred", []):
        scope, did = d.get("scope"), d.get("id")
        if scope == "category":
            deferred_cats.add(did)
            if did not in cat_ids:
                errors.append(f"deferred: unknown category {did}")
        elif scope == "item":
            if did not in catalog_items and did not in NON_CATALOG_DEFERRABLE:
                errors.append(f"deferred: unknown item {did}")
        else:
            errors.append(f"deferred entry needs scope 'category' or 'item': {d}")
    for c in space.get("categories", []):
        if c.get("status") == "deferred" and c.get("id") not in deferred_cats:
            warnings.append(f"category {c['id']} is deferred but has no entry in interview.deferred")
    return errors, warnings


def remaining_questions(space_cat):
    """Ratings still unanswered in one KINK_SPACE category, honoring each item's ask mode."""
    n = 0
    for it in space_cat["items"]:
        ask = it.get("ask", "both")
        if ask == "both":
            n += (it.get("giving") is None) + (it.get("receiving") is None)
        elif it.get("receiving") is None:
            n += 1
    return n


def validate_honorifics(cat, space):
    """Preferred honorific must be one the DOM answers to; custom names can't be on the forbidden list."""
    errors = []
    hon = space.get("dom", {}).get("honorifics")
    if hon is None:
        return ["dom.honorifics is missing"]
    custom = hon.get("custom", [])
    if custom and not cat["dom"].get("allow_custom_honorifics", True):
        errors.append("custom honorifics are not allowed by this catalog")
    forbidden = {w.strip().lower() for w in space.get("safety", {}).get("forbidden_words", [])}
    for name in custom:
        if not str(name).strip():
            errors.append("dom.honorifics.custom contains an empty name")
        elif str(name).strip().lower() in forbidden:
            errors.append(f"custom honorific {name!r} is on the SUB's forbidden_words list")
    pref = hon.get("preferred")
    usable = {h.lower() for h in hon.get("accepted", []) + custom}
    if pref and pref.lower() not in usable:
        errors.append(f"preferred honorific {pref!r} is not in accepted or custom; add it to custom first")
    return errors


def validate_sub_names(space):
    """The SUB's custom names: not forbidden; preferred/public/private must be the given name or a custom name."""
    errors = []
    sub = space.get("sub", {})
    addr = sub.get("address")
    if addr is None:
        return ["sub.address is missing"]
    forbidden = {w.strip().lower() for w in space.get("safety", {}).get("forbidden_words", [])}
    custom = addr.get("custom", [])
    for name in custom:
        if not str(name).strip():
            errors.append("sub.address.custom contains an empty name")
        elif str(name).strip().lower() in forbidden:
            errors.append(f"SUB name {name!r} is on the SUB's forbidden_words list")
    usable = {n.lower() for n in custom + ([sub["name"]] if sub.get("name") else [])}
    pref = addr.get("preferred")
    if pref and pref.lower() not in usable:
        errors.append(f"sub.address.preferred {pref!r} must be sub.name or one of sub.address.custom")
    for field in ("public", "private"):
        for n in addr.get(field, []):
            if n.lower() not in usable:
                errors.append(f"sub.address.{field} {n!r} must be sub.name or one of sub.address.custom")
    return errors


def scene_readiness(cat, space):
    """(ready, missing): ready when the safety basics are filled in and every category in the
    scene-ready phases is complete or declined."""
    plan = cat["interview_plan"]
    need = [cid for ph in plan["phases"][: plan["scene_ready_after_phase"]] for cid in ph["categories"]]
    status = {c["id"]: c.get("status") for c in space["categories"]}
    names = {c["id"]: c["name"] for c in space["categories"]}
    s = space.get("safety", {})
    missing = []
    if not s.get("safewords", {}).get("stop"):
        missing.append("a stop safeword")
    if not s.get("nonverbal_signal"):
        missing.append("a silent stop signal")
    if not s.get("aftercare_preferences"):
        missing.append("aftercare preferences")
    missing += [f"{names[cid]} ({status[cid]})" for cid in need if status.get(cid) not in ("complete", "declined")]
    return not missing, missing


def next_category(cat, space):
    status = {c["id"]: c.get("status") for c in space["categories"]}
    for ph in cat["interview_plan"]["phases"]:
        for cid in ph["categories"]:
            if status.get(cid) in ("not_started", "in_progress"):
                return ph["name"], cid
    return None, None


def now_iso():
    import datetime
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def form_state(space):
    """What the SUB has answered so far, as the rating form shows it."""
    deferred_items = [d["id"] for d in space["interview"]["deferred"] if d.get("scope") == "item"]
    ratings = {}
    for c in space["categories"]:
        for it in c["items"]:
            if it.get("receiving") or it.get("giving") or it.get("notes"):
                ratings[it["id"]] = {k: v for k, v in (("receiving", it.get("receiving")),
                                                         ("giving", it.get("giving") if it.get("ask") == "both" else None),
                                                         ("note", it.get("notes") or None)) if v}
    return {"cats": {c["id"]: c["status"] for c in space["categories"]},
            "ratings": ratings, "deferred_items": deferred_items}


def form_data(cat, space, space_path):
    """Everything the rating form needs: the topics and kinks to ask about, and the answers so far.
    Used by the standalone form (build_form) and by the web app's Settings page."""
    hon = space["dom"]["honorifics"]
    addr = space["sub"]["address"]
    return {
        "space_file": space_path.name,
        "state_stamp": space.get("updated_at") or "",
        "catalog_version": cat["catalog_version"],
        "verse": cat["startup_text"],
        "dom": {"name": space["dom"]["name"], "honorific": hon.get("preferred") or space["dom"]["name"]},
        "sub": {"call_sub": addr.get("preferred") or space["sub"]["name"]},
        "scale": [{"key": r["key"], "label": r["label"], "meaning": r["meaning"]} for r in cat["rating_scale"]],
        "plan": [{"name": ph["name"], "goal": ph["goal"], "categories": ph["categories"]}
                 for ph in cat["interview_plan"]["phases"]],
        "categories": {c["id"]: {"name": c["name"], "gate": c["gate_question"],
                                 "items": [{"id": i["id"], "name": i["name"], "mode": i["mode"], "ask": i["ask"],
                                            "desc": i.get("description", ""), "caution": i.get("caution", "")}
                                           for i in c["items"]]}
                       for c in cat["categories"]},
        "state": form_state(space),
        "withheld": {w["id"]: w["reason"] for w in space.get("withheld_items", [])},
    }


def build_form(cat, space, space_path):
    """Self-contained rating form for one SUB, prefilled from their KINK_SPACE."""
    data = form_data(cat, space, space_path)
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    page = FORM_TEMPLATE.read_text()
    assert "/*__DATA__*/null" in page, "data placeholder missing from form_page.html"
    return page.replace("/*__DATA__*/null", blob)


def import_answers(cat, space, answers, source="the rating form"):
    """Merge answers saved by the form (or recorded in the interview) into the KINK_SPACE.
    Returns a list of change messages."""
    if answers.get("format") != "kink_space_answers":
        raise SystemExit("not a KINK_SPACE answers file")
    log, now = [], now_iso()
    keys = set(rating_keys(cat))
    cats = {c["id"]: c for c in space["categories"]}
    items = {it["id"]: it for c in space["categories"] for it in c["items"]}
    withheld = {w["id"] for w in space.get("withheld_items", [])}
    deferred = space["interview"]["deferred"]

    def drop_deferral(scope, did):
        before = len(deferred)
        deferred[:] = [d for d in deferred if not (d.get("scope") == scope and d.get("id") == did)]
        return before != len(deferred)

    def add_deferral(scope, did):
        for d in deferred:
            if d.get("scope") == scope and d.get("id") == did:
                return
        deferred.append({"scope": scope, "id": did, "deferred_at": now, "times_deferred": 1,
                         "note": f"Marked Later in {source}."})

    for cid, gate in answers.get("gates", {}).items():
        c = cats.get(cid)
        if c is None or gate not in ("yes", "no", "later"):
            continue
        if gate == "no" and c["status"] != "declined":
            c["status"] = "declined"; drop_deferral("category", cid); log.append(f"{c['name']}: declined")
        elif gate == "later" and c["status"] != "deferred":
            c["status"] = "deferred"; add_deferral("category", cid); log.append(f"{c['name']}: deferred")
        elif gate == "yes":
            if drop_deferral("category", cid) or c["status"] in ("not_started", "declined", "deferred"):
                log.append(f"{c['name']}: opened")
            if c["status"] != "complete":
                c["status"] = "in_progress"

    rated = 0
    for iid, a in answers.get("items", {}).items():
        it = items.get(iid)
        if it is None or iid in withheld or cats[iid.split(".")[0]]["status"] not in ("in_progress", "complete"):
            continue
        if a.get("note") is not None and a.get("note") != it.get("notes", ""):
            it["notes"] = a["note"]
        if a.get("later"):
            add_deferral("item", iid)
            continue
        new = {"receiving": a.get("receiving")}
        if it["ask"] == "both":
            new["giving"] = a.get("giving")
        elif it["ask"] == "once":
            new["giving"] = a.get("receiving")
        changed = False
        for f, v in new.items():
            if v is None or v not in keys or it.get(f) == v:
                continue
            if it.get(f) is not None:
                space["revision_log"].append({"at": now, "item_id": iid, "field": f, "from": it[f], "to": v,
                                              "reason": f"Changed in {source}"})
            it[f] = v
            changed = True
        if changed:
            it["rated_at"] = now
            rated += 1
        # Answering it, or undoing Later, ends the deferral. Editing only its note doesn't.
        if a.get("receiving") or a.get("later") is False:
            drop_deferral("item", iid)
    log.append(f"{rated} kinks rated or changed")

    item_deferred = {d["id"] for d in deferred if d.get("scope") == "item"}
    for c in space["categories"]:
        if c["status"] not in ("in_progress", "complete"):
            continue
        was = c["status"]
        todo = [it for it in c["items"] if it["id"] not in withheld and it["id"] not in item_deferred
                and it.get("receiving") is None]
        c["status"] = "in_progress" if todo else "complete"
        if c["status"] != was:
            log.append(f"{c['name']}: {c['status']}")
    phase, nxt = next_category(cat, space)
    space["interview"]["current_category"] = nxt
    if space["interview"]["status"] == "not_started":
        space["interview"]["status"] = "in_progress"
    space["updated_at"] = now
    return log


def iter_items(space):
    for c in space["categories"]:
        for it in c["items"]:
            yield c["name"], it
    for it in space.get("custom_items", []):
        yield it.get("category", "Custom"), it


def summary(cat, space):
    labels = {r["key"]: r["label"] for r in cat["rating_scale"]}
    order = rating_keys(cat)
    buckets = {k: [] for k in order}
    counts, unrated = Counter(), 0
    for cname, it in iter_items(space):
        g, r = it.get("giving"), it.get("receiving")
        if g is None and r is None:
            unrated += 1
            continue
        if it.get("ask") == "once" or it.get("directional") is False:
            dirs = [("", g)]
        elif it.get("ask") == "receiving" and g is None:
            dirs = [("receiving", r)]
        else:
            dirs = [("giving", g), ("receiving", r)]
        for d, v in dirs:
            if v is None:
                continue
            counts[v] += 1
            tag = f" [{d}]" if d else ""
            note = f": {it['notes']}" if it.get("notes") else ""
            buckets[v].append(f"{it['name']}{tag} ({cname}){note}")
    sub = space.get("sub", {}).get("name") or "(unnamed SUB)"
    hon = space.get("dom", {}).get("honorifics", {})
    by_status = Counter(c.get("status") for c in space["categories"])
    remaining = sum(remaining_questions(c) for c in space["categories"] if c.get("status") != "declined")
    gates_left = sum(1 for c in space["categories"] if c.get("status") in ("not_started", "deferred"))
    addr = space.get("sub", {}).get("address", {})
    lines = [f"KINK_SPACE summary: {sub}",
             f"{space.get('dom', {}).get('name')} calls them: {addr.get('preferred') or '(not chosen yet)'}"
             + (f"; custom names: {', '.join(addr['custom'])}" if addr.get("custom") else "")
             + (f"; public: {', '.join(addr['public'])}" if addr.get("public") else "")
             + (f"; private only: {', '.join(addr['private'])}" if addr.get("private") else ""),
             f"Addresses {space.get('dom', {}).get('name')} as: {hon.get('preferred') or '(not chosen yet)'}"
             + (f"; custom names: {', '.join(hon['custom'])}" if hon.get("custom") else ""),
             f"Interview: {space.get('interview', {}).get('status')}, unrated items: {unrated}",
             "Categories: " + ", ".join(f"{s} {by_status[s]}" for s in CATEGORY_STATUSES if by_status[s]),
             f"Still to ask: {gates_left} gate questions and up to {remaining} ratings "
             "(declined categories excluded)"]
    ready, missing = scene_readiness(cat, space)
    lines.append("Ready for a first scene: YES (play only within what is rated)" if ready
                 else "Ready for a first scene: not yet. Still needed: " + "; ".join(missing))
    phase, nxt = next_category(cat, space)
    names_by_id = {c["id"]: c["name"] for c in space["categories"]}
    lines += [f"Next topic: {names_by_id[nxt]} ({phase})" if nxt else "Next topic: none; only deferred items remain", ""]
    names = {c["id"]: c["name"] for c in space["categories"]}
    names.update({i["id"]: i["name"] for c in space["categories"] for i in c["items"]})
    names.update(NON_CATALOG_DEFERRABLE)
    deferred = space.get("interview", {}).get("deferred", [])
    lines.append(f"== Deferred: circle back ({len(deferred)})")
    lines += [f"  - [{d.get('scope')}] {names.get(d.get('id'), d.get('id'))}"
              + (f" (deferred {d['deferred_at']})" if d.get("deferred_at") else "")
              + (f": {d['note']}" if d.get("note") else "") for d in deferred] or ["  (none)"]
    declined = [c["name"] for c in space["categories"] if c.get("status") == "declined"]
    lines += ["", f"== Declined at the gate ({len(declined)}): off-limits unless the SUB raises them later",
              "  " + (", ".join(declined) or "(none)"), ""]
    for k in ["hard_limit", "soft_limit", "must_have", "like", "interested"]:
        lines.append(f"== {labels[k]} ({counts[k]})")
        lines += [f"  - {x}" for x in buckets[k]] or ["  (none)"]
        lines.append("")
    lines.append(f"== {labels['indifferent']}: {counts['indifferent']} entries (not listed)")
    return "\n".join(lines)


def main(argv):
    cat = compile_source() if len(argv) <= 1 else load_catalog()
    errs = check_catalog(cat)
    if errs:
        print("CATALOG ERRORS:\n  " + "\n  ".join(errs))
        return 1
    if len(argv) <= 1:
        CATALOG.write_text(json.dumps(cat, indent=2, ensure_ascii=False) + "\n")
        TEMPLATE.write_text(json.dumps(build_template(cat), indent=2, ensure_ascii=False) + "\n")
        CATALOG_MD.write_text(build_markdown(cat))
        CATALOG_HTML.write_text(build_html(cat))
        GUIDE_MD.write_text(build_guide(cat))
        n = sum(len(c["items"]) for c in cat["categories"])
        print(f"catalog OK: {len(cat['categories'])} categories, {n} items")
        print(f"wrote {CATALOG.name}, {TEMPLATE.name}, {CATALOG_MD.name}, {CATALOG_HTML.name}, {GUIDE_MD.name}")
        return 0
    cmd, path = argv[1], Path(argv[2]) if len(argv) > 2 else None
    if cmd not in ("validate", "summary", "form", "import") or path is None:
        print(__doc__)
        return 2
    space = json.loads(path.read_text())
    if cmd == "import":
        if len(argv) < 4:
            print(__doc__)
            return 2
        log = import_answers(cat, space, json.loads(Path(argv[3]).read_text()))
        errors, _ = validate_space(cat, space)
        if errors:
            print("Import would make the KINK_SPACE invalid; nothing saved:\n  " + "\n  ".join(errors))
            return 1
        path.write_text(json.dumps(space, indent=2, ensure_ascii=False) + "\n")
        print("Imported into", path.name + ":\n  " + "\n  ".join(log))
        return 0
    errors, warnings = validate_space(cat, space)
    for w in warnings:
        print("warning:", w)
    if errors:
        print("INVALID:\n  " + "\n  ".join(errors))
        return 1
    if cmd == "form":
        out = path.with_name(path.stem + "_form.html")
        out.write_text(build_form(cat, space, path))
        print(f"wrote {out}")
        return 0
    print(summary(cat, space) if cmd == "summary" else "valid")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
