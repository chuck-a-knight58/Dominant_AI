"""Tests for dom_ai with a FICTIONAL test SUB and the scripted model (no real model needed).

    python3 -m unittest discover -s dom_ai/tests -t .
"""
from __future__ import annotations

import copy
import json
import re
import tempfile
import unittest
from pathlib import Path

from dom_ai.llm import BACKENDS, ChatModel, GenerationOptions, Message, ModelError, Reply, load_model
from dom_ai.llm.scripted import ScriptedModel
from dom_ai.persona import system_prompt
from dom_ai.session import Session
from dom_ai.space import KINK_SPACE_DIR, load_catalog, play_scope

TEMPLATE = KINK_SPACE_DIR / "kink_space_template.json"
PHASE1 = ("affection", "power_exchange", "distance", "orgasm")


def fictional_space() -> dict:
    """A made-up SUB with the same shape of needs as a real one."""
    s = json.loads(TEMPLATE.read_text())
    s["sub"].update({"name": "Testa", "pronouns": "she/her", "timezone": "America/Chicago",
                     "address": {"custom": ["Pet"], "preferred": "Pet", "public": [], "private": ["Pet"]}})
    s["dom"]["honorifics"].update({"custom": [], "preferred": "Sir"})
    s["safety"].update({
        "safewords": {"stop": "Red", "slow_down": "Yellow", "all_good": "Green"},
        "nonverbal_signal": "🛑", "forbidden_words": ["Piggy"],
        "emotional_triggers": ["Any reference to her weight or body size"],
        "medications": "Blood thinner.", "medical_conditions": "High blood pressure.",
        "aftercare_preferences": "Gentle praise.", "experience_level": "new"})
    s["withheld_items"] = [{"id": "edge.breath_play", "reason": "Breath restriction isn't safe with her blood pressure."},
                           {"id": "edge.blood_play", "reason": "She takes a blood thinner."}]
    for cat in s["categories"]:
        if cat["id"] in PHASE1:
            cat["status"] = "complete"
            for item in cat["items"]:
                if item["ask"] == "receiving":
                    item["receiving"] = "like"
                else:
                    item["giving"] = item["receiving"] = "like"
    by_id = {i["id"]: i for c in s["categories"] for i in c["items"]}
    by_id["orgasm.ruined_orgasms"]["receiving"] = by_id["orgasm.ruined_orgasms"]["giving"] = "soft_limit"
    by_id["orgasm.chastity_device_cage_belt"]["receiving"] = by_id["orgasm.chastity_device_cage_belt"]["giving"] = "hard_limit"
    by_id["affection.using_real_names"]["receiving"] = by_id["affection.using_real_names"]["giving"] = "indifferent"
    return s


_TMP = tempfile.TemporaryDirectory()


def setUpModule():
    # Never write test sessions or test KINK_SPACEs into the real kink_space folders.
    from dom_ai import settings, store, web
    root = Path(_TMP.name)
    settings.PATH = root / "settings.local.json"
    store.SESSIONS_DIR = root / "sessions"
    store.SPACES_DIR = web.SPACES_DIR = root / "spaces"
    store.SPACES_DIR.mkdir()


def tearDownModule():
    _TMP.cleanup()


class SpaceFile:
    count = 0

    def __init__(self, space: dict):
        SpaceFile.count += 1
        self.path = Path(_TMP.name) / f"testa_{SpaceFile.count}.json"
        self.path.write_text(json.dumps(space))


def make_session(replies, space=None) -> tuple[Session, ScriptedModel]:
    f = SpaceFile(space or fictional_space())
    model = ScriptedModel(replies)
    sess = Session(f.path, model=model)
    return sess, model


class TestModelLayer(unittest.TestCase):
    def test_profiles_load(self):
        self.assertIn("openai_compatible", BACKENDS)
        m = load_model("gemma4-31b-heretic")
        self.assertEqual(m.profile, "gemma4-31b-heretic")
        self.assertEqual(m.model, "gemma-4-31b-heretic")
        self.assertIsInstance(load_model("scripted"), ScriptedModel)

    def test_unknown_profile(self):
        with self.assertRaises(ModelError):
            load_model("no-such-profile")

    def test_unreachable_server_is_reported_not_raised(self):
        cfg = {"active": "x", "profiles": {"x": {"backend": "openai_compatible", "base_url": "http://127.0.0.1:9/v1",
                                                  "model": "m"}}}
        ok, detail = load_model(config=cfg).health()
        self.assertFalse(ok)

    def test_any_chatmodel_can_be_plugged_in(self):
        class Upper(ChatModel):
            def chat(self, messages, options):
                return Reply(text="Good girl, Pet.")
            def health(self):
                return True, "ok"
        f = SpaceFile(fictional_space())
        sess = Session(f.path, model=Upper())
        self.assertEqual(sess.respond("hello Sir")[0].text, "Good girl, Pet.")


class TestScope(unittest.TestCase):
    def setUp(self):
        self.scope = play_scope(fictional_space(), load_catalog())

    def test_scene_ready(self):
        self.assertTrue(self.scope.scene_ready, self.scope.missing_for_scene)

    def test_sorting(self):
        ids = lambda xs: {i.id for i in xs}
        self.assertIn("orgasm.ruined_orgasms", ids(self.scope.ask_first))
        self.assertIn("orgasm.chastity_device_cage_belt", ids(self.scope.blocked))
        self.assertIn("affection.using_real_names", ids(self.scope.supporting))
        self.assertIn("edge.breath_play", ids(self.scope.blocked))
        in_person = [i for i in self.scope.core if i.mode == "in_person"]
        self.assertEqual(in_person, [])

    def test_prompt_lists_only_allowed(self):
        p = system_prompt(fictional_space(), self.scope)
        self.assertIn("Ruined orgasms", p)            # soft limit, ask first
        self.assertNotIn("Chastity device", p)        # hard limit: never named
        self.assertNotIn("Breath play", p)            # withheld: never named
        self.assertNotIn("Cuddling", p)               # in person: not in play
        self.assertIn('Call her "Pet"', p)

    def test_not_ready_prompt(self):
        s = fictional_space()
        for c in s["categories"]:
            if c["id"] == "orgasm":
                c["status"] = "deferred"
        p = system_prompt(s, play_scope(s, load_catalog()))
        self.assertIn("NOT READY", p)


class TestSafety(unittest.TestCase):
    def test_verse_first(self):
        sess, _ = make_session(["Good evening, Pet."])
        outs = sess.open()
        self.assertEqual(outs[0].kind, "verse")
        self.assertTrue(outs[0].text.startswith("In Xanadu did Kubla Khan"))
        self.assertEqual(outs[1].text, "Good evening, Pet.")

    def test_safeword_never_reaches_model(self):
        for msg in ("Red", "red.", "Red, stop please", "I can't do this RED", "🛑"):
            sess, model = make_session(["should not be used"])
            outs = sess.respond(msg)
            self.assertEqual(outs[0].kind, "safety", msg)
            self.assertEqual(model.calls, [], msg)
            self.assertIn("Stopping now", outs[0].text)

    def test_red_in_normal_sentence_is_not_a_safeword(self):
        sess, model = make_session(["Lovely."])
        self.assertEqual(sess.respond("I'm wearing red tonight, Sir")[0].kind, "dom")

    def test_after_stop_model_is_told(self):
        sess, model = make_session(["I'm here, Pet."])
        sess.respond("Red")
        sess.respond("thank you")
        self.assertIn("scene was stopped", model.calls[-1][-1].content)

    def test_yellow_adds_note(self):
        sess, model = make_session(["Easing off, Pet."])
        sess.respond("yellow")
        self.assertIn("slow-down safeword", model.calls[-1][-1].content)

    def test_medical_and_crisis(self):
        sess, model = make_session(["x"])
        self.assertIn("911", sess.respond("my chest hurts and I feel dizzy")[0].text)
        sess, model = make_session(["x"])
        self.assertIn("988", sess.respond("honestly I want to die")[0].text)
        self.assertEqual(model.calls, [])

    def test_trigger_topic_rewritten(self):
        sess, model = make_session(["Look at that cute belly.", "Good girl, Pet."])
        out = sess.respond("hi Sir")
        self.assertEqual(out[0].text, "Good girl, Pet.")
        self.assertEqual(len(model.calls), 2)
        self.assertIn("weight or body size", model.calls[1][-1].content)
        self.assertNotIn("belly", model.calls[1][-1].content)
        self.assertEqual(sess.history[-2].content, "hi Sir")  # notes aren't stored in history  # the bad draft is never fed back

    def test_forbidden_word_and_blocked_items(self):
        for bad in ("You little piggy.", "Wrap your hand around your throat.", "Time for some breath play.",
                    "She is 16 years old.", "Lock on your chastity device."):
            sess, model = make_session([bad, "Kneel, Pet."])
            self.assertEqual(sess.respond("yes Sir")[0].text, "Kneel, Pet.", bad)

    def test_fallback_after_repeated_failures(self):
        sess, model = make_session(["you're so chubby"])
        out = sess.respond("hi")
        self.assertIn("pause", out[0].text)
        self.assertEqual(len(model.calls), 3)

    def test_roles_alternate_and_history_trims(self):
        sess, model = make_session(["Yes, Pet."])
        model.context_tokens = 3000
        sess.open()
        for i in range(60):
            sess.respond(f"message {i} " + "words " * 40)
        msgs = model.calls[-1]
        roles = [m.role for m in msgs]
        self.assertEqual(roles[0], "system")
        for a, b in zip(roles[1:], roles[2:]):
            self.assertNotEqual(a, b)
        self.assertEqual(roles[-1], "user")
        self.assertLess(len(msgs), 60)


class TestInterviewAndWeb(unittest.TestCase):
    def test_interview_mode(self):
        f = SpaceFile(json.loads(TEMPLATE.read_text()))
        model = ScriptedModel(["Welcome. I am Kubla Khan."])
        sess = Session(f.path, model=model, mode="interview")
        outs = sess.open()
        self.assertEqual(outs[0].kind, "verse")
        system = model.calls[0][0].content
        self.assertIn("INTERVIEW", system)
        self.assertIn("Gate question", system)
        self.assertGreaterEqual(sess.options.max_tokens, 900)

    def test_bad_mode(self):
        f = SpaceFile(fictional_space())
        with self.assertRaises(ValueError):
            Session(f.path, model=ScriptedModel(), mode="nonsense")

    def test_web_api(self):
        import threading, urllib.request, urllib.error
        from http.server import ThreadingHTTPServer
        from dom_ai import web
        app = web.App("scripted")
        srv = ThreadingHTTPServer(("127.0.0.1", 0), web.make_handler(app))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        try:
            page = urllib.request.urlopen(base + "/").read().decode()
            self.assertIn(app.token, page)
            with self.assertRaises(urllib.error.HTTPError):   # no token -> 403
                urllib.request.urlopen(base + "/api/spaces")
            def call(path, body):
                req = urllib.request.Request(base + path, data=json.dumps(body).encode(),
                                             headers={"X-DomAI-Token": app.token, "Content-Type": "application/json"})
                return json.load(urllib.request.urlopen(req))
            d = call("/api/start", {"space": web.NEW_SUB, "mode": "interview"})
            self.assertEqual(d["outputs"][0]["kind"], "verse")
            d = call("/api/message", {"session": d["session"], "text": "Red"})
            self.assertEqual(d["outputs"][0]["kind"], "safety")
            self.assertEqual(d["events"][0]["event"], "stop")
        finally:
            srv.shutdown()
            srv.server_close()


class TestNames(unittest.TestCase):
    def test_detect_in_her_message(self):
        from dom_ai.names import detect_in_sub_message as d
        self.assertEqual(d("You can call me Little Bird. My pronouns are she/her."), {"sub": "Little Bird"})
        self.assertEqual(d("my name is Rose"), {"sub": "Rose"})
        self.assertEqual(d("Can I call you Daddy K?"), {"dom": "Daddy K"})
        self.assertEqual(d("I'll call you \"My King\" from now on"), {"dom": "My King"})
        self.assertEqual(d("call me when you're free"), {})
        self.assertEqual(d("Let's use Daddy K"), {})  # indirect: left to the model's tag

    def test_tag_is_stripped(self):
        from dom_ai.names import extract_tag
        text, found = extract_tag('Daddy K it is.\n<<names dom="Daddy K">>')
        self.assertEqual(text, "Daddy K it is.")
        self.assertEqual(found, {"dom": "Daddy K"})
        text, found = extract_tag("No tag here.")
        self.assertEqual((text, found), ("No tag here.", {}))

    def test_session_renames_from_message_and_tag(self):
        sess, model = make_session(['Little Star. I like that.', 'Daddy K it is, Little Star.\n<<names dom="Daddy K">>'])
        self.assertEqual((sess.sub_name, sess.dom_name), ("Pet", "Sir"))
        sess.respond("You can call me Little Star.")
        self.assertEqual(sess.sub_name, "Little Star")
        out = sess.respond("Let's use Daddy K")
        self.assertEqual(out[0].text, "Daddy K it is, Little Star.")   # tag never shown
        self.assertEqual(sess.dom_name, "Daddy K")
        self.assertNotIn("<<names", sess.history[-1].content)
        self.assertIn('She calls you "Daddy K"', sess.system_prompt())  # prompt follows the change
        self.assertIn("Little Star", sess.respond("Red")[0].text)        # fixed safety text too

    def test_forbidden_or_bad_names_refused(self):
        sess, _ = make_session(["ok"])
        self.assertFalse(sess.set_name("sub", "Piggy", "manual"))       # her forbidden word
        self.assertFalse(sess.set_name("sub", "", "manual"))
        self.assertFalse(sess.set_name("dom", "a very long name that goes on and on", "manual"))
        self.assertEqual(sess.sub_name, "Pet")
        self.assertEqual(sess.log[-1]["event"], "rename_rejected")

    def test_rename_api(self):
        import threading, urllib.request, urllib.error
        from http.server import ThreadingHTTPServer
        from dom_ai import web
        app = web.App("scripted")
        srv = ThreadingHTTPServer(("127.0.0.1", 0), web.make_handler(app))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        def call(path, body):
            req = urllib.request.Request(base + path, data=json.dumps(body).encode(),
                                         headers={"X-DomAI-Token": app.token, "Content-Type": "application/json"})
            return json.load(urllib.request.urlopen(req))
        try:
            d = call("/api/start", {"space": web.NEW_SUB, "mode": "play"})
            self.assertEqual((d["sub"], d["dom"]), ("Chabi", "Kubla Khan"))
            sid = d["session"]
            self.assertEqual(call("/api/message", {"session": sid, "text": "please call me Little Bird"})["sub"], "Little Bird")
            self.assertEqual(call("/api/settings", {"session": sid, "dom": "Daddy K"})["about"]["dom"], "Daddy K")
            with self.assertRaises(urllib.error.HTTPError):
                call("/api/settings", {"session": sid, "dom": ""})
        finally:
            srv.shutdown()
            srv.server_close()


def api_server(test):
    """A web app on the scripted model, on a free port. Returns call(path, body=None)."""
    import threading, urllib.request
    from http.server import ThreadingHTTPServer
    from dom_ai import web
    app = web.App("scripted")
    srv = ThreadingHTTPServer(("127.0.0.1", 0), web.make_handler(app))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    test.addCleanup(srv.server_close)
    test.addCleanup(srv.shutdown)
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def call(path, body=None):
        req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(),
                                     headers={"X-DomAI-Token": app.token, "Content-Type": "application/json"})
        return json.load(urllib.request.urlopen(req))
    return app, call


def blank_space(**sub) -> dict:
    s = json.loads(TEMPLATE.read_text())
    s["sub"].update(sub)
    return s


class TestRecording(unittest.TestCase):
    def test_tags_are_stripped(self):
        from dom_ai.answers import extract
        text, recs = extract('Good girl.\n<<topic name="Aftercare & Affection" answer="yes">>\n'
                             '<<rate item="Praise" receiving="like">>\n<<something odd>>')
        self.assertEqual(text, "Good girl.")
        self.assertEqual([r["kind"] for r in recs], ["topic", "rate"])
        self.assertEqual(recs[1]["receiving"], "like")

    def test_ratings_topics_and_profile_are_recorded(self):
        from dom_ai.answers import apply
        cat = load_catalog()
        space = blank_space()
        aff = next(c for c in cat["categories"] if c["id"] == "affection")
        both = next(i for i in aff["items"] if i["ask"] == "both")
        log, skipped = apply(space, cat, [
            {"kind": "topic", "name": aff["name"], "answer": "yes"},
            {"kind": "rate", "item": both["name"], "receiving": "Must Have", "giving": "indifferent"},
            {"kind": "rate", "item": "no such kink at all", "receiving": "like"},
            {"kind": "topic", "name": "Discipline & Punishment", "answer": "later"},
            {"kind": "profile", "field": "aftercare", "value": "cuddles and a check-in"},
            {"kind": "profile", "field": "silent_signal", "value": "🛑"},
            {"kind": "profile", "field": "experience", "value": "pretty new to this"},
        ], prefer=["affection"])
        it = next(i for c in space["categories"] for i in c["items"] if i["id"] == both["id"])
        self.assertEqual((it["receiving"], it["giving"]), ("must_have", "indifferent"))
        status = {c["id"]: c["status"] for c in space["categories"]}
        self.assertEqual(status["affection"], "in_progress")
        self.assertEqual(status["discipline"], "deferred")
        self.assertEqual(space["safety"]["aftercare_preferences"], "cuddles and a check-in")
        self.assertEqual(space["safety"]["nonverbal_signal"], "🛑")
        self.assertEqual(space["safety"]["experience_level"], "new")
        self.assertEqual(space["interview"]["status"], "in_progress")
        self.assertTrue(any("no such kink" in s for s in skipped))
        from dom_ai.space import build
        self.assertEqual(build.validate_space(cat, space)[0], [])

    def test_rating_opens_topic_and_changes_are_logged(self):
        from dom_ai.answers import apply
        cat = load_catalog()
        space = blank_space()
        apply(space, cat, [{"kind": "rate", "item": "Praise", "receiving": "like"}], prefer=["affection"])
        it = next(i for c in space["categories"] for i in c["items"] if i["name"] == "Praise as daily practice")
        self.assertEqual(it["receiving"], "like")                   # partial name, matched in the topic being asked
        apply(space, cat, [{"kind": "rate", "item": "Praise as daily practice", "receiving": "must_have"}])
        self.assertEqual(space["revision_log"][-1]["to"], "must_have")
        self.assertIn("interview", space["revision_log"][-1]["reason"])

    def test_session_records_in_interview_mode_only(self):
        f = SpaceFile(blank_space())
        reply = 'Thank you, love.\n<<profile field="forbidden_word" value="Pudding">>\n<<rate item="Praise" receiving="like">>'
        sess = Session(f.path, model=ScriptedModel([reply, "Noted, and I won't use that word."]), mode="interview")
        out = sess.respond("Never call me Pudding. I like praise.")
        self.assertEqual(out[0].text, "Thank you, love.")
        self.assertTrue(sess.space_dirty)
        self.assertEqual(sess.space["safety"]["forbidden_words"], ["Pudding"])
        self.assertTrue(sess.guard.check_output("Hello Pudding"))     # blocked from now on
        play = Session(SpaceFile(blank_space()).path, model=ScriptedModel([reply]))
        self.assertEqual(play.respond("hi")[0].text, "Thank you, love.")  # stripped, not recorded
        self.assertFalse(play.space_dirty)

    def test_profile_cleanup(self):
        from dom_ai.answers import apply_profile
        space = blank_space()
        self.assertIsNotNone(apply_profile(space, "forbidden_word", "Chubby"))
        self.assertIsNone(apply_profile(space, "forbidden_word", "that word"))       # placeholder, not a word
        self.assertEqual(apply_profile(space, "allergy", "none"), "Allergies: none")     # an answer, not an allergy
        self.assertEqual(space["safety"]["none_reported"], ["allergies"])
        self.assertEqual(space["safety"]["forbidden_words"], ["Chubby"])
        self.assertEqual(space["safety"]["allergies"], [])
        apply_profile(space, "timezone", "Denver")
        self.assertEqual(space["sub"]["timezone"], "America/Denver")
        apply_profile(space, "aftercare", "cuddles, long voice notes, morning check-in")
        apply_profile(space, "aftercare", "a cuddle, a long voice note and a morning check-in")  # reworded
        self.assertEqual(space["safety"]["aftercare_preferences"], "a cuddle, a long voice note and a morning check-in")
        apply_profile(space, "aftercare", "water and a blanket")                           # new detail
        self.assertTrue(space["safety"]["aftercare_preferences"].endswith(". water and a blanket"))

    def test_saved_note_kept_in_history_not_shown(self):
        f = SpaceFile(blank_space())
        reply = 'Noted.\n<<profile field="forbidden_word" value="Pudding">>\n<<profile field="pronouns" value="she/her">>'
        sess = Session(f.path, model=ScriptedModel([reply]), mode="interview")
        out = sess.respond("she/her, and never Pudding")
        self.assertEqual(out[0].text, "Noted.")
        last = sess.history[-1].content
        self.assertIn("<<saved: ", last)
        self.assertIn("Pronouns: she/her", last)
        self.assertNotIn("Pudding", last)
        self.assertEqual(sess.display[-1]["text"], "Noted.")

    def test_new_forbidden_word_in_visible_reply_is_rewritten(self):
        f = SpaceFile(blank_space())
        bad = 'Pudding is off the list.\n<<profile field="forbidden_word" value="Pudding">>'
        sess = Session(f.path, model=ScriptedModel([bad, 'That word is gone.\n<<profile field="forbidden_word" value="Pudding">>']),
                       mode="interview")
        out = sess.respond("Never say Pudding")
        self.assertEqual(out[0].text, "That word is gone.")
        self.assertEqual(sess.log[0]["rules"], ["forbidden_words"])

    def test_resumed_interview_prompt_skips_answered(self):
        from dom_ai.persona import interview_prompt
        space = blank_space()
        space["interview"]["status"] = "in_progress"
        space["safety"]["aftercare_preferences"] = "cuddles"
        for c in space["categories"]:
            if c["id"] == "affection":
                c["status"] = "in_progress"
                c["items"][0]["receiving"] = c["items"][0]["giving"] = "like"
                first = c["items"][0]["name"]
        p = interview_prompt(space, load_catalog())
        self.assertIn("Already recorded", p)
        self.assertIn("aftercare: cuddles", p)
        self.assertIn(f"{first}: already rated", p)


class TestAboutHer(unittest.TestCase):
    """What she says about herself is saved in ordinary conversation too, and shapes what the DOM may do."""

    def play(self, *replies, space=None):
        return Session(SpaceFile(space or blank_space()).path, model=ScriptedModel(list(replies)))

    def test_facts_saved_in_conversation(self):
        sess = self.play('Good girl.\n<<profile field="silent_signal" value="stop sign emoji">>\n<<profile field="medical" value="controlled high blood pressure">>'
                         '\n<<profile field="medication" value="blood thinners">>\n<<profile field="forbidden_word" value="fat">>'
                         '\n<<profile field="allergy" value="none">>\n<<profile field="aftercare" value="praise and comfort">>'
                         '\n<<profile field="stop_word" value="Banana">>\n<<profile field="phobia" value="spiders">>\n<<rate item="Praise" receiving="like">>')
        out = sess.respond("Let's use the stop sign emoji as my silent signal. My doctor treats me for high blood pressure, which is controlled, "
                           "with blood thinners. No allergies. Never say fat to me. For aftercare I want praise and comfort")
        self.assertEqual([o.kind for o in out], ["dom", "notice"])
        self.assertTrue(out[1].text.startswith("Saved about you"))
        self.assertNotIn("fat", out[1].text.lower())
        s = sess.space["safety"]
        self.assertEqual((s["nonverbal_signal"], s["medications"], s["forbidden_words"]), ("🛑", "blood thinners", ["fat"]))
        self.assertEqual(s["none_reported"], ["allergies"])
        self.assertEqual(s["safewords"]["stop"], "Red")          # never changed from a conversation
        self.assertEqual(s["phobias"], [])                        # she didn't say that
        self.assertTrue(all(not i["receiving"] for c in sess.space["categories"] for i in c["items"]))
        p = sess.system_prompt()
        self.assertIn("Medications: blood thinners", p)
        self.assertIn("Allergies: none", p)
        self.assertIn("Nobody has asked her about: mental health notes, phobias", p)
        self.assertEqual(sess.guard.check_output("With your blood pressure, we go slowly."), [])
        self.assertTrue(sess.guard.check_output("I want to see blood."))
        self.assertEqual(sess.respond("🛑")[0].kind, "safety")

    def test_claiming_to_save_is_corrected(self):
        line = '\n<<profile field="medication" value="blood thinners">>'
        sess = self.play("I have noted that.", "Thank you for telling me." + line)
        out = sess.respond("I take blood thinners")
        self.assertEqual(out[0].text, "Thank you for telling me.")
        self.assertEqual(sess.space["safety"]["medications"], "blood thinners")
        sess = self.play("I have noted that.")                     # never adds the line: she is told
        out = sess.respond("I take blood thinners")
        self.assertIn("Nothing new was saved", out[1].text)
        self.assertEqual(len(sess.model.calls), 2)
        sess = self.play("You look good in red.")                  # ordinary talk: no retry, no notice
        self.assertEqual(len(sess.respond("I am wearing my red dress")), 1)
        self.assertEqual(len(sess.model.calls), 1)

    def test_fact_survives_a_rejected_draft(self):
        sess = self.play('Hello fatty.\n<<profile field="medication" value="blood thinners">>', "Thank you, Pet.", space=fictional_space())
        sess.space["safety"]["medications"] = ""
        sess.respond("I take blood thinners")
        self.assertEqual(sess.space["safety"]["medications"], "blood thinners")

    def test_unanswered_questions_are_raised_now_and_then(self):
        from dom_ai import questions as q
        space = blank_space()
        space["safety"]["nonverbal_signal"] = "🛑"
        sess = self.play("Good.", space=space)
        note = lambda: "[App: one thing is still open" in sess.model.calls[-1][-1].content
        for _ in range(q.FIRST_AFTER):
            sess.respond("hello")
            self.assertFalse(note())
        sess.respond("hello")
        self.assertTrue(note())                                        # due; but he held off (a scene)
        self.assertIn("aftercare", sess.model.calls[-1][-1].content)
        for _ in range(q.RETRY):
            sess.respond("hello")
            self.assertFalse(note())
        sess.model.replies = ["Tell me, what do you need for aftercare?"]
        sess.respond("hello")
        self.assertEqual(sess.asker.pending, "aftercare_preferences")
        sess = Session.restore(json.loads(json.dumps(sess.to_dict())), SpaceFile(space).path, model=ScriptedModel(
            ['Lovely.\n<<profile field="aftercare" value="cuddles">>\n<<profile field="allergy" value="none">>']))
        out = sess.respond("No idea... cuddles")                       # the pace survives a restart
        self.assertIn("you just asked her", sess.model.calls[-1][-1].content)
        self.assertEqual(sess.space["safety"]["aftercare_preferences"], "cuddles")
        self.assertFalse(sess.space["safety"]["none_reported"])         # that "No" wasn't about allergies
        sess.respond("Red")
        for _ in range(q.EVERY):
            sess.respond("hello")
            self.assertFalse(note())
        sess.respond("hello")
        self.assertIn("medical conditions", sess.model.calls[-1][-1].content)

    def test_no_questions_during_a_scene(self):
        from dom_ai import questions as q
        sess = self.play("Stay on your knees.", "Good.")
        sess.asker.wait = 0
        sess.respond("I am kneeling, Sir")
        self.assertNotIn("still open", sess.model.calls[-1][-1].content)
        self.assertEqual(sess.asker.wait, q.RETRY)
        for _ in range(q.RETRY):
            sess.respond("thank you")
        sess.respond("thank you")                                       # the scene is over: asks now
        self.assertIn("still open", sess.model.calls[-1][-1].content)
        for calm in ("Are we ready for a scene yet?", "Good evening. How was work?", "I had to stop at the shop"):
            self.assertFalse(q.in_scene([calm]), calm)

    def test_no_answers_a_question(self):
        from dom_ai import questions as q
        self.assertTrue(q.plain_no("None, Sir."))
        for unclear in ("no, not now", "No idea", "I'd rather not say", "no but I hate spiders", "Nothing but dentists"):
            self.assertFalse(q.plain_no(unclear), unclear)
        sess = self.play("That is good.")                                # recorded even if the model says nothing
        sess.asker.pending = "phobias"
        sess.respond("No, nothing")
        self.assertEqual(sess.space["safety"]["none_reported"], ["phobias"])
        self.assertNotIn("phobias", q.unanswered(sess.space))
        self.assertIn("rating_form", q.unanswered(sess.space))

    def test_health_holds_kinks_until_decided(self):
        from dom_ai import profile
        space, cat = fictional_space(), load_catalog()
        ids = {i["id"] for c in cat["categories"] for i in c["items"]}
        for rule in json.loads(profile.HEALTH_RISKS.read_text())["rules"].values():
            self.assertEqual(set(rule["items"]) - ids, set())
        iid = "distance.self_administered_impact_self_spanking"
        where = lambda: [k for k in ("core", "held", "blocked") if iid in [i.id for i in getattr(play_scope(space, cat), k)]]
        self.assertEqual(where(), ["held"])
        profile.decide(space, {iid: "keep"})
        self.assertEqual(where(), ["core"])
        profile.decide(space, {iid: "aside"})
        self.assertEqual(where(), ["blocked"])
        profile.decide(space, {iid: "undecided"})
        self.assertEqual(where(), ["held"])
        profile.decide(space, {"edge.breath_play": "keep"})       # never directed remotely, whatever she chooses
        self.assertIn("edge.breath_play", [i.id for i in play_scope(space, cat).blocked])
        with self.assertRaises(ValueError):
            profile.decide(space, {"affection.aftercare": "aside"})
        from dom_ai.space import build
        self.assertEqual(build.validate_space(cat, space)[0], [])
        self.assertEqual(profile.rules(blank_space()), {})

    def test_settings_answers(self):
        import urllib.error
        from dom_ai import store
        app, call = api_server(self)
        path = store.SPACES_DIR / "plover.json"
        path.write_text(json.dumps(fictional_space()))
        safety = lambda: json.loads(path.read_text())["safety"]
        self.assertIsNone(call("/api/about?space=__new__")["fields"])
        d = call("/api/about?space=plover.json")
        self.assertIn("allergies", d["blank"])
        put = lambda key, value: call("/api/about", {"space": "plover.json", "key": key, "value": value})
        self.assertEqual(put("allergies", None)["none"], ["allergies"])
        d = put("allergies", ["latex", " ", "latex"])
        self.assertEqual((d["values"]["allergies"], d["none"]), (["latex"], []))
        self.assertEqual(put("timezone", "Eastern")["values"]["timezone"], "America/New_York")
        self.assertEqual(put("name_use", "public")["values"]["name_use"], "public")
        put("nonverbal_signal", "stop sign")
        self.assertEqual(safety()["nonverbal_signal"], "🛑")
        for key, value in (("nonverbal_signal", "ok"), ("stop", "Yellow"), ("stop", ""), ("stop", None), ("experience_level", "x"), ("timezone", "Mars"),
                           ("forbidden_words", ["Pet"]), ("allergies", "latex"), ("medications", "x" * 900), ("nope", "x")):
            with self.assertRaises(urllib.error.HTTPError) as e:
                put(key, value)
            self.assertEqual(e.exception.code, 400, key)
        d = call("/api/about", {"space": "plover.json", "review": {"impact.paddles": "aside"}})
        self.assertIn("aside", [i["choice"] for g in d["review"] for i in g["items"] if i["id"] == "impact.paddles"])
        self.assertIn("impact.paddles", call("/api/ratings?space=plover.json")["form"]["withheld"])


class TestSaving(unittest.TestCase):
    def test_session_round_trip(self):
        f = SpaceFile(fictional_space())
        sess = Session(f.path, model=ScriptedModel(["Hello, Pet.", "Good."]))
        sess.open()
        sess.respond("Yellow")
        data = json.loads(json.dumps(sess.to_dict()))
        back = Session.restore(data, f.path, model=ScriptedModel(["Welcome back."]))
        self.assertEqual(back.id, sess.id)
        self.assertEqual([m.content for m in back.history], [m.content for m in sess.history])
        self.assertEqual([d["kind"] for d in back.display], ["verse", "dom", "sub", "dom"])
        back.respond("hi")
        roles = [m.role for m in back.history]
        self.assertTrue(all(a != b for a, b in zip(roles, roles[1:])))

    def test_space_written_with_backup_and_new_sub_file(self):
        from dom_ai import store
        path = store.SPACES_DIR / "testa.json"
        path.write_text(json.dumps(fictional_space()))
        sess = Session(path, model=ScriptedModel(["ok"]))
        self.assertIsNone(store.save_space(sess))                 # nothing changed: nothing written
        sess.set_name("sub", "Little Star", "manual")
        ev = store.save_space(sess)
        self.assertEqual(ev["file"], "testa.json")
        self.assertTrue((store.SPACES_DIR / ev["backup"]).exists())
        self.assertEqual(json.loads(path.read_text())["sub"]["address"]["preferred"], "Little Star")
        self.assertEqual(oct(path.stat().st_mode & 0o777), "0o600")
        sess.set_name("dom", "Daddy K", "manual")
        self.assertIsNone(store.save_space(sess)["backup"])     # one backup per session
        new = Session(TEMPLATE, model=ScriptedModel(["ok"]))
        new.set_name("sub", "Rosie", "manual")
        self.assertEqual(store.save_space(new)["file"], "rosie.json")
        self.assertEqual(json.loads(TEMPLATE.read_text())["sub"]["address"]["preferred"], None)  # template untouched

    def test_web_saves_and_resumes(self):
        app, call = api_server(self)
        d = call("/api/start", {"space": "__new__", "mode": "play"})
        sid = d["session"]
        d = call("/api/message", {"session": sid, "text": "call me Juniper"})
        self.assertEqual(d["saved"]["space_file"], "juniper.json")
        self.assertTrue(any(e["event"] == "space_saved" for e in d["events"]))
        listed = call("/api/sessions")["sessions"]
        self.assertEqual(listed[0]["id"], sid)
        self.assertEqual(listed[0]["sub"], "Juniper")
        app.sessions.clear()                                         # as if the app was restarted
        r = call("/api/resume", {"session": sid})
        self.assertEqual(r["sub"], "Juniper")
        self.assertEqual([m["kind"] for m in r["display"]], ["verse", "dom", "sub", "dom"])
        self.assertEqual(r["events"][0]["event"], "resumed")
        self.assertEqual(r["outputs"], [])                           # just now: no welcome-back greeting
        self.assertEqual(call("/api/message", {"session": sid, "text": "hi"})["outputs"][0]["kind"], "dom")
        import urllib.error
        with self.assertRaises(urllib.error.HTTPError):
            call("/api/resume", {"session": "../../etc/passwd"})

    def test_rating_form(self):
        import urllib.error
        from dom_ai import store
        app, call = api_server(self)
        path = store.SPACES_DIR / "ibis.json"
        path.write_text(json.dumps(fictional_space()))
        def rating(iid):
            return next(i for c in json.loads(path.read_text())["categories"] for i in c["items"] if i["id"] == iid)
        self.assertIsNone(call("/api/ratings?space=__new__")["form"])
        f = call("/api/ratings?space=ibis.json")
        self.assertEqual(f["form"]["state"]["ratings"]["orgasm.ruined_orgasms"]["receiving"], "soft_limit")
        self.assertIn("edge.breath_play", f["form"]["withheld"])

        # With no conversation open: saved to the file, backed up once however many answers.
        for value in ("like", "must_have", "interested"):
            call("/api/ratings", {"space": "ibis.json", "items": {"orgasm.ruined_orgasms": {"receiving": value, "later": False}}})
        self.assertEqual(rating("orgasm.ruined_orgasms")["receiving"], "interested")
        self.assertEqual(len(list(store.SPACES_DIR.glob(".ibis.backup-*"))), 1)

        # With two open: both use the new answers, and neither writes the old ones back.
        one, two = (call("/api/start", {"space": "ibis.json", "mode": "play"})["session"] for _ in range(2))
        call("/api/ratings", {"session": one, "items": {"orgasm.ruined_orgasms": {"receiving": "hard_limit"},
                                                         "edge.breath_play": {"receiving": "like"}}})
        for sid in (one, two):
            self.assertIn("orgasm.ruined_orgasms", [i.id for i in app.sessions[sid].scope.blocked])
            call("/api/message", {"session": sid, "text": "hi"})
        self.assertEqual(rating("orgasm.ruined_orgasms")["receiving"], "hard_limit")
        self.assertIsNone(rating("edge.breath_play")["receiving"])             # withheld: can't be rated

        # Later takes a rated kink out of play; a note alone doesn't bring it back; undoing does.
        iid = "affection.using_real_names"
        in_play = lambda: iid in [i.id for i in app.sessions[one].scope.core + app.sessions[one].scope.supporting]
        self.assertTrue(in_play())
        d = call("/api/ratings", {"session": one, "items": {iid: {"later": True}}})
        self.assertIn(iid, d["state"]["deferred_items"])
        self.assertFalse(in_play())
        call("/api/ratings", {"session": one, "items": {iid: {"note": "only in private"}}})
        self.assertFalse(in_play())
        call("/api/ratings", {"session": one, "items": {iid: {"later": False}}})
        self.assertTrue(in_play())
        self.assertIn("only in private", app.sessions[one].system_prompt())
        call("/api/ratings", {"session": one, "items": {"orgasm.ruined_orgasms": {"later": True}}})
        self.assertIn("orgasm.ruined_orgasms", [i.id for i in app.sessions[one].scope.blocked])

        # A topic refused goes out of play as a whole.
        call("/api/ratings", {"session": one, "gates": {"affection": "no"}})
        self.assertFalse(in_play())
        for bad in ({"gates": {"nope": "yes"}}, {"gates": {"affection": []}}, {"items": {"nope.x": {}}}, {"items": {iid: {"receiving": {}}}},
                    {"items": {iid: {"note": "x" * 2000}}}, {"items": {iid: {"notes": "x"}}}, {"items": []}):
            with self.assertRaises(urllib.error.HTTPError) as e:
                call("/api/ratings", {"session": one, **bad})
            self.assertEqual(e.exception.code, 400)

    def test_latest_conversation_first(self):
        from dom_ai import store
        a, b = (Session(TEMPLATE, model=ScriptedModel(["ok"])) for _ in range(2))
        # b is later, though its text sorts first: the clocks went back in between
        for sess, at in ((a, "2099-11-01T01:30:00-06:00"), (b, "2099-11-01T01:10:00.500000-07:00")):
            sess.updated_at = at
            store.save_session(sess)
            self.addCleanup(store.session_path(sess.id).unlink)
        self.assertEqual([s["id"] for s in store.list_sessions()[:2]], [b.id, a.id])

    def test_default_space(self):
        from dom_ai import store, web
        (store.SPACES_DIR / "heron.json").write_text(json.dumps(fictional_space()))
        self.assertEqual(web.find_space("Heron"), "heron.json")
        self.assertEqual(web.find_space("heron.json"), "heron.json")
        self.assertIsNone(web.find_space("nobody"))
        app, call = api_server(self)
        self.assertIsNone(call("/api/spaces")["default"])
        app.default_space = "heron.json"
        self.assertEqual(call("/api/spaces")["default"], "heron.json")

    def test_welcome_back_after_a_break(self):
        from dom_ai import store
        app, call = api_server(self)
        sid = call("/api/start", {"space": "__new__", "mode": "play"})["session"]
        self.assertEqual(call("/api/welcome", {"session": sid})["outputs"], [])      # no break: nothing said
        sess = app.sessions.pop(sid)
        sess.updated_at = "2026-01-01T09:00:00+00:00"
        store.save_session(sess)
        before = len(app.model.calls)
        r = call("/api/resume", {"session": sid})
        self.assertEqual((r["outputs"], r["greet"], len(r["display"])), ([], True, 2))
        self.assertEqual(len(app.model.calls), before)                                # shown without the model
        self.assertEqual(len(call("/api/welcome", {"session": sid})["outputs"]), 1)
        self.assertIn("come back", app.model.calls[-1][-1].content)
        self.assertEqual(call("/api/welcome", {"session": sid})["outputs"], [])      # only once

    def test_reload_during_the_opening_message(self):
        import threading
        from dom_ai import store
        app, call = api_server(self)
        (store.SPACES_DIR / "teal.json").write_text(json.dumps(fictional_space()))
        writing, go, chat = threading.Event(), threading.Event(), app.model.chat

        def slow(*a, **k):
            writing.set()
            go.wait(5)
            return chat(*a, **k)

        app.model.chat = slow
        got = []
        ts = [threading.Thread(target=lambda: got.append(call("/api/start", {"space": "teal.json", "mode": "play", "auto": True})))
              for _ in range(2)]
        ts[0].start()
        writing.wait(5)
        ts[1].start()
        go.set()
        for t in ts:
            t.join()
        self.assertEqual(got[0]["session"], got[1]["session"])
        self.assertEqual(sum("display" in g for g in got), 1)
        new = call("/api/start", {"space": "teal.json", "mode": "play"})             # the button: always a new one
        self.assertNotEqual(new["session"], got[0]["session"])
        self.assertTrue(all(s["opened"] for s in call("/api/sessions")["sessions"] if s["space_file"] == "teal.json"))


class TestSpeech(unittest.TestCase):
    def test_spoken_text(self):
        from dom_ai.speech import spoken_text as t
        self.assertEqual(t("**Good evening**, Wren 🛑"), "Good evening, Wren.")
        self.assertEqual(t("Two things:\n1. How are you?\n2. Are you ready?"), "Two things:\nHow are you?\nAre you ready?")
        self.assertEqual(t("Rate these:\n\n1. a\n\n2. b\n\n3. c\n\n4. d\n\nTake your time."), "Rate these:\nTake your time.")
        self.assertEqual(t("| a | b |\n|---|---|\n| c | d |"), "")
        self.assertNotIn("[[", t("Hello [[volm 1]] there"))

    def test_profiles_and_fallback(self):
        from unittest import mock
        from dom_ai.speech import SpeechError, kokoro, load_speech, mac_say
        self.assertEqual(load_speech("none").voices(), [])
        with self.assertRaises(SpeechError):
            load_speech("nonsense")
        with mock.patch.object(kokoro.KokoroEngine, "voices", return_value=[]):
            e = load_speech("kokoro")                       # not installed: the Mac voices stand in
        self.assertIsInstance(e, mac_say.MacSayEngine)
        self.assertIn("setup_voice.sh", e.notice)

    def test_onyx_is_the_default(self):
        cfg = json.loads((KINK_SPACE_DIR.parent / "dom_ai/config/speech.json").read_text())
        self.assertEqual((cfg["active"], cfg["profiles"]["kokoro"]["voice"]), ("kokoro", "am_onyx"))

    def test_settings(self):
        from dom_ai import settings
        e = fake_speech()
        settings.PATH.unlink(missing_ok=True)
        s = settings.speech_settings(e)
        self.assertEqual((s["on"], s["voice"], s["speed"]), (False, "m1", 1.0))
        s = settings.update_speech(e, {"voice": "m2", "on": True, "speed": 1.1})
        self.assertEqual((s["on"], s["voice"], s["speed"]), (True, "m2", 1.1))
        before = settings.PATH.read_text()
        for bad in ({}, {"x": 1}, {"voice": "zz"}, {"voice": ["m1"]}, {"shown": ["m1"]},
                    {"speed": 9}, {"speed": True}, {"on": "yes"}, {"on": False, "speed": 9}, []):
            with self.assertRaises(ValueError):
                settings.update_speech(e, bad)
        self.assertEqual(settings.PATH.read_text(), before)
        other = fake_speech("other")                        # another engine has its own voice choices
        self.assertEqual(settings.speech_settings(other)["voice"], "m1")
        settings.update_speech(other, {"voice": "f1"})
        self.assertEqual(settings.speech_settings(e)["voice"], "m2")
        settings.PATH.write_text("not json")                # a damaged file means defaults, not a crash
        self.assertEqual(settings.speech_settings(e)["voice"], "m1")
        settings.PATH.unlink()

    def test_only_his_checked_messages_can_be_spoken(self):
        import urllib.error, urllib.request
        from dom_ai import settings, web
        settings.PATH.unlink(missing_ok=True)
        app, call = api_server(self)
        app.speech = fake_speech()
        self.assertEqual(call("/api/settings")["speech"]["voice"], "m1")
        call("/api/settings", {"speech": {"voice": "f2", "speed": 0.8}})
        d = call("/api/start", {"space": "__new__", "mode": "play"})
        sid = d["session"]
        self.assertEqual([o["n"] for o in d["outputs"]], [0, 1])
        stop = call("/api/message", {"session": sid, "text": "Red"})["outputs"]
        self.assertEqual([(o["kind"], o["n"]) for o in stop], [("safety", 3)])
        self.assertEqual(app.speak(sid, 1), b"RIFF")
        self.assertEqual(app.speak(sid, 3), b"RIFF")
        self.assertEqual([x[1:] for x in app.speech.said], [("f2", 0.8)] * 2)
        for bad in (0, 2, 4, -1, "1", None, True):     # verse, her message, out of range, not a number
            with self.assertRaises(ValueError):
                app.speak(sid, bad)
        app.preview("m1", 1.0)
        self.assertEqual(app.speech.said[-1], (web.PREVIEW_TEXT, "m1", 1.0))
        app.speech.broken = True
        with self.assertRaises(urllib.error.HTTPError) as e:
            call("/api/speak", {"session": sid, "n": 1})
        self.assertEqual(e.exception.code, 503)
        self.assertEqual(call("/api/message", {"session": sid, "text": "hi"})["outputs"][0]["kind"], "dom")  # chat unaffected
        settings.PATH.unlink()


class TestDomGender(unittest.TestCase):
    def test_titles_follow_the_choice(self):
        from dom_ai.space import dom_address, set_dom_gender
        cat, s = load_catalog(), fictional_space()           # prefers "Sir"
        set_dom_gender(s, cat, "female")
        hon = s["dom"]["honorifics"]
        self.assertIn("Mistress", hon["accepted"])
        self.assertNotIn("Sir", hon["accepted"])
        self.assertIsNone(hon["preferred"])
        self.assertEqual(dom_address(s), "Ma'am")
        hon["custom"], hon["preferred"] = ["Falconer"], "Falconer"
        set_dom_gender(s, cat, "male")
        self.assertEqual(dom_address(s), "Falconer")           # a name she made up is kept
        from dom_ai.space import build
        self.assertEqual(build.validate_space(cat, s)[0], [])
        with self.assertRaises(ValueError):
            set_dom_gender(s, cat, "king")

    def test_model_is_told(self):
        sess, model = make_session(["ok"])
        self.assertIn("You are a man", sess.system_prompt())
        sess.set_dom_gender("female", "settings")
        self.assertIn("You are a woman", sess.system_prompt())
        sess.respond("hi")
        sess.respond("hi again")
        self.assertIn("to be a woman", model.calls[0][-1].content)
        self.assertNotIn("to be a woman", model.calls[1][-1].content)   # said once
        sess.set_dom_gender("male", "settings")
        sess.set_dom_gender("female", "settings")
        self.assertEqual(sess.next_notes, [])

    def test_interview_asks_and_records(self):
        f = SpaceFile(blank_space())
        sess = Session(f.path, model=ScriptedModel(['Good.\n<<profile field="dom_gender" value="a woman">>',
                                                    'Good.\n<<profile field="dom_gender" value="woman">>']), mode="interview")
        self.assertIn("a man or a woman", sess.system_prompt())
        sess.respond("hm")
        self.assertEqual(sess.dom_gender, "male")            # unclear: skipped, not guessed
        sess.respond("I'd like you to be a woman")
        self.assertEqual(sess.dom_gender, "female")
        self.assertIn("Mistress", sess.system_prompt())

    def test_settings_page(self):
        import urllib.error
        from dom_ai import settings, store
        settings.PATH.unlink(missing_ok=True)
        app, call = api_server(self)
        app.speech = fake_speech()
        self.assertIsNone(call("/api/settings?space=__new__")["about"])
        from dom_ai import web
        for page in ("index.html", "settings.html"):        # every file a page loads is served
            html = (web.WEB_DIR / page).read_text()
            for asset in re.findall(r'<(?:script src|link rel="stylesheet" href)="([^"]+)"', html):
                self.assertIn(asset, web.ASSETS)
                self.assertTrue((web.WEB_DIR / asset[1:]).is_file())
        with self.assertRaises(urllib.error.HTTPError):
            call("/api/settings", {"space": "__new__", "dom_gender": "female"})
        path = store.SPACES_DIR / "gull.json"
        path.write_text(json.dumps(fictional_space()))
        d = call("/api/settings", {"space": "gull.json", "dom_gender": "female"})    # no session open
        self.assertEqual((d["about"]["dom_gender"], d["speech"]["voice"]), ("female", "f1"))
        self.assertEqual(json.loads(path.read_text())["dom"]["gender"], "female")
        one = call("/api/start", {"space": "gull.json", "mode": "play"})
        two = call("/api/start", {"space": "gull.json", "mode": "play"})
        self.assertEqual(one["dom_gender"], "female")
        call("/api/settings", {"session": one["session"], "sub": "Gull"})
        self.assertEqual(app.sessions[two["session"]].sub_name, "Gull")              # both conversations follow
        self.assertEqual(json.loads(path.read_text())["sub"]["address"]["preferred"], "Gull")
        app.speak(one["session"], 1)
        self.assertEqual(app.speech.said[-1][1], "f1")
        call("/api/settings", {"session": one["session"], "speech": {"voice": "f2"}})
        d = call("/api/settings", {"session": one["session"], "dom_gender": "male"})
        self.assertEqual(d["speech"]["voice"], "m1")                                 # his voice wasn't touched
        for bad in ({"dom_gender": "x"}, {"sub": "Piggy"}, {"sub": 3}, {"sub": "A", "dom": "B"}, {"nope": "x"}):
            with self.assertRaises(urllib.error.HTTPError):
                call("/api/settings", {"session": one["session"], **bad})
        settings.PATH.unlink()


def fake_speech(key="fake"):
    from dom_ai.speech import SpeechEngine, SpeechError, Voice

    class Fake(SpeechEngine):
        broken = False

        def voices(self):
            return [Voice("f1", "F1", "female", "US"), Voice("f2", "F2", "female", "UK"),
                    Voice("m1", "M1", "male", "US"), Voice("m2", "M2", "male", "UK")]

        def synthesize(self, text, voice, speed=1.0):
            if self.broken:
                raise SpeechError("broken")
            self.said.append((text, voice, speed))
            return b"RIFF"

    e = Fake(voice="m1", voice_female="f1")
    e.key, e.said = key, []
    return e


if __name__ == "__main__":
    unittest.main()
