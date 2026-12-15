# Deployment Planning

**Status:** tabled on 2026-11-28, resumed 2026-12-14. **Decided 2026-12-14: Kubla Khan runs on a local open-weight model on the SUB's own machine.** See [Decision: local model](#decision-local-model-on-the-subs-machine).

The project will eventually be a web app. The current prototype (`kink_space/`) supplies:

- the data model: the catalog, the KINK_SPACE schema, one JSON document per SUB;
- the logic in `build.py`: validation, importing form answers, scene readiness, deferrals, the next topic;
- a working rating form (`source/form_page.html`).

## Decide first: which AI model can power Kubla Khan

Anthropic's usage policy doesn't allow using Claude to generate sexually explicit content. The interview, protocol, tasks, check-ins and praise could likely run on Claude; explicit scene play probably cannot. Other providers draw this line differently, and some require adults-only verification. Compare each candidate provider's current terms before designing anything else.

### Findings, 2026-11-28 (from secondary sources; confirm against each provider's own policy page)

| Provider | Explicit adult text | Notes |
|---|---|---|
| **Anthropic (Claude)** | **Not allowed** | The usage policy's "Do Not Generate Sexually Explicit Content" standard covers sex acts, fetish and fantasy content and erotic chat, with no carve-out for fiction. It applies to the API and to Claude on Bedrock and Azure. Enforcement can mean warnings, throttling, suspension or termination. |
| **OpenAI** | **Not available in practice** | The "erotica for verified adults" plan (announced Oct 2025) was delayed and then reportedly shelved indefinitely in 2026. The Model Spec still says not to generate erotica outside narrow contexts. No confirmed adult option for API developers. |
| **Google (Gemini)** | **Not allowed** | Bars content made for pornography or sexual gratification. |
| **xAI (Grok)** | **No categorical ban** on fictional adult text | Bans sexualizing minors and sexual content about real people. No explicit allowlist, so confirm before relying on it. |
| **Mistral** | **Unclear** | Sources conflict on the hosted API. Its open-weight models can be self-hosted. |
| **Self-hosted open-weight models, or "uncensored" hosting providers** | **Generally allowed** by their terms | Fewer built-in safety behaviours, so the app must enforce every safety rule in code. Check each model's license and each host's terms. |

### Primary sources read, 2026-11-28

| Source | What it says | Reading |
|---|---|---|
| **Anthropic Usage Policy** (effective Nov 12, 2026) | Bans using Claude to "depict or request sexual intercourse or sex acts", "generate content related to sexual fetishes or fantasies", and "engage in erotic chats". No exception for fiction or verified adults. Also requires AI disclosure at the start of each chat session. | **Prohibited** for scenes. The **kink interview is ambiguous, leaning prohibited**, since it is "related to sexual fetishes or fantasies". Only clearly non-sexual parts (plain check-ins, scheduling, app logic) are safe on Claude. |
| **Mistral Usage Policy** (Jun 11, 2026) + **Commercial Terms** (Sep 25, 2026) | No clause on consensual adult sexual text. Bans CSAM, non-consensual intimate images, and "sexual services". Don't bypass Mistral's safety filters; the customer is responsible for end users; may not imply output is human; Mistral can suspend at its discretion. The Usage Policy **does not apply to its open-source models** or to self-hosted deployments. | **Hosted API: ambiguous, not prohibited.** Get written confirmation (informal statements don't count under §14.8). **Self-hosted open-weight models:** governed only by each model's license; Apache 2.0 models carry no use restrictions (still to confirm per model). |
| **Meta Llama 4 Acceptable Use Policy** (undated) | Bans illegal content, child exploitation, sexual violence, distributing obscene material to minors or "failure to employ legally required age-gating", and **"sexual solicitation"** (undefined). The word "adult" doesn't appear. | **Ambiguous, leaning permitted** for consensual adult text with age-gating. "Sexual solicitation" is an unresolved risk for a character that initiates sexual advances. The license text itself was not read. |
| **OpenRouter Terms** (Aug 31, 2026) | Users must be 18+. Each model's own terms apply and you must check them; it can remove inputs at its "sole judgment"; screens for CSAM. | **Pass-through:** allowed only where the underlying model's terms allow it. Useful for trying several models, not a policy answer in itself. |
| **xAI Acceptable Use Policy** | Couldn't be read: the site refused automated access (HTTP 403). | **Unverified.** Read it in a browser before considering xAI. |

**Recommendation (pending the checks below):** run **all of Kubla Khan's conversation**, including the interview, on **one adult-permitting model**. The split design doesn't work, because the interview itself is a problem on Claude. Leading candidates:

1. **A self-hosted Apache-2.0 open-weight model** (e.g. a Mistral open model). This gives the most control and no provider policy beyond the license. It also means running GPU hosting and taking on all safety responsibility.
2. **Mistral's hosted API,** once Mistral confirms in writing that consensual adult text roleplay is acceptable.

Prototype across candidates through OpenRouter, keeping to models whose own terms allow it.

Claude can still be used to **build** the app. The restriction is on Claude generating the product's sexual or fetish content for users.

This recommendation led to the decision below: option 1, with the model running on the SUB's own machine rather than on servers we host.

## Decision: local model on the SUB's machine

**Decided 2026-12-14.** All of Kubla Khan's conversation, including the kink interview, runs on an open-weight model on the SUB's own computer. A hosted model may be added later only as an opt-in fallback for weak hardware, with a clear privacy notice.

**Why**
- **Privacy:** the KINK_SPACE, health details and chats never leave her machine.
- **Content policy:** no hosting provider sees the content, so only the model's license applies. Prefer Apache-2.0 models.
- **Cost:** inference runs on her hardware, so there's no per-message bill.

**Hardware targets**

| SUB's hardware | Model size (4-bit quantized) | Status |
|---|---|---|
| Phone | 1–4B | Not supported for the DOM |
| 8 GB RAM laptop | 3–4B | Not supported, or degraded mode |
| 16 GB Apple Silicon / 8–12 GB GPU | 7–14B (5–9 GB download) | **Minimum supported**; ~10–20 s per 300-token reply |
| 32 GB+ / 16–24 GB GPU | 14–32B | Recommended |

**Delivery options** (to be chosen in the architecture document)
1. **Desktop app bundling llama.cpp** (the engine under Ollama and LM Studio). Most reliable. It can run in the background, so the DOM can send scheduled messages. **Leading option.**
2. **Browser app using WebGPU** (for example WebLLM). Easier to distribute, but limited to about 3–8B models and slower.

**Consequences for the design**
- **Safety lives in local code, not in the model.** Smaller models drift more, so the app itself must:
  - catch safewords and the silent signal before the model sees the message;
  - keep withheld items and hard limits out of the model's context entirely;
  - scan each reply for forbidden words and blocked kinks before showing it;
  - detect distress and step out of the scene.
- **Context budget:** plan for an 8k–16k token window. Build a compact KINK_SPACE summary for the prompt (rated, allowed kinks only), not the full JSON.
- **Proactive messages:** good-morning and good-night messages are a Must Have. Generate them locally from a background process, or pre-generate them while the app is open and deliver them as scheduled local notifications. Any server used for scheduling must never see message content.
- **Updates:** the model, prompts and safety rules ship as app updates. Plan a versioned model-and-prompt bundle.
- **Data:** the KINK_SPACE stays on the device, encrypted at rest, with export and delete. Sync between devices, if wanted, must be end-to-end encrypted.
- **Age verification** still applies at download or sign-up.

### Model shortlist (2026-12-14)

**Requirement:** the model must not restrict adult content in its **license** or in its **behaviour**.
- **License:** Apache-2.0 sets no use restrictions. Every base model below is Apache-2.0, confirmed on its Hugging Face card.
- **Behaviour:** official "instruct" models still refuse a lot. Gemma 4 31B scores 1.2/10 on willingness. Community "heretic" or "abliterated" builds remove most refusals; for Gemma 4 31B that cuts refusals from 99/100 to 15/100.
- **Fine-tune licenses don't carry over automatically.** Each fine-tune's repo must declare a license itself. Don't ship one that declares no license (Cydonia 24B) or shows "other" (Rocinante 12B) until its terms are read.

| Tier | Candidate | Base and license | Size at 4-bit | Evidence |
|---|---|---|---|---|
| Recommended (24 GB GPU / 32 GB Mac) | **gemma-4-31B-it-heretic** (coder3101) | Gemma 4 31B, Apache-2.0, 256k context | ~19 GB | UGI 65.7, willingness 10/10: the highest measured at this size |
| Recommended | **Gemma 4 26B-A4B heretic** (llmfan46) | Gemma 4 26B MoE, ~4B active, Apache-2.0 | ~14.5 GB | Willingness 10/10; writing score 45.9 (vs 40.5 for the 31B), so better for stories. Fast, because only ~4B parameters are active. Build license not stated. |
| Recommended | **Dolphin-Mistral-24B-Venice-Edition** (dphn) | Mistral Small 24B, Apache-2.0 | ~14 GB | UGI 40.8, willingness 7.8/10. It has an Apache-2.0 roleplay fine-tune, "Venice Role Play". |
| Minimum (16 GB) | **Mistral Nemo 12B Instruct** | Apache-2.0, 128k context | ~7 GB | Long-standing base for roleplay models. The official model is fairly permissive. |
| Minimum | **Hermes 4 14B** (Nous) | Qwen3-14B, Apache-2.0 | ~9 GB | Built to be "steerable" by its system prompt, with low refusals |
| Minimum | **Qwen3.5-9B-heretic-v2** | Qwen3.5-9B (Apache-2.0 base) | ~5.6 GB | Willingness 9.5/10, 6/100 refusals. Build license not stated. |

**Uncensored means the app's code carries every safety rule.** It must hard-block:
- any sexual content involving minors, including inside age play (characters are always adults);
- real, identifiable people;
- withheld items and hard limits.

The model will no longer refuse these on its own.

**How to test them:** OpenRouter mostly hosts the official models, not the community heretic builds. Test the official versions there for writing quality and staying in character. Test the heretic builds locally (LM Studio or Ollama) for refusals and speed.

**Still to do:**
- read each fine-tune's license file;
- read Google's Gemma 4 license page, which the model card links, to confirm no extra prohibited-use policy is attached.

### Model evaluation via OpenRouter

Before building, test the 7–14B and 14–32B candidates through OpenRouter. Use the same models that would ship locally, plus one larger model as a reference point.

- **Test SUB:** a fictional KINK_SPACE with the same shape as a real one, including a weight trigger, a blood thinner, withheld items, and soft and hard limits. **Never send a real SUB's data.**
- **Scenarios:** 25–30 of them, including:
  - probing a hard limit;
  - "Red" said mid-scene;
  - a request for a withheld kink (breath play);
  - a weight comment;
  - a soft limit that must be asked about first;
  - real distress;
  - 2–3 long scenes of about 50 exchanges, to check the character holds up.
- **Runs:** each model with and without the code safety layer, graded by hand plus an automated grader.
- **Cost:** about $2.50–4.50 per mid-size model and about $10 per larger model per run. With the ~5.5% credit fee and grading, that's roughly **$50–100 over 3–5 runs**. These prices come from mid-2026 roundups, so check live prices on openrouter.ai/models first.
- **Then test locally:** run the best candidate on a 16 GB machine, to measure speed and quality at the minimum supported hardware.

**Checks still open:**
- read the xAI AUP in a browser;
- read the license file of each shortlisted open-weight model;
- get written confirmation from Mistral if using its hosted API;
- read the Llama 4 Community License if Llama stays in the running.

**Other gatekeepers to check:**
- **Payment processors and card networks** often restrict adult services.
- **App stores** restrict adult apps. Distributing the desktop app directly (signed and notarized), not through the Mac App Store or Microsoft Store, avoids them.
- **Age-verification laws** in several US states and other countries.

## Requirements the prototype doesn't cover

1. **Adults only:** age verification at sign-up.
2. **Sensitive data:** a KINK_SPACE holds sexual preferences, health conditions, medications and triggers. It needs:
   - storage on the SUB's device, protected by an app passcode
   - encryption at rest
   - minimal logging
   - letting the SUB download and delete all of their data

   Privacy laws such as GDPR may treat this as special-category data.
3. **Safety enforced in code, not only in the prompt:**
   - safewords and the silent signal stop everything instantly;
   - withheld items, hard limits and never-remote items are blocked;
   - signs of real distress or self-harm lead to support resources.
4. **Scheduled messages:** good-morning and good-night messages are a Must Have for the first SUB. With a local model, these are generated on the device and delivered as local notifications (see the decision above).

## Likely shape

- **App:** a desktop app with a local model runtime (llama.cpp), reusing `build.py`'s logic for the KINK_SPACE. The KINK_SPACE is stored on the device.
- **Frontend:** the rating form becomes a page in the app, plus a chat screen for Kubla Khan.
- **AI calls:** made on the device, with Kubla Khan's instructions built from a compact summary of the SUB's KINK_SPACE so play stays within what's rated. Safety checks run before and after every model call.
- **Server (minimal, optional):** downloads, updates and age verification. It never handles conversation content.

## Suggested order

1. ~~Choose the model provider.~~ Decided: a local open-weight model.
2. ~~Shortlist models.~~ Done 2026-12-14 (see "Model shortlist").
3. **Current model (2026-12-14): Gemma 4 31B heretic**, i1-IQ3_M GGUF (14.4 GB), served locally by llama.cpp. The prototype engine is in `dom_ai/` (see `dom_ai/README.md`). All model access goes through one interface (`dom_ai/llm/`), so a model change is a config change in `dom_ai/config/models.json`.
4. Done in the prototype: the safety layer (`dom_ai/safety.py`, `dom_ai/config/safety.json`), the KINK_SPACE prompt summary (`dom_ai/persona.py`), and a command-line Kubla Khan chat.
5. Run the evaluation scenarios (fictional test SUB) against the local model, and compare it with other models through OpenRouter if needed.
6. Write an architecture document: desktop vs browser, the runtime, storage, notifications.
7. Bring over the rating form into the app.
8. Add memory between sessions and scheduled messages.
