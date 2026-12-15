"""Tests for dom_ai with a FICTIONAL test SUB and the scripted model (no real model needed).

    python3 -m unittest discover -s dom_ai/tests -t .
"""
from __future__ import annotations

import copy
import json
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
    from dom_ai import store, web
    root = Path(_TMP.name)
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
            self.assertEqual(call("/api/rename", {"session": sid, "who": "dom", "name": "Daddy K"})["dom"], "Daddy K")
            with self.assertRaises(urllib.error.HTTPError):
                call("/api/rename", {"session": sid, "who": "dom", "name": ""})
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
        self.assertIsNone(apply_profile(space, "allergy", "none"))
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

    def test_welcome_back_after_a_break(self):
        from dom_ai import store
        app, call = api_server(self)
        sid = call("/api/start", {"space": "__new__", "mode": "play"})["session"]
        sess = app.sessions.pop(sid)
        sess.updated_at = "2026-01-01T09:00:00+00:00"
        store.save_session(sess)
        r = call("/api/resume", {"session": sid})
        self.assertEqual(len(r["outputs"]), 1)
        self.assertTrue(r["events"][0]["greeted"])
        self.assertIn("come back", app.model.calls[-1][-1].content)


if __name__ == "__main__":
    unittest.main()
