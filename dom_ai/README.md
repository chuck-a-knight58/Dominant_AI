# dom_ai: Kubla Khan

The conversation engine for Dominant AI. It reads a SUB's KINK_SPACE (`../kink_space/spaces/*.json`), builds Kubla Khan's instructions from it, and talks to a **local** language model. Safety rules run in code, both before and after every model call.

Standard-library Python 3.10+. Nothing leaves the machine with the default model profile.

## Quick start

```sh
brew install llama.cpp                                 # one time: the local model server
python3 -m dom_ai serve                                # terminal 1: start the model (wait for "server is listening")
python3 -m dom_ai chat kink_space/spaces/chabi.json    # terminal 2: talk to Kubla Khan
```

**Web app (one page):**

```sh
python3 -m dom_ai serve      # terminal 1: the model
python3 -m dom_ai web        # terminal 2: then open http://127.0.0.1:8765/
```

Using the page:
1. Pick a KINK_SPACE (or "New SUB" for a blank one) and a mode: **Conversation / play**, or **Interview** (Kubla Khan runs the verbal interview from `kink_space/INTERVIEW.md`).
2. Press **Start session**. The conversation appears in the scroll box.
3. The side panel shows safety events (safewords, rejected drafts and rewrites, emergency breaks) and reply times as the conversation goes.
4. **Saving is automatic.** After every message the conversation is saved to `kink_space/sessions/<id>.json`, and any names or interview answers are written to her KINK_SPACE file. The side panel's **Saved** line shows when it last saved and which file. **Download** still gives you a JSON copy of the conversation.
5. **Names update live.** When she gives a new name for herself or for him, every message label in the scroll box changes to the new name, including earlier ones, along with the side panel. Two things spot a name change:
   - her own message ("call me X", "my name is X", "I'll call you X");
   - a hidden `<<names sub="X" dom="Y">>` line the model adds when it accepts a name given less directly ("Let's use Daddy K"). It is removed before the reply is checked or shown.
   
   The **rename** buttons in the side panel change a name by hand. A forbidden word is refused as a name. Changes also update Kubla Khan's instructions and the fixed safety messages, and are saved to her KINK_SPACE.
6. **Resuming.** Pick a conversation from **Saved** and press **Resume**. The whole conversation is redrawn and carries on where it stopped, even after the app or the Mac restarts. If more than 30 minutes have passed, Kubla Khan welcomes her back first. Resuming a long conversation takes a while (about 75 s for 10 messages on the M4 Pro) while the model rereads it.
7. **Interview answers are recorded.** In interview mode Kubla Khan adds hidden lines at the end of his reply for each answer she gave (topic yes / no / later, kink ratings, and details such as pronouns, timezone, silent signal, forbidden words, allergies, medical notes, aftercare, experience). The app removes them before the reply is checked or shown, and saves them through the same merge as the rating form (`kink_space/build.py import_answers`), so category statuses, deferrals and the revision log work the same way. Each change appears in **Events** ("Saved to her KINK_SPACE: Praise as daily practice: receiving Like"). A new forbidden word is blocked from his very next reply. A later interview session lists what's already recorded, so he skips it.

8. **Replaying a transcript.** **Replay…** takes a downloaded transcript (or a saved session file from `kink_space/sessions/`) and sends her messages from it one at a time, waiting for each reply. His old replies aren't reused: the current model answers each one fresh, so this is a quick way to compare models or prompt changes. With no session open it starts one using the KINK_SPACE and mode chosen above. A green bar shows progress, with **Pause** and **Stop**; an error pauses the replay. Safewords in the transcript act just as they did the first time.

The page has an ancient-temple look (vermilion pillars, tiled roof, gold leaf, rice-paper message scrolls) and a fixed **"For entertainment purposes only"** disclaimer at the bottom. It uses only fonts already on the Mac, so nothing is loaded from the internet.

**Where things are saved** (all local, readable by your user account only):

| What | Where |
|---|---|
| Conversations | `kink_space/sessions/<id>.json` |
| Her KINK_SPACE | `kink_space/spaces/<name>.json`. A "New SUB" session gets a new file named after her (e.g. `wren.json`) the first time something is saved. |
| Backups | `.<name>.backup-<date-time>.json` next to her KINK_SPACE, made the first time each session changes an existing file |

A KINK_SPACE that would fail validation is never written; the Events panel says so instead.

The page only works from this machine. Each run makes a new access token that is embedded in the page, so other websites can't call its API.

**Replaying an old transcript** (for comparing models):

```sh
python3 -m dom_ai.replay kink_space/spaces/chabi_session1_transcript.md --out kink_space/spaces/chabi_session1_replay_gemma4.md
```

This sends the SUB's messages, verbatim and in order, through the running web app. It writes a side-by-side markdown comparison with the original replies, plus a `.json` file of the raw results.

Other commands:

| Command | What it does |
|---|---|
| `python3 -m dom_ai status` | Is the model reachable? |
| `python3 -m dom_ai models` | List model profiles (`*` = active) |
| `python3 -m dom_ai prompt SPACE` | Print the instructions Kubla Khan gets for that SUB |
| `python3 -m dom_ai chat SPACE --transcript FILE.jsonl` | Also save the conversation locally |
| `python3 -m dom_ai chat SPACE --mode interview` | Kubla Khan runs the verbal interview instead of play |
| `python3 -m unittest discover -s dom_ai/tests -t .` | Run the tests (fictional SUB, no model needed) |

Run these from the repo root.

## Current model

**Gemma 4 31B heretic** (`coder3101/gemma-4-31B-it-heretic`, Apache-2.0). It's an uncensored build of Google's Gemma 4 31B. The GGUF comes from `mradermacher/gemma-4-31B-it-heretic-i1-GGUF`, quant **i1-IQ3_M** (14.4 GB), stored in `~/Models/gemma-4-31b-heretic/` with its SHA-256 in `SHA256SUMS`.

IQ3_M is the largest quant that fits the ~16 GB the GPU can use on a 24 GB Mac. On a 32 GB+ Mac, or a 24 GB graphics card, download `Q4_K_M` (18.7 GB) instead and change `runtime.model_path`.

## Changing the model

All model access goes through one interface, `dom_ai/llm/base.py` (`ChatModel`: `chat`, `stream`, `health`, `count_tokens`). Nothing else in the app knows which model is running.

- **A different model on the same kind of server** (another GGUF, or Ollama, LM Studio, vLLM, OpenRouter): add a profile to `config/models.json` and set `"active"` to it, or run with `DOM_AI_MODEL=<profile>`. A profile has:
  - `backend`: `openai_compatible` covers all the servers above;
  - `base_url`, `model`, `context_tokens`;
  - `generation`: max_tokens, temperature, top_p;
  - `extra_body`: model-specific request fields;
  - optionally `runtime`: how `serve` starts a local server;
  - optionally `api_key_env`: for hosted services.
- **A different kind of model API:** write a class implementing `ChatModel` in `dom_ai/llm/`, then add it to `BACKENDS` in `dom_ai/llm/__init__.py`.

Never point a real SUB's KINK_SPACE at a hosted model. It holds health and sexual-preference data.

## How a message is handled

1. **Before the model** (`safety.py`, `config/safety.json`):
   - **Safeword or silent signal:** the message is never sent to the model. A fixed stop message goes out, and for the rest of the session the model is told the scene has ended and to give aftercare.
   - **Possible medical problem or crisis** (chest pain, bleeding that won't stop, self-harm): the scene breaks and fixed emergency information (911 / 988) goes out.
   - **Yellow / Green:** passed on as a note to the model.
2. **The model** gets a system prompt from `persona.py`. It lists only what she **allowed**:
   - kinks rated Interested or higher, in remote or self mode, from finished topics;
   - Indifferent items, as supporting elements only;
   - soft limits, as "ask first".
   
   Hard limits, withheld items, deferred topics and in-person items are **not named**. If her phase-1 topics aren't finished, it says no scenes yet.
3. **After the model:** the draft is checked for:
   - her forbidden words;
   - trigger topics (switched on from her triggers, medications and withheld reasons, e.g. weight, skin-breaking, breath);
   - blocked kinks;
   - anything involving minors.
   
   A failing draft is rewritten up to 2 times without feeding it back. If it still fails, a fixed calm line is sent instead.

Every session starts with the Xanadu verse, which comes from `kink_space/source/meta.json`.

## Files

| File | Role |
|---|---|
| `__main__.py` | Command line |
| `session.py` | One conversation; history trimmed to the context window; roles kept alternating |
| `persona.py` | Kubla Khan's instructions from the KINK_SPACE |
| `safety.py` + `config/safety.json` | Rules enforced in code |
| `space.py` | What's in play (reuses `kink_space/build.py` for scene readiness) |
| `llm/` | Model interface and backends |
| `runtime.py` | Starts the local llama.cpp server from a profile |
| `web.py` + `web/index.html` | One-page web app (standard library HTTP server) |
| `names.py` | Notices name changes (her message, or the model's hidden tag) |
| `answers.py` | Reads the interview's hidden answer lines and applies them to her KINK_SPACE |
| `store.py` | Saves and loads conversations; writes KINK_SPACE files with a backup first |
| `replay.py` | Replays a transcript's SUB messages through the web app and compares replies |
| `config/models.json` | Model profiles |

## Known limits (prototype)

- The keyword checks are deliberately broad, so harmless replies are sometimes rewritten (for example "belly" or "minor"). Tune the patterns in `config/safety.json`.
- A new conversation doesn't remember earlier ones; only **Resume** carries a conversation on. No scheduled good-morning / good-night messages yet.
- **Recorded answers are only as good as the model's reading of them.** In testing it sometimes saved a guess (e.g. privacy "public" when she hadn't said), and it can only match numbered answers to kinks it actually listed. Check the Events panel; the rating form stays the most reliable way to collect ratings. A changed rating is logged in the KINK_SPACE's `revision_log`, and the backup has the file as it was before the session.
- Recording happens only in interview mode. Name changes are saved in both modes.
- Replies are checked whole before she sees them, so there's no word-by-word streaming in chat.
- **Memory on a 24 GB Mac:** the server takes ~14.5 GB, and other apps get pushed into swap. On 2026-12-14 that measured ~10 GB of swap in use and 12% memory free. Close heavy apps while chatting. On 32 GB+ this is a non-issue.
- **Speed (M4 Pro, 24 GB):**
  - ~9 tokens/s generation;
  - ~20 s for the first reply of a session, while the instructions are processed (longer in interview mode, whose instructions are bigger);
  - ~4–5 s per reply after that, because the server reuses the cached prompt. Keep the system prompt stable to keep it that way.
- **The llama-server listens on 127.0.0.1 only, but with no API key,** so other programs, and web pages open in a browser, on this machine could use the model. They can't read the KINK_SPACE. Add `--api-key` (and `api_key_env` in the profile) before this is shared with anyone.
