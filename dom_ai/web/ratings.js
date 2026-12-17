// The rating form on the Settings page. Each topic opens with one question; answering Yes shows its
// kinks. Every answer is saved as it's made, through the same merge as the standalone form.
// Uses $, esc, call, say, WHOSE, about and drawAbout from settings.html.
const ratings = (() => {
  let D = null, S = null, ready = null, query = "";
  let pending = null, saving = null;      // answers not sent yet; the save under way
  const searchOpened = new Set();         // topics the search opened, to close again afterwards
  const WHERE = { remote: "works at a distance", self: "done by yourself", in_person: "in person only" };
  const topicEl = cid => document.querySelector(`.topic[data-topic="${cid}"]`);
  const kink = iid => D.categories[iid.split(".")[0]].items.find(i => i.id === iid);
  const answer = iid => (S.items[iid] ??= {});

  function readState(state) {
    const gate = { complete: "yes", in_progress: "yes", declined: "no", deferred: "later" };
    S = { gates: {}, items: {} };
    for (const [cid, status] of Object.entries(state.cats)) if (gate[status]) S.gates[cid] = gate[status];
    for (const [iid, r] of Object.entries(state.ratings)) S.items[iid] = { ...r };
    for (const iid of state.deferred_items) if (iid.split(".")[0] in D.categories) answer(iid).later = true;
  }

  // --- saving: one request at a time; answers given meanwhile go together in the next one ---
  function change(gates, items) {
    pending ??= { gates: {}, items: {} };
    Object.assign(pending.gates, gates);
    for (const [iid, a] of Object.entries(items)) pending.items[iid] = { ...pending.items[iid], ...a };
    progress();
    saving ??= send().finally(() => { saving = null; });
  }
  async function send() {
    while (pending) {
      const batch = pending; pending = null;
      say("Saving…");
      try {
        const d = await (await call("/api/ratings", { ...batch, ...WHOSE })).json();
        ready = d; about = d.about; drawAbout(); progress();
        if (!pending) say("Saved");
      } catch (e) {
        // Show what is really stored, not answers that were lost.
        pending = null;
        say("Not saved: " + e.message, true);
        try { take(await fetchForm()); draw(); } catch (e2) { /* the message above says enough */ }
        return;
      }
    }
  }

  // --- progress ---
  const askable = i => !D.withheld[i.id];
  const answered = i => { const a = S.items[i.id]; return !!a && !!(a.later || a.receiving); };
  function count(cid) {
    const items = D.categories[cid].items.filter(askable);
    return { done: items.filter(answered).length, total: items.length };
  }
  function progress() {
    let topics = 0, done = 0, total = 0;
    for (const cid of Object.keys(D.categories)) {
      const g = S.gates[cid], c = count(cid), el = topicEl(cid);
      if (g) topics++;
      if (g === "yes") { done += c.done; total += c.total; }
      if (!el) continue;
      el.querySelector("summary span").textContent = { yes: `${c.done} of ${c.total} answered`, no: "not for me", later: "later" }[g] || "not answered";
      el.classList.toggle("done", g === "no" || (g === "yes" && c.done === c.total));
    }
    $("rateprogress").textContent = `${topics} of ${Object.keys(D.categories).length} topics answered` + (total ? `, and ${done} of ${total} kinks in the open ones.` : ".");
    $("rateready").textContent = ready.ready ? "Ready for a first scene." : "Before a first scene, still needed: " + ready.missing.map(m => m.replace(/ \((\w+)\)$/, "")).join(", ") + "." +
      (ready.missing.some(m => /signal|aftercare|safeword/.test(m)) ? " Those that aren't topics are under About you and safety, above." : "");
  }

  // --- drawing ---
  const pills = (name, current, label, options) => `<div class="pills" role="radiogroup" aria-label="${esc(label)}">` + options.map(([v, text]) =>
    `<label><input type="radio" name="${esc(name)}" value="${v}" ${current === v ? "checked" : ""}><span>${esc(text)}</span></label>`).join("") + "</div>";
  const SCALE = () => D.scale.map(s => [s.key, s.label]);

  function kinkHTML(i) {
    const a = S.items[i.id] || {}, why = D.withheld[i.id], id = esc(i.id);
    const row = (kind, label, value) => `<div class="rate"><span>${label}</span>${pills(kind + ":" + i.id, a.later ? null : value, label + ": " + i.name, SCALE())}</div>`;
    return `<div class="kink ${why ? "withheld" : ""}" data-kink="${id}"><span class="where">${WHERE[i.mode] || ""}</span><b>${esc(i.name)}</b>` +
      (i.desc ? `<p>${esc(i.desc)}</p>` : "") +
      (why ? `<p>Set aside for your safety: ${esc(why)}</p></div>` :
        (i.caution ? `<p class="caution">⚠ ${esc(i.caution)}</p>` : "") +
        row("r", i.ask === "once" ? "Your rating" : "Done to you", a.receiving) +
        (i.ask === "both" ? row("g", "You doing it", a.giving) : "") +
        `<button data-later="${id}" aria-pressed="${!!a.later}">Later</button> <button data-note="${id}">${a.note ? "Edit note" : "Add a note"}</button>` +
        `<textarea data-notefor="${id}" maxlength="1000" aria-label="Note for ${esc(i.name)}" placeholder="Limits, body areas, how hard, only when…" ${a.note ? "" : "hidden"}>${esc(a.note || "")}</textarea></div>`);
  }
  const hit = text => text.toLowerCase().includes(query);
  function shown(cid) {       // the kinks to list: all, or those that match the search
    const c = D.categories[cid];
    return !query || hit(c.name) ? c.items : c.items.filter(i => hit(i.name) || hit(i.desc));
  }
  function drawTopic(cid) {
    const el = topicEl(cid), c = D.categories[cid], g = S.gates[cid];
    if (!el.open) return;     // drawn when opened: there are hundreds of kinks
    const items = shown(cid);
    el.querySelector(".inside").innerHTML = `<p class="gate">${esc(c.gate)}</p>` +
      pills("gate:" + cid, g, c.name + ": explore this topic?", [["yes", "Yes"], ["no", "Not for me"], ["later", "Later"]]) +
      `<div class="kinks">${g !== "yes" ? "" :
        (!query && items.some(i => i.ask === "both" && askable(i)) ? `<div class="fill"><b>You doing these</b>: one answer for every "You doing it" row still blank in this topic.<div class="pills">` +
          SCALE().map(([v, t]) => `<button data-fill="${cid}" data-value="${v}">${esc(t)}</button>`).join("") + "</div></div>" : "") + items.map(kinkHTML).join("")}</div>`;
  }
  function draw() {
    const open = new Set([...document.querySelectorAll(".topic[open]")].map(e => e.dataset.topic));
    $("ratetopics").innerHTML = D.plan.map(p => `<div class="phase"><h3>${esc(p.name)}</h3><p>${esc(p.goal)}</p>` + p.categories.map(cid =>
      `<details class="topic" data-topic="${cid}" ${open.has(cid) ? "open" : ""}><summary>${esc(D.categories[cid].name)}<span></span></summary><div class="inside"></div></details>`).join("") + "</div>").join("");
    for (const cid of Object.keys(D.categories)) { topicEl(cid).ontoggle = () => drawTopic(cid); drawTopic(cid); }
    search(); progress();
  }
  function redrawKink(iid, focus) {
    document.querySelector(`[data-kink="${iid}"]`).outerHTML = kinkHTML(kink(iid));
    if (focus) document.querySelector(`[data-kink="${iid}"] ${focus}`).focus();
  }

  function search() {
    const text = $("ratefind").value.trim().toLowerCase();
    query = text.length > 1 ? text : "";
    let found = 0;
    for (const cid of Object.keys(D.categories)) {
      const el = topicEl(cid), n = query ? shown(cid).length : 0;
      found += n; el.hidden = !!query && !n;
      if (n && !el.open) { el.open = true; searchOpened.add(cid); }
      if (!query && searchOpened.has(cid)) el.open = false;
      drawTopic(cid);
    }
    if (!query) searchOpened.clear();
    document.querySelectorAll(".phase").forEach(p => { p.hidden = !p.querySelector(".topic:not([hidden])"); });
    $("ratefound").textContent = query ? `${found} found. Kinks show once their topic is answered Yes.` : "";
  }

  // --- answers ---
  $("ratetopics").addEventListener("change", e => {
    const t = e.target;
    if (t.dataset.notefor) {
      const iid = t.dataset.notefor; answer(iid).note = t.value.trim();
      return change({}, { [iid]: { note: answer(iid).note } });
    }
    const at = t.name.indexOf(":"), kind = t.name.slice(0, at), id = t.name.slice(at + 1);
    if (kind === "gate") {
      S.gates[id] = t.value; drawTopic(id);
      topicEl(id).querySelector(".gate + .pills input:checked").focus();
      return change({ [id]: t.value }, {});
    }
    const a = answer(id), field = kind === "r" ? "receiving" : "giving", wasLater = a.later;
    a[field] = t.value; a.later = false;
    if (wasLater) redrawKink(id, `input[name="${kind}:${id}"]:checked`);
    change({}, { [id]: { [field]: t.value, later: false } });
  });
  $("ratetopics").addEventListener("click", e => {
    const b = e.target.closest("button"); if (!b) return;
    const { later, note, fill, value } = b.dataset;
    if (later) {
      const a = answer(later); a.later = !a.later;
      redrawKink(later, "[data-later]");
      change({}, { [later]: { later: a.later } });
    } else if (note) {
      const box = b.parentElement.querySelector("textarea"); box.hidden = false; box.focus();
    } else if (fill) {
      const items = {};
      for (const i of D.categories[fill].items) {
        const a = answer(i.id);
        if (i.ask === "both" && askable(i) && !a.giving && !a.later) { a.giving = value; items[i.id] = { giving: value }; }
      }
      if (!Object.keys(items).length) return say("Nothing left blank in this topic.");
      drawTopic(fill); topicEl(fill).querySelector(`[data-fill][data-value="${value}"]`).focus();
      change({}, items);
    }
  });
  $("ratefind").oninput = search;
  $("rateopen").onclick = () => {
    const show = $("rateform").hidden;
    $("rateform").hidden = !show; $("rateopen").setAttribute("aria-expanded", show);
    $("rateopen").textContent = show ? "Close the rating form" : "Open the rating form";
  };
  // A note is saved when you leave its box; closing the tab mid-note or mid-save asks first.
  const typing = () => { const t = document.activeElement; return !!(t && t.dataset.notefor && t.value.trim() !== (answer(t.dataset.notefor).note || "")); };
  window.addEventListener("beforeunload", e => { if (saving || typing()) e.preventDefault(); });

  // --- loading ---
  const fetchForm = async () => (await call("/api/ratings?" + new URLSearchParams(WHOSE))).json();
  function take(d) { D = d.form; ready = d; if (D) readState(D.state); }
  fetchForm().then(d => {
    take(d);
    $("ratenone").hidden = !!D; $("ratebox").hidden = !D;
    if (!D) return;
    $("rateintro").textContent = "Each topic starts with one question: is it something you want to explore at all? Anything left blank or marked Later stays off-limits. Answers save as you make them and count from the Dom's next reply.";
    $("ratescale").innerHTML = D.scale.map(s => `<dt>${esc(s.label)}</dt><dd>${esc(s.meaning)}</dd>`).join("");
    draw();
  }).catch(e => say("Couldn't load the rating form: " + e.message, true));

  let failed = false;
  // After a kink is set aside, or an answer above changes what a first scene still needs.
  async function refresh() {
    if (!D || saving) return;
    try { take(await fetchForm()); draw(); } catch (e) { /* shown next time the page opens */ }
  }
  return { refresh, saved: async () => { failed = false; while (saving) { await saving; failed = $("saved").className === "bad"; } }, unsaved: () => failed };
})();
