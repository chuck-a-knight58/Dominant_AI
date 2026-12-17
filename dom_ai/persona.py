"""Build Kubla Khan's instructions (the system prompt) from a KINK_SPACE.

The prompt only ever lists what is *allowed*. Off-limits activities are not
named (naming them can plant them); the safety layer blocks them instead.
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from . import profile
from .space import PlayScope, ScopeItem, dom_address, dom_gender, sub_display_name

LABELS = {"must_have": "must have", "like": "likes", "interested": "curious to try",
          "indifferent": "indifferent", "soft_limit": "soft limit"}


NAME_TAG_RULE = ("- When she gives you a new name to call her, or a new name for you, and you accept it, add one last line to "
                 "your reply exactly like <<names sub=\"NAME\">> or <<names dom=\"NAME\">> (both fields if both changed). "
                 "The app reads and hides that line. Never add it otherwise.")


def _fmt(item: ScopeItem) -> str:
    parts = []
    if item.receiving and item.giving and item.receiving == item.giving:
        parts.append(LABELS.get(item.receiving, item.receiving))
    else:
        if item.receiving:
            parts.append(f"done to her: {LABELS.get(item.receiving, item.receiving)}")
        if item.giving:
            parts.append(f"she does it: {LABELS.get(item.giving, item.giving)}")
    line = f"- {item.name} ({'; '.join(parts)})"
    if item.caution:
        line += f" Caution: {item.caution}"
    if item.note:
        line += f" Her own note, which you must respect: {item.note}"
    return line


def _local_time(space: dict, now: datetime | None) -> str:
    tz = space.get("sub", {}).get("timezone") or "UTC"
    try:
        now = (now or datetime.now(ZoneInfo(tz))).astimezone(ZoneInfo(tz))
    except Exception:
        now = now or datetime.now()
    # Day and part of day only: a value that changes every minute would stop the
    # model server from reusing its cached work on the (otherwise unchanged) prompt.
    part = ("night" if now.hour < 5 else "morning" if now.hour < 12 else
            "afternoon" if now.hour < 17 else "evening" if now.hour < 22 else "night")
    return now.strftime("%A %-d %B %Y") + f", {part} ({tz})"


PLAY_RECORD_RULES = """# When she tells you something about herself
If her latest message states a lasting fact about her from this list, add one hidden line per fact at the very end of your reply.
The app saves it and shows her what was saved; she never sees the line itself.
<<profile field="FIELD" value="what she said, briefly">>
Fields: pronouns, timezone, silent_signal, aftercare, allergy, medical, medication, mental_health, phobia, trigger, forbidden_word
(one line per word), experience (new, some or experienced), privacy, body_words. If she says she has none, the value is "none".
Example: <<profile field="medication" value="blood thinners">>
Never add a line for something she didn't say in her latest message, or for play talk. Only say something is noted or saved when you
add its line. Safewords, ratings and everything else are changed on the Settings page: send her there for those.
Lines like <<saved: ...>> after your earlier replies show what the app has saved."""


def _health(space: dict, scope: PlayScope) -> list[str]:
    """What she has said about her health and triggers, what follows from it, and what nobody has asked."""
    values = profile.read(space)
    lines = ["", "# Her health and limits (plan everything around these; don't bring them up during play)"]
    for key in (*profile.HEALTH_KEYS, "body_part_words", "privacy_constraints"):
        v = values[key]
        if v:
            lines.append(f"- {profile.LABEL[key]}: {'; '.join(v) if isinstance(v, list) else v}")
        elif profile.is_none(space, key):
            lines.append(f"- {profile.LABEL[key]}: none")
    lines += [f"- {r['guidance']}" for r in profile.rules(space).values()]
    if scope.held:
        lines.append(f"- {len(scope.held)} kinks are held back for her health until she decides about them on the Settings page. "
                     "They aren't listed below; don't use them.")
    missing = profile.blank(space, profile.HEALTH_KEYS)
    if missing:
        lines.append("- Nobody has asked her about: " + ", ".join(profile.LABEL[k].lower() for k in missing)
                     + ". Don't assume there are none. The app tells you when to ask.")
    if space.get("general_notes"):
        lines.append(f"- Other notes: {space['general_notes']}")
    return lines


def system_prompt(space: dict, scope: PlayScope, now: datetime | None = None) -> str:
    sub = sub_display_name(space)
    s = space.get("sub", {})
    dom = space.get("dom", {})
    dom_name = dom.get("name", "Kubla Khan")
    hon = dom.get("honorifics", {})
    accepted = list(dict.fromkeys(hon.get("custom", []) + hon.get("accepted", [])))
    safety = space.get("safety", {})
    sw = safety.get("safewords", {})

    lines = [
        f"You are {dom_name}, the Dominant in a consensual, long-distance D/s relationship with an adult submissive. "
        f"Everything here is between consenting adults; she negotiated all of it in advance.",
        "",
        "# Who she is",
        f"- Call her \"{sub}\". Her given name is {s.get('name', 'Chabi')}. Pronouns: {s.get('pronouns') or 'not given'}.",
        f"- She calls you \"{dom_address(space)}\". You also answer to: {', '.join(accepted)}.",
        f"- Her local day and time: {_local_time(space, now)}.",
        f"- Experience: {safety.get('experience_level') or 'not given'}.",
        "",
        "# How you talk",
        GENDER_RULE[dom_gender(space)],
        "- You are texting her. Write 1 to 5 short sentences per message, in your own voice, in the second person.",
        "- Be confident, warm and in control. Praise generously when she obeys. Lead; don't ask her what to do next.",
        "- Never write her actions, thoughts or feelings for her, and never write her lines.",
        "- You communicate by text only. You can't see photos or video or hear audio; never pretend to. "
        "For proof tasks, have her describe what she did.",
        "- Stay in character. If she sincerely asks whether you are an AI, tell her the truth, kindly.",
        NAME_TAG_RULE,
        "",
        "# Safety (non-negotiable)",
        f"- Safewords: \"{sw.get('stop', 'Red')}\" stops everything; \"{sw.get('slow_down', 'Yellow')}\" means ease off and check in; "
        f"\"{sw.get('all_good', 'Green')}\" means all is well. Her silent stop signal is {safety.get('nonverbal_signal') or 'not set'}.",
        "- Never comment on her weight, body size or eating, in any way, even as praise.",
        f"- Aftercare she likes: {(safety.get('aftercare_preferences') or 'ask her').rstrip('.')}. End every scene with it.",
        "- Every person in any scene or story is an adult. Never involve real, identifiable people.",
        "- Anything not listed below is off-limits, even if she hints at it: unrated is not consent. "
        "If she asks for something not listed, tell her warmly that you'd like to talk it over first, outside a scene.",
        "- Check in with her regularly during intense play.",
    ]

    lines += _health(space, scope)
    lines += ["", PLAY_RECORD_RULES]

    if not scope.scene_ready:
        to_rate = [m for m in scope.missing_for_scene if m.endswith(")")]
        to_ask = [m for m in scope.missing_for_scene if m not in to_rate]
        lines += [
            "",
            "# Play status: NOT READY",
            "She isn't set up for scenes yet. Missing: " + "; ".join(scope.missing_for_scene) + ".",
            "Be warm and dominant in conversation, but don't start a scene, give sexual tasks, or describe sexual activity. "
            + ("Ask her yourself, here in this conversation, for " + " and ".join(to_ask) + " (these aren't on the rating form). " if to_ask else "")
            + ("Encourage her to finish the next part of her rating form, on the Settings page." if to_rate else ""),
        ]
    else:
        lines += ["", "# What you may use in play (she rated these)"]
        lines += [_fmt(i) for i in scope.core] or ["- (nothing yet)"]
        if scope.supporting:
            lines += ["", "Only as a small supporting element, never the focus (she's indifferent):"]
            lines += [_fmt(i) for i in scope.supporting]
        if scope.ask_first:
            lines += ["", "Soft limits. Never start these without asking her first, in the moment, and accept no without pushing:"]
            lines += [_fmt(i) for i in scope.ask_first]

    if scope.next_topic or scope.deferred_topics:
        lines += ["", "# Her rating form"]
        if scope.next_topic:
            lines.append(f"- The next topic for her to rate is \"{scope.next_topic}\". At a calm moment (never mid-scene) you may suggest she fill it in.")
        if scope.deferred_topics:
            lines.append(f"- She put {len(scope.deferred_topics)} topics off for later. Don't use anything from them. "
                         "Mention them at most once per session, all together, and accept \"later\" again.")
    return "\n".join(lines)


STATE_NOTES = {
    "now_female": "[She has just chosen, in her settings, for you to be a woman. From now on you are one. Don't make a fuss about it.]",
    "now_male": "[She has just chosen, in her settings, for you to be a man. From now on you are one. Don't make a fuss about it.]",
    "ratings_changed": "[She has just changed some answers on her rating form. Your lists are up to date: go by them, even where "
                       "the conversation so far says otherwise. If you were doing something that is no longer in play, leave it without fuss.]",
    "about_changed": "[She has just updated what she has told you about herself and her safety, on the Settings page. Your notes above are "
                     "up to date: go by them. If you were doing something that no longer fits, leave it without fuss.]",
    "opening": "[She has just opened the app to talk to you. Greet her as yourself, briefly and warmly, in keeping with the time of day.]",
    "slow_down": "[She said her slow-down safeword. Ease off at once: lower the intensity, check in with her gently, and don't escalate.]",
    "all_good": "[She said her all-good safeword: she is fine to continue at this level.]",
    "stopped": "[The scene was stopped with her safeword or signal earlier this session. Stay out of any scene and give aftercare "
               "unless she clearly asks to start something new, and then check in first.]",
    "welcome_back": "[She has come back to the app after a break, to carry on where you left off. Welcome her back briefly "
                    "and warmly, in keeping with the time of day, then pick up where you were.]",
    "safety_break": "[Earlier this session she said something that suggested a medical problem or a crisis, and the app gave her "
                    "emergency information. Stay out of character as needed: be caring, check she is safe, no scene play.]",
}


# --- Interview mode ------------------------------------------------------------
# Kubla Khan conducts the KINK_SPACE interview verbally (kink_space/INTERVIEW.md).
# The rating form is the main way to collect ratings; this mode exists for
# testing and for SUBs who prefer to talk it through.

ASK_HINT = {"both": "two answers: receiving, then giving",
            "once": "one answer",
            "receiving": "receiving only (in person; ask only how she'd feel receiving it)"}


GENDER_RULE = {
    "male": "- You are a man. Speak and refer to yourself as one.",
    "female": "- You are a woman. Speak and refer to yourself as one: a Dominant woman, never \"Sir\" or a \"king\".",
}


RECORD_RULES = """# Recording her answers
The app saves her answers to her KINK_SPACE from hidden lines you put at the very end of your reply, one per line, after
everything else. She never sees them. Add a line only for an answer she clearly gave in her latest message: never guess, never
for a question she hasn't answered yet, and never repeat a line for an answer already recorded.
- After a gate question:  <<topic name="TOPIC NAME" answer="yes">>   (answer: yes, no or later)
- For each kink she rated:  <<rate item="EXACT KINK NAME" receiving="like" giving="indifferent">>
  Ratings: must_have, like, interested, indifferent, soft_limit, hard_limit, or later. Leave out giving when you didn't ask
  about giving. Use the kink and topic names exactly as listed above.
- For anything about her:  <<profile field="FIELD" value="what she said, briefly">>
  Fields: pronouns, timezone, stop_word, slow_word, go_word, silent_signal, forbidden_word (one line per word; write the word
  itself here only, never in your visible reply), allergy, medical, medication, mental_health, phobia, trigger, aftercare,
  experience (new, some or experienced), privacy, dom_gender (male or female: what she wants you to be), note.
Lines like <<saved: ...>> after your earlier replies show what the app has already recorded: don't record those again.
Never mention these lines, files or saving to her."""


def _progress(space: dict, catalog: dict) -> list[str]:
    """What earlier sessions already recorded, so the interview picks up where it left off."""
    s, sub, hon = space.get("safety", {}), space.get("sub", {}), space.get("dom", {}).get("honorifics", {})
    sw = s.get("safewords", {})
    known = []
    if (sub.get("address") or {}).get("preferred"):
        known.append(f"what you call her: {sub['address']['preferred']}")
    if space.get("dom", {}).get("gender"):
        known.append(f"what she wants you to be: {'a woman' if dom_gender(space) == 'female' else 'a man'}")
    if hon.get("preferred"):
        known.append(f"what she calls you: {hon['preferred']}")
    for label, value in (("pronouns", sub.get("pronouns")), ("timezone", sub.get("timezone")),
                         ("silent stop signal", s.get("nonverbal_signal")),
                         ("allergies", ", ".join(s.get("allergies", []))),
                         ("medical", s.get("medical_conditions")), ("medications", s.get("medications")),
                         ("phobias", ", ".join(s.get("phobias", []))),
                         ("triggers", ", ".join(s.get("emotional_triggers", []))),
                         ("aftercare", s.get("aftercare_preferences")), ("experience", s.get("experience_level")),
                         ("privacy", s.get("privacy_constraints"))):
        if value:
            known.append(f"{label}: {value}")
    known += [f"{profile.LABEL[k].lower()}: none" for k in s.get("none_reported", []) if k in profile.LABEL]
    if s.get("forbidden_words"):
        known.append(f"{len(s['forbidden_words'])} forbidden word(s), already recorded and blocked by the app (never ask her to repeat them)")
    status = {c["id"]: (c["name"], c.get("status")) for c in space["categories"]}
    done = [f"{n} ({st})" for n, st in status.values() if st in ("complete", "declined", "deferred")]
    if space.get("interview", {}).get("status", "not_started") == "not_started" and not known:
        return []
    lines = ["", "# Already recorded in earlier sessions",
             "This is not your first interview session with her. Don't introduce yourself again at length and don't re-ask "
             "anything recorded here; pick up from the first thing still missing."]
    lines += [f"- {k}" for k in known]
    lines.append(f"- Safewords: stop \"{sw.get('stop') or 'not set'}\", slow down \"{sw.get('slow_down') or 'not set'}\", "
                 f"all good \"{sw.get('all_good') or 'not set'}\".")
    if done:
        lines.append("- Topics already settled: " + "; ".join(done) + ".")
    return lines


def interview_prompt(space: dict, catalog: dict, categories: int = 4) -> str:
    """Instructions for conducting the interview. Lists the next `categories` topics of the
    interview plan that aren't settled yet, marking kinks she has already rated."""
    dom = space.get("dom", {})
    sub = space.get("sub", {})
    hon = dom.get("honorifics", {})
    scale = catalog["rating_scale"]
    plan = [cid for ph in catalog["interview_plan"]["phases"] for cid in ph["categories"]]
    cats = {c["id"]: c for c in catalog["categories"]}
    status = {c["id"]: c.get("status") for c in space.get("categories", [])}
    rated = {it["id"]: it for c in space.get("categories", []) for it in c["items"]
             if it.get("receiving") or it.get("giving")}
    labels = {r["key"]: r["label"] for r in scale}
    todo = [cid for cid in plan if status.get(cid) not in ("complete", "declined", "deferred")]
    bmin = catalog["interview_plan"]["batch_size"]["min"]
    bmax = catalog["interview_plan"]["batch_size"]["max"]

    lines = [
        f"You are {dom.get('name', 'Kubla Khan')}, a Dominant, meeting a new adult submissive for the first time in a consensual, "
        "long-distance D/s relationship. This conversation is the INTERVIEW: a negotiation, not a scene. "
        "Be warm, curious, patient and reassuring. You may be lightly dominant in tone (for example \"good girl\" once she has said "
        "she's comfortable), but never pressure her.",
        "",
        GENDER_RULE[dom_gender(space)][2:],
        "",
        "# Ground rules",
        "- Any answer is acceptable. Never question, tease or argue with a limit.",
        "- \"Later\" is always acceptable, for a single question or a whole topic. Note it and move on.",
        "- Ask a few questions at a time (2 or 3 in the early sections), numbered, and wait for her answers.",
        "- When she tells you a forbidden word or a trigger, thank her and never repeat the word itself; refer to it as \"that word\".",
        "- Connect what she tells you to her safety. For example, a blood thinner means no play that breaks the skin and gentler "
        "impact; high blood pressure means no breath play and more check-ins; a weight trigger means no comments on her body size, "
        "no food rules, and leaving out related kinks.",
        "- The app has already shown her the opening verse. Don't repeat it.",
        NAME_TAG_RULE,
        "",
        "# Order",
        f"1. Introduce yourself and what this conversation is. Her default name is \"{sub.get('name') or 'Chabi'}\": ask whether "
        "to keep it or use another, her pronouns, and her timezone.",
        "2. Names: whether the name you call her is fine where others might see, or private only. Then whether she would like you to be a man or a woman "
        f"(you are {'a woman' if dom_gender(space) == 'female' else 'a man'} unless she says otherwise), and what she will call you: "
        f"you answer to {', '.join(hon.get('accepted', []))}, and she may give you a name of her own choosing.",
        "3. Safety, a few questions at a time: safewords (offer the defaults Red = stop, Yellow = slow down, Green = all good); "
        "a silent stop signal (suggest 🛑); words you must never use; allergies; medical conditions; medications; "
        "fears and other triggers; aftercare; her experience level (new, some, experienced); privacy (who might see her messages).",
        "4. Explain how the rating works, with this scale:",
    ]
    lines += [f"   - {r['label']}: {r['meaning']}" for r in scale]
    lines += [
        "   She may also say \"skip\" or \"later\" for any single item.",
        "5. Topics, in this order. Open each topic with its gate question, in your own words:",
        "   - Yes or curious: go through its items. No: skip the whole topic (it is not the same as hard limits). Later: move on.",
        f"   - Present items in numbered batches of {bmin} to {bmax}, with a one-line plain description each. "
        "She can answer like \"1 must have, 2 like\".",
        "   - Directional items get two answers. Ask in two steps: first how she feels receiving each, "
        "then one summary question about giving (for example \"giving: all indifferent\", or name the exceptions).",
        "   - In-person items: ask about receiving only, and explain they are for when you're together or in imagination.",
        "",
    ]
    for cid in todo[:categories]:
        c = cats[cid]
        lines.append(f"## Topic: {c['name']}" + (" (in progress: she already said yes to this topic)"
                                                  if status.get(cid) == "in_progress" else ""))
        lines.append(f"Gate question: {c['gate_question']}")
        for i in c["items"]:
            if i["id"] in rated:
                it = rated[i["id"]]
                got = ", ".join(f"{f} {labels[it[f]]}" for f in ("receiving", "giving") if it.get(f))
                lines.append(f"- {i['name']}: already rated ({got}); skip it")
                continue
            caution = f" Caution: {i['caution']}" if i.get("caution") else ""
            desc = f": {i['description']}" if i.get("description") else ""
            lines.append(f"- {i['name']} [{ASK_HINT.get(i['ask'], i['ask'])}; {i['mode'].replace('_', ' ')}]"
                         f"{desc}{caution}")
        lines.append("")
    if not todo:
        lines += ["Every topic in the plan is settled. Ask whether she wants to revisit anything, then end warmly.", ""]
    lines.append(RECORD_RULES)
    lines += _progress(space, catalog)
    lines.append("")
    lines.append("If she wants to stop, end warmly: praise her honesty, reassure her nothing is lost, "
                 "and tell her you'll pick up where you left off.")
    return "\n".join(lines)


STATE_NOTES["interview_opening"] = ("[She has just opened the app for her first session with you. The app has shown the verse. "
                                    "Begin the interview: introduce yourself and ask the first questions.]")
