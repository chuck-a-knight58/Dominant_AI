// "About you and safety" and the health list on the Settings page. Each answer saves when you leave its box.
// Uses $, esc, call, say, WHOSE from settings.html, and ratings from ratings.js.
const you = (() => {
  const HINTS = {
    nonverbal_signal: "An emoji, or one unusual word. Sending it stops everything at once.",
    aftercare_preferences: "What helps you feel safe and cared for after a scene.",
    allergies: "One per line.", phobias: "One per line.", emotional_triggers: "Topics to stay away from. One per line.",
    forbidden_words: "One word per line. The app blocks them in every reply.",
    stop: "Stops everything at once.", slow_down: "Eases off.", all_good: "You're fine to go on.",
    timezone: "A city, or a US zone such as Eastern.", privacy_constraints: "Who might see your messages?",
  };
  const CHOICES = { experience_level: [["new", "New"], ["some", "Some"], ["experienced", "Experienced"]],
                    name_use: [["public", "Fine anywhere"], ["private", "Private only"]] };
  const WHERE = { remote: "at a distance", self: "by yourself", in_person: "in person" };
  const DECIDE = [["aside", "Set aside"], ["keep", "Keep"]];
  let D = null, queue = Promise.resolve(), failed = false, waiting = 0;

  const el = key => document.querySelector(`[data-you="${key}"]`);
  const text = f => f.kind === "list" ? D.values[f.key].join("\n") : D.values[f.key] || "";

  function pills(name, options, current) {
    return `<div class="pills" role="radiogroup">` + options.map(([v, t]) =>
      `<label><input type="radio" name="${esc(name)}" value="${v}" ${current === v ? "checked" : ""}><span>${t}</span></label>`).join("") + "</div>";
  }
  function build() {
    $("youform").innerHTML = D.fields.map(f => {
      const id = "you-" + f.key, label = f.key === "name_use" ? `The name "${esc(D.name)}"` : esc(f.label);
      const box = f.kind === "choice" ? pills("you:" + f.key, CHOICES[f.key], null)
        : f.kind === "long" || f.kind === "list" ? `<textarea id="${id}" maxlength="${f.kind === "list" ? 4000 : 600}"></textarea>`
        : `<input type="text" id="${id}" maxlength="60" autocomplete="off">`;
      return `<div class="you" data-you="${f.key}">` + (f.kind === "choice" ? `<span>${label}</span>` : `<label for="${id}">${label}</label>`) +
        `<div>${box}${HINTS[f.key] ? `<small>${HINTS[f.key]}</small>` : ""}</div>` +
        (f.can_be_none ? `<label class="none"><input type="checkbox" aria-label="${esc(f.label)}: none"> None</label>` : "<i></i>") + "</div>";
    }).join("");
  }
  function show() {
    for (const f of D.fields) {
      const row = el(f.key), input = row.querySelector("textarea, input[type=text]"), none = row.querySelector(".none input");
      row.classList.toggle("blank", D.blank.includes(f.key));
      if (input && document.activeElement !== input) input.value = text(f);
      if (none) none.checked = D.none.includes(f.key);
      row.querySelectorAll("[type=radio]").forEach(r => { r.checked = r.value === D.values[f.key]; });
    }
    const left = D.fields.filter(f => D.blank.includes(f.key)).map(f => f.label.toLowerCase());
    $("youstate").textContent = left.length ? "Not answered yet: " + left.join(", ") + "." : "Everything is answered.";
    const all = D.review.flatMap(g => g.items), open = all.filter(i => i.choice === "undecided").length;
    $("healthbox").hidden = !all.length;
    $("healthstate").textContent = `${all.length} kinks: ${all.filter(i => i.choice === "aside").length} set aside, ${all.filter(i => i.choice === "keep").length} kept, ${open} still to decide.`;
  }
  function drawHealth() {
    $("healthlist").innerHTML = D.review.map((g, n) => `<div class="risks"><h3>${esc(g.title)}</h3><p>${esc(g.reason)}</p>
      <button data-aside="${n}">Set aside all still undecided here</button>` + g.items.map(i =>
        `<div class="risk"><span>${esc(i.name)}<small>${WHERE[i.mode]}</small></span>${pills("risk:" + i.id, DECIDE, i.choice)}</div>`).join("") + "</div>").join("");
  }

  function save(change, after) {
    waiting++;
    queue = queue.then(async () => {
      say("Saving…");
      try {
        D = await (await call("/api/about", { ...change, ...WHOSE })).json();
        failed = false; say("Saved");
        show(); drawHealth();
        if (after) after();
        await ratings.refresh();
      } catch (e) { failed = true; say("Not saved: " + e.message, true); }   // her text stays in the box to correct
      waiting--;
    });
  }

  $("youform").addEventListener("change", e => {
    const t = e.target, key = t.closest(".you").dataset.you, f = D.fields.find(x => x.key === key);
    if (t.type === "checkbox") {
      if (t.checked && text(f) && !window.confirm(`Replace what's saved under ${f.label} with "none"?`)) { t.checked = false; return; }
      return save({ key, value: t.checked ? null : f.kind === "list" ? [] : "" });
    }
    save({ key, value: f.kind === "list" ? t.value.split("\n") : t.value });
  });
  $("healthlist").addEventListener("change", e => {
    const name = e.target.name, v = e.target.value;
    save({ review: { [name.slice(5)]: v } }, () => document.querySelector(`input[name="${name}"][value="${v}"]`).focus({ preventScroll: true }));
  });
  $("healthlist").addEventListener("click", e => {
    const n = e.target.dataset.aside; if (n === undefined) return;
    const open = D.review[n].items.filter(i => i.choice === "undecided");
    if (!open.length) return say("Nothing left to decide in this group.");
    save({ review: Object.fromEntries(open.map(i => [i.id, "aside"])) });
  });
  for (const [button, box, name] of [["youopen", "youform", ""], ["healthopen", "healthlist", " the list"]]) $(button).onclick = () => {
    const open = $(box).hidden;
    $(box).hidden = !open; $(button).setAttribute("aria-expanded", open); $(button).textContent = (open ? "Close" : "Open") + name;
  };
  window.addEventListener("beforeunload", e => { if (waiting) e.preventDefault(); });

  call("/api/about?" + new URLSearchParams(WHOSE)).then(r => r.json()).then(d => {
    $("younone").hidden = !!d.fields; $("youbox").hidden = !d.fields;
    if (!d.fields) return;
    D = d; build(); show(); drawHealth();
  }).catch(e => say("Couldn't load your answers: " + e.message, true));

  return { saved: async () => { failed = false; while (waiting) await queue; }, unsaved: () => failed };
})();
