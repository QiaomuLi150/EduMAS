/* EduMAS tutor console. Plain JavaScript, no build step and no third-party code.
   Talks to demo/tutor/server.py. Identity is the server-issued token, kept in this tab's sessionStorage; no learner id is ever sent.
   Every string from the server is inserted as text (never as HTML), except the JSON trace, which is escaped before it is coloured. */
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);

  // ---------- small DOM helper: h("div", {class: "x"}, "text", child) ----------
  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === undefined || v === null || v === false) continue;
      if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else if (k === "class") el.className = v;
      else el.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat()) if (kid !== null && kid !== undefined && kid !== false) el.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
    return el;
  }
  const tag = (text, kind, title) => h("span", { class: "tag" + (kind ? " " + kind : ""), title }, text);
  const show = (v) => (v && typeof v === "object" ? (v.value ?? JSON.stringify(v)) : String(v ?? ""));
  const human = (code) => (code ? String(code).replace(/[._]/g, " ").replace(/^\w/, (c) => c.toUpperCase()) : "");

  // ---------- vocabulary shown to people (codes stay visible as tooltips) ----------
  const ACTIONS = {
    independent_assessment: "Independent assessment", socratic_question: "Socratic question", progressive_hint: "Progressive hint",
    direct_explanation: "Direct explanation", worked_example: "Worked example", prerequisite_review: "Prerequisite review",
    confirm_and_extend: "Confirm and extend", misconception_correction: "Misconception correction", full_solution: "Full solution",
    needs_clarification: "Clarifying question",
  };
  const STATES = {
    mastered: ["Mastered", "ok"], developing: ["Developing", "info"], struggling: ["Struggling", "bad"], needs_review: ["Needs review", "warn"],
    insufficient_evidence: ["Not enough evidence", ""], unassessed: ["Not assessed", ""],
  };
  const MISC = { hypothesis: "warn", supported: "bad", contradicted: "ok", resolved: "ok" };
  const CHECK = { passed: ["Checked", "ok"], unresolved: ["Not confirmed", "warn"], failed: ["Failed", "bad"] };
  const NOTICE = {
    repaired: "An automatic check found a problem in the first draft, so the reply was rewritten.",
    fallback: "This reply could not be fully verified, so a safer author-written reply was shown instead.",
  };
  const SEED_HINTS = {
    fresh: "No history: every course starts empty.",
    struggling_fbd: "A physics history with wrong free-body-diagram answers, so the tutor may review a prerequisite first.",
    misconception: "A physics history that supports the misconception that motion needs a force.",
  };
  const PREFS = { "pref.style": ["mathematical", "analogy", "example", "visual", "conceptual"], "pref.depth": ["brief", "detailed"], "pref.answer_policy": ["hint_only", "reveal"] };

  // ---------- state ----------
  const S = {
    token: sessionStorage.getItem("edumas.token"), meta: {}, courses: [], course: null, topics: {}, rooms: {},
    profile: null, tab: "record", busy: false, explained: {}, names: {},
  };
  const room = (c = S.course) => (S.rooms[c] ||= { turns: [], pending: null, selected: null });
  const course = () => S.courses.find((c) => c.id === S.course);
  const selectedTurn = () => { const r = room(); return r.turns.find((t) => t.run_id === r.selected) || null; };

  // ---------- server calls ----------
  async function api(method, path, body) {
    const headers = { "Content-Type": "application/json" };
    if (S.token) headers["X-Demo-Token"] = S.token;
    let r;
    try { r = await fetch(path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) }); }
    catch { throw new Error("Cannot reach the tutor server."); }
    let data = null;
    try { data = await r.json(); } catch { /* not JSON */ }
    if (r.status === 401) throw new Error("This session is no longer known to the server. Start a new session.");
    if (!r.ok) throw new Error((data && data.detail ? String(data.detail) : "The server returned " + r.status) + ".");
    return data;
  }
  function toast(text, bad) {
    const t = $("toast"); t.textContent = text; t.className = "toast" + (bad ? " bad" : ""); t.hidden = false;
    clearTimeout(toast.timer); toast.timer = setTimeout(() => (t.hidden = true), bad ? 6000 : 2500);
  }
  async function attempt(fn) { try { return await fn(); } catch (e) { toast(e.message, true); return undefined; } }

  // ---------- header ----------
  async function loadEnv() {
    S.meta = (await attempt(() => api("GET", "/api/meta"))) || {};
    let ready = {};
    try { ready = await (await fetch("/readyz")).json(); } catch { /* unknown */ }
    const set = (id, ok) => { $(id).classList.toggle("ok", ok === true); $(id).classList.toggle("bad", ok === false); };
    set("env-db", ready.database); set("env-model-server", ready.model_server);
    const m = $("env-model");
    if (S.meta.stand_in) { m.textContent = "Scripted stand-in model"; m.className = "pill warn"; $("standin-banner").hidden = false; }
    else { m.textContent = S.meta.model ? "Model: " + S.meta.model : "Model not configured"; m.className = "pill accent"; }
    if (S.meta.backend) { $("env-backend").hidden = false; $("env-backend").textContent = S.meta.backend === "postgres" ? "PostgreSQL" : S.meta.backend === "sqlite" ? "SQLite" : S.meta.backend; }
    if (S.meta.revision) { $("env-rev").hidden = false; $("env-rev").textContent = S.meta.revision; }
  }

  // ---------- courses and topics ----------
  function renderCourses() {
    $("courses").replaceChildren(...S.courses.map((c) => h("button", {
      type: "button", role: "tab", class: c.id === S.course ? "active" : "", "aria-selected": String(c.id === S.course), onclick: () => switchCourse(c.id),
    }, c.name)));
    const c = course(); if (!c) return;
    const current = S.topics[c.id] || c.topics[0].id;
    $("topics").replaceChildren(...c.topics.map((t) => h("button", {
      type: "button", role: "option", class: t.id === current ? "active" : "", "aria-selected": String(t.id === current),
      onclick: () => { S.topics[c.id] = t.id; renderCourses(); renderSuggestions(); },
    }, t.name)));
    const a = c.content;
    $("course-about").textContent = a ? `${a.concepts} topics and ${a.exercises} exercises, written by the ${a.authored_by}; ${a.educator_reviewed ? "reviewed" : "not yet reviewed"} by an educator.` : "";
  }
  async function switchCourse(id) {
    S.course = id; renderCourses(); renderAll(); await refreshProfile();
  }

  // ---------- conversation ----------
  function renderExercise() {
    const p = room().pending; $("exercise").hidden = !p; if (!p) return;
    $("ex-id").textContent = p.item_id; $("ex-prompt").textContent = p.prompt;
    const assisted = p.assistance && p.assistance !== "independent";
    const a = $("ex-assist"); a.textContent = assisted ? "Will be recorded as helped" : "Will be recorded as independent"; a.className = "tag " + (assisted ? "warn" : "ok");
    $("ex-hints").textContent = `${p.hints_used} hint${p.hints_used === 1 ? "" : "s"} shown`;
  }
  function turnMeta(t) {
    const i = t.inspect || {}, plan = i.plan || {}, tok = i.tokens || {};
    const parts = [];
    if (plan.action) parts.push(tag(ACTIONS[plan.action] || human(plan.action), "accent", plan.action));
    if (t.verification) {
      const failed = (t.verification.checks || []).some((c) => c.status === "failed");
      if (NOTICE[t.verification.action]) parts.push(tag(t.verification.action === "repaired" ? "Rewritten after a check" : "Safe fallback", "warn"));
      else parts.push(tag(failed ? "A check failed" : "Checked", failed ? "bad" : "ok"));
    }
    if (t.sources && t.sources.length) parts.push(tag(`${t.sources.length} source${t.sources.length === 1 ? "" : "s"}`, "info"));
    const total = (tok.prompt || 0) + (tok.completion || 0);
    const bits = [];
    if (i.model_calls != null) bits.push(`${i.model_calls} model call${i.model_calls === 1 ? "" : "s"}`);
    if (total) bits.push(`${total.toLocaleString()} tokens`);
    if (i.latency_s != null) bits.push(`${i.latency_s} s`);
    if (bits.length) parts.push(h("span", {}, bits.join(" · ")));
    return h("div", { class: "meta" }, parts);
  }
  function tutorAvatar() {
    const a = h("div", { class: "avatar tutor-mark", "aria-hidden": "true", title: "Tutor" });
    const ns = "http://www.w3.org/2000/svg", svg = document.createElementNS(ns, "svg"), path = document.createElementNS(ns, "path");
    svg.setAttribute("viewBox", "0 0 32 32"); path.setAttribute("d", "M9 10h14M9 16h10M9 22h14"); svg.append(path); a.append(svg);
    return a;
  }
  function renderMessages() {
    const r = room(), box = $("messages");
    if (!r.turns.length && !S.busy) {
      box.replaceChildren(h("div", { class: "empty" },
        h("h2", {}, S.token ? "Ask the tutor anything about " + (course() ? course().name : "this course") : "Talk to the tutor in plain words"),
        h("p", {}, "Each reply is planned by a deterministic policy before the model is called, written by the model, and checked before you see it. Select any reply to see why it was chosen and what the tutor now remembers about you."),
        h("ol", { class: "steps" },
          h("li", {}, h("span", {}, h("b", {}, "Pick a synthetic learner"), " and start a session, or just send a message.")),
          h("li", {}, h("span", {}, h("b", {}, "Ask for a question"), ", answer it (right or wrong), or ask for a hint.")),
          h("li", {}, h("span", {}, h("b", {}, "Open the learner record"), ": fix or remove an answer and watch the next decision change.")))));
      return;
    }
    const nodes = r.turns.map((t) => t.role === "user"
      ? h("div", { class: "msg user" }, h("div", { class: "avatar", "aria-hidden": "true" }, "You"), h("div", { class: "msg-body" }, h("div", { class: "bubble" }, t.text)))
      : h("div", { class: "msg tutor" + (t.run_id === r.selected ? " selected" : "") },
          tutorAvatar(),
          h("div", { class: "msg-body" },
            h("div", { class: "bubble", role: "button", tabindex: "0", title: "Show why this reply was chosen", onclick: () => select(t.run_id), onkeydown: (e) => { if (e.key === "Enter") select(t.run_id); } }, t.text),
            turnMeta(t))));
    if (S.busy) nodes.push(h("div", { class: "msg tutor typing" }, tutorAvatar(),
      h("div", { class: "msg-body" }, h("div", { class: "bubble" }, "Planning, writing and checking ", h("span", { class: "dots" }, h("span", {}, "."), h("span", {}, "."), h("span", {}, "."))))));
    box.replaceChildren(...nodes); box.scrollTop = box.scrollHeight;
  }
  function renderSuggestions() {
    const c = course(); if (!c) return;
    const topicName = (c.topics.find((t) => t.id === (S.topics[c.id] || c.topics[0].id)) || {}).name || "this topic";
    const list = room().pending
      ? ["I'm lost, where do I even start on this one?", "Please give me a hint, not the answer", "Give me another question"]
      : ["Give me a question", `Can you explain ${topicName.toLowerCase()}?`, "From now on please keep your answers short"];
    $("suggestions").replaceChildren(...list.map((s) => h("button", { type: "button", class: "chip", onclick: () => send(s) }, s)));
  }
  function select(runId) { room().selected = runId; renderMessages(); renderInspector(); if (S.tab === "record") showTab("decision"); }

  async function startSession() {
    const r = await attempt(() => api("POST", "/api/session/new", { seed: $("seed").value }));
    if (!r) return false;
    S.token = r.token; sessionStorage.setItem("edumas.token", r.token); S.rooms = {}; S.explained = {};
    renderAll(); await refreshProfile(); toast("New session started with a synthetic learner."); return true;
  }
  async function send(text) {
    text = (text || "").trim(); if (!text || S.busy) return;
    if (!S.token && !(await startSession())) return;
    const c = S.course, r = room(c), body = { message: text, arm: $("arm").value, course: c, topic: S.topics[c] || course().topics[0].id };
    if (r.pending) { body.exercise = r.pending.item_id; body.exposure = { hints_used: r.pending.hints_used, solution_shown: r.pending.solution_shown }; }
    r.turns.push({ role: "user", text }); $("msg").value = ""; autosize();
    S.busy = true; $("send").disabled = true; renderMessages();
    try {
      const j = await api("POST", "/api/turn", body);
      r.turns.push({ role: "tutor", text: j.reply, run_id: j.run_id, status: j.status, inspect: j.inspect, verification: j.verification, sources: j.sources || [] });
      r.pending = j.pending_exercise; r.selected = j.run_id;
    } catch (e) { toast(e.message, true); }
    finally { S.busy = false; $("send").disabled = false; }
    renderAll(); await refreshProfile();
  }

  // ---------- inspector ----------
  function showTab(name) {
    S.tab = name;
    document.querySelectorAll(".tab").forEach((b) => { b.classList.toggle("active", b.dataset.tab === name); b.setAttribute("aria-selected", String(b.dataset.tab === name)); });
    for (const p of ["record", "decision", "checks", "trace"]) $("panel-" + p).hidden = p !== name;
    renderInspector();
  }
  async function refreshProfile() {
    if (!S.token) { S.profile = null; renderInspector(); return; }
    S.profile = await attempt(() => api("GET", "/api/profile?course=" + encodeURIComponent(S.course))) || null;
    for (const m of (S.profile || {}).misconceptions || []) S.names[m.id] = m.name;      // remembered, so a decision can still name one that was later removed
    const t = selectedTurn(); if (t) await loadExplain(t.run_id, true);
    renderInspector();
  }
  async function loadExplain(runId, force) {
    if (!force && S.explained[runId]) return;
    try { S.explained[runId] = await api("GET", "/api/explain/" + encodeURIComponent(runId)); } catch { S.explained[runId] = null; }
  }
  function renderInspector() {
    if (S.tab === "record") renderRecord();
    else if (S.tab === "decision") renderDecision();
    else if (S.tab === "checks") renderChecks();
    else renderTrace();
  }
  const emptyPanel = (title, text) => [h("div", { class: "section-head" }, h("h3", {}, title)), h("p", { class: "muted-text" }, text)];

  function confidence(level) {
    const n = { low: 1, medium: 2, high: 3 }[level] || 0;
    return h("span", { class: "conf", title: "Confidence: " + level }, h("i", { class: n >= 1 ? "on" : "" }), h("i", { class: n >= 2 ? "on" : "" }), h("i", { class: n >= 3 ? "on" : "" }), " " + (level || "n/a"));
  }
  function evidenceRow(e) {
    const row = h("div", { class: "ev" });
    const outcome = e.outcome === "correct" ? tag("correct", "ok") : e.outcome === "incorrect" ? tag("incorrect", "bad") : tag(human(e.outcome));
    const assist = tag(e.assistance === "independent" ? "independent" : e.assistance, e.assistance === "independent" ? "info" : "warn", "How much help was shown before this answer");
    const edit = h("div", { class: "ev-edit", hidden: true });
    const actions = h("div", { class: "ev-actions" });
    if (e.answer !== null && e.answer !== undefined) {
      const input = h("input", { type: "number", step: "any", value: String(e.answer), "aria-label": "What you actually answered" });
      edit.append(h("span", { class: "muted-text" }, "I actually answered"), input,
        h("button", { class: "btn sm primary", type: "button", onclick: () => correct(e.obs_id, input.value) }, "Save"),
        h("button", { class: "btn sm ghost", type: "button", onclick: () => (edit.hidden = true) }, "Cancel"));
      actions.append(h("button", { class: "btn xs ghost", type: "button", title: "Correct the recorded answer", onclick: () => { edit.hidden = !edit.hidden; } }, "Fix"));
    }
    actions.append(h("button", { class: "btn xs ghost danger", type: "button", title: "Remove this observation; every conclusion is recomputed", onclick: () => remove(e.obs_id) }, "Remove"));
    row.append(h("span", { class: "tag code" }, e.item || e.kind),
      h("span", { class: "ev-tags" }, assist, outcome, e.answer !== null && e.answer !== undefined ? h("span", {}, "answered " + e.answer) : null), actions, edit);
    return row;
  }
  function renderRecord() {
    const el = $("panel-record"), p = S.profile;
    if (!S.token || !p) { el.replaceChildren(...emptyPanel("What the tutor remembers", "Start a session to see the learner record. It is built only from your own answers and statements, and you can correct or remove any of it.")); return; }
    const nodes = [h("div", { class: "section-head" }, h("h3", {}, "What the tutor remembers"), h("span", { class: "tag code", title: "Content-free version of the record; every decision stores the version it read" }, "state " + String(p.state_digest || "").slice(0, 8))),
      h("p", { class: "muted-text" }, `${course() ? course().name : ""}: built from your own answers. Correcting or removing an item recomputes every conclusion.`)];
    if (!p.concepts.length) nodes.push(h("p", { class: "muted-text" }, "Nothing recorded for this course yet."));
    for (const c of p.concepts) {
      const [label, kind] = STATES[c.state] || [human(c.state), ""];
      nodes.push(h("div", { class: "concept" },
        h("div", { class: "concept-head" }, h("span", { class: "concept-name" }, c.name), tag(label, kind, c.state)),
        h("div", { class: "concept-stats" },
          h("span", {}, "Confidence ", confidence(c.confidence)),
          h("span", {}, h("b", {}, String(c.n_independent_correct ?? 0)), "/", String(c.n_independent ?? 0), " unaided correct"),
          h("span", {}, h("b", {}, String(c.n_assisted_correct ?? 0)), " helped correct")),
        c.rule ? h("div", { class: "rule" }, "Rule: " + c.rule) : null,
        h("div", { class: "evidence" }, (c.evidence || []).map(evidenceRow)),
        (c.prerequisite_gaps || []).length ? h("div", { class: "gaps" }, "Prerequisites: " + c.prerequisite_gaps.map((g) => `${human(g.concept.split(".").pop())} (${human(g.gap)})`).join(", ")) : null));
    }
    nodes.push(h("h4", {}, "Misconceptions"));
    nodes.push(p.misconceptions.length ? h("ul", { class: "list" }, p.misconceptions.map((m) => h("li", {}, h("span", {}, m.name, h("span", { class: "muted-text" }, `  ·  ${m.distinct_supporting_items} item${m.distinct_supporting_items === 1 ? "" : "s"}`)), tag(m.status, MISC[m.status] || "")))) : h("p", { class: "muted-text" }, "None recorded."));
    nodes.push(h("h4", {}, "Preferences"));
    const prefs = Object.entries((p.preferences || {}).effective || {});
    nodes.push(prefs.length ? h("ul", { class: "list" }, prefs.map(([k, v]) => h("li", {}, h("span", {}, h("b", {}, human(k.split(".")[1])), ": ", v.value || "-", (v.avoid || []).length ? `, avoid ${v.avoid.join(", ")}` : ""), tag(v.course ? "only " + ((S.courses.find((c) => c.id === v.course) || {}).name || v.course) : v.scope === "turn" ? "this turn" : "all courses", v.course ? "accent" : "info", "scope: " + v.scope)))) : h("p", { class: "muted-text" }, "None. Say one in your own words (\"keep it short from now on\") or set one here."));
    const key = h("select", { "aria-label": "Preference" }, Object.keys(PREFS).map((k) => h("option", { value: k }, human(k.split(".")[1]))));
    const val = h("select", { "aria-label": "Value" });
    const fill = () => val.replaceChildren(...PREFS[key.value].map((v) => h("option", { value: v }, human(v))));
    key.addEventListener("change", fill); fill();
    const only = h("input", { type: "checkbox" });
    nodes.push(h("details", {}, h("summary", { class: "muted-text", style: "cursor:pointer" }, "Set a preference"),
      h("div", { class: "pref-form", style: "margin-top:8px" }, key, val, h("label", { class: "check" }, only, `Only for ${course() ? course().name : "this course"}`),
        h("button", { class: "btn sm", type: "button", onclick: () => savePref(key.value, val.value, only.checked) }, "Save preference"))));
    if ((p.goals || []).length) { nodes.push(h("h4", {}, "Goals")); nodes.push(h("ul", { class: "list" }, p.goals.map((g) => h("li", {}, human(g.key.replace(/^goal\./, "")), tag(show(g.value).slice(0, 40)))))); }
    if ((p.related_in_other_courses || []).length) {
      nodes.push(h("h4", {}, "Related in other courses"));
      nodes.push(h("ul", { class: "list" }, p.related_in_other_courses.map((l) => h("li", { title: l.why }, h("span", {}, l.concept, " → ", l.related), tag("tracked separately")))));
    }
    el.replaceChildren(...nodes);
  }
  function renderDecision() {
    const el = $("panel-decision"), t = selectedTurn();
    if (!t) { el.replaceChildren(...emptyPanel("Why this reply", "Send a message, then select a tutor reply to see the decision behind it.")); return; }
    const plan = (t.inspect || {}).plan || {}, ex = (t.inspect || {}).extraction || {}, why = S.explained[t.run_id];
    const nodes = [h("div", { class: "section-head" }, h("h3", {}, "Why this reply"), h("span", { class: "tag code" }, t.run_id)),
      h("div", {}, h("div", { class: "muted-text" }, "Teaching move chosen before the model was called"), h("div", { class: "action-title", title: plan.action }, ACTIONS[plan.action] || human(plan.action) || "No plan recorded"))];
    if (why && S.profile) {
      const stale = (why.stale_evidence || []).length, newer = why.state_digest_at_decision && S.profile.state_digest && why.state_digest_at_decision !== S.profile.state_digest;
      nodes.push(stale
        ? h("div", { class: "callout warn" }, h("div", {}, h("b", {}, "Your record has changed since this decision"),
            h("p", {}, `${stale} piece${stale === 1 ? "" : "s"} of evidence it read ${stale === 1 ? "was" : "were"} corrected or removed. The next turn plans from the current record, and a durable turn re-checks the record in the same transaction that publishes its reply.`)))
        : h("div", { class: "callout ok" }, h("div", {}, h("b", {}, "Consistent with your current record"),
            h("p", {}, newer ? "Newer answers have been recorded since, but every piece of evidence this decision read is unchanged." : "The record version this decision read is still the latest."))));
    }
    const reasons = (why && why.reasons) || plan.reasons || [];
    if (reasons.length) nodes.push(h("h4", {}, "Reason codes"), h("ul", { class: "reasons" }, reasons.map((r) => h("li", { title: r }, h("div", {}, human(r), h("div", { class: "code" }, r))))));
    const facts = [];
    if (plan.item_id || plan.assess_item) facts.push(["Exercise", plan.item_id || plan.assess_item]);
    if (plan.hint_level != null) facts.push(["Hint level", String(plan.hint_level)]);
    if (plan.misconception) facts.push(["Misconception", (S.names[plan.misconception] || human(plan.misconception.split(".").pop())) + " (a hypothesis to probe, not a label)"]);
    if (plan.prerequisite) facts.push(["Prerequisite", plan.prerequisite]);
    if (plan.withhold_answer != null) facts.push(["Final answer", plan.withhold_answer ? "withheld from the reply" : "may be shown"]);
    if (plan.style || plan.depth) facts.push(["Applied preferences", [plan.style && "style " + plan.style, plan.depth && "depth " + plan.depth].filter(Boolean).join(", ")]);
    if (facts.length) nodes.push(h("dl", { class: "kv" }, facts.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])));
    const used = (why && why.evidence) || [];
    if (used.length) nodes.push(h("h4", {}, "Evidence it read"), h("ul", { class: "list" }, used.map((e) => h("li", {}, h("span", {}, h("span", { class: "tag code" }, e.item || e.obs_id), " ", [e.assistance, e.outcome].filter(Boolean).join(" · ")), tag({ active: "still recorded", deleted: "removed since", superseded: "corrected since" }[e.status] || e.status, e.status === "active" ? "ok" : "warn")))));
    const attempts = ex.attempts || [];
    if (attempts.length || (ex.preferences || []).length) {
      nodes.push(h("h4", {}, "Read from your message"));
      nodes.push(h("ul", { class: "list" },
        attempts.map((a) => h("li", {}, h("span", {}, h("span", { class: "span-hl" }, a.span || ""), "  →  answer ", h("b", {}, String(a.answer)), a.unit ? " " + a.unit : ""), tag(a.item_id || "attempt", "info"))),
        (ex.preferences || []).map((p) => h("li", {}, h("span", {}, h("span", { class: "span-hl" }, p.span || ""), "  →  ", human(p.kind || p.key), " ", h("b", {}, show(p.value))), tag(p.lasting ? "lasting" : "this turn")))));
    }
    const act = plan.activation || {}, not = plan.not_activated || {};
    if (Object.keys(act).length || Object.keys(not).length) {
      nodes.push(h("h4", {}, "Specialist agents"));
      nodes.push(h("div", { class: "agents" },
        Object.entries(act).map(([k, v]) => h("div", { class: "agent" }, tag(human(k), "accent"), h("span", { class: "why" }, "called: " + v))),
        Object.entries(not).map(([k, v]) => h("div", { class: "agent" }, tag(human(k)), h("span", { class: "why" }, "skipped: " + v)))));
    }
    el.replaceChildren(...nodes);
  }
  function renderChecks() {
    const el = $("panel-checks"), t = selectedTurn();
    if (!t) { el.replaceChildren(...emptyPanel("Checks and sources", "Select a tutor reply to see which automatic checks ran on it and which textbook passages the tutor was given.")); return; }
    const nodes = [h("div", { class: "section-head" }, h("h3", {}, "Checks on this reply"), h("span", { class: "sub" }, "academic content only, never about you"))];
    const v = t.verification;
    if (v) {
      if (NOTICE[v.action]) nodes.push(h("div", { class: "callout warn" }, h("div", {}, h("b", {}, v.action === "repaired" ? "Rewritten after a check" : "Safe fallback shown"), h("p", {}, NOTICE[v.action]))));
      nodes.push(...(v.checks || []).map((c) => { const [label, kind] = CHECK[c.status] || [human(c.status), ""];
        return h("div", { class: "check" }, tag(label, kind), h("div", {}, h("b", {}, c.check), c.method ? h("span", { class: "muted-text" }, " · " + c.method) : null,
          (c.assumptions || []).length ? h("div", { class: "muted-text" }, "Assumes: " + c.assumptions.join("; ")) : null,
          c.status !== "passed" && c.limits ? h("div", { class: "muted-text" }, "Limit of this check: " + c.limits) : null)); }));
      nodes.push(h("p", { class: "muted-text" }, "Only the items listed were checked. They do not guarantee the reply is correct."));
    } else nodes.push(h("p", { class: "muted-text" }, "No automatic checks were needed for this kind of reply (for example, a question or a hint that withholds the answer)."));
    const g = (t.inspect || {}).guard;
    if (g) nodes.push(h("h4", {}, "Answer-leak guard"), h("pre", { class: "json" }, JSON.stringify(g, null, 2)));
    nodes.push(h("h4", {}, "Textbook passages given to the tutor"));
    nodes.push(t.sources && t.sources.length
      ? h("div", { class: "list" }, t.sources.map((s) => h("div", { class: "source" }, h("b", {}, `[${s.ref}] ${s.book}`), h("span", { class: "muted-text" }, ` · ${s.section}`), h("blockquote", {}, s.text))))
      : h("p", { class: "muted-text" }, "None for this reply. Retrieval draws on openly licensed textbooks when a passage is relevant."));
    el.replaceChildren(...nodes);
  }
  function highlight(obj) {
    const esc = JSON.stringify(obj, null, 2).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    return esc.replace(/("(?:\\.|[^"\\])*")(\s*:)?|\b(true|false)\b|\bnull\b|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?/g, (m, str, colon, bool) =>
      str ? (colon ? `<span class="k">${str}</span>${colon}` : `<span class="s">${str}</span>`) : bool ? `<span class="b">${m}</span>` : m === "null" ? `<span class="z">${m}</span>` : `<span class="n">${m}</span>`);
  }
  function renderTrace() {
    const el = $("panel-trace"), t = selectedTurn();
    if (!t) { el.replaceChildren(...emptyPanel("Engineering trace", "Select a tutor reply to see its structured decision trace: plan, extraction, guard, model calls, tokens and latency. It contains no hidden model reasoning.")); return; }
    const i = t.inspect || {}, tok = i.tokens || {};
    const stat = (v, k) => h("div", { class: "stat" }, h("div", { class: "v" }, v == null ? "-" : String(v)), h("div", { class: "k" }, k));
    const pre = h("pre", { class: "json" }); pre.innerHTML = highlight(i);      // escaped in highlight() before colouring
    el.replaceChildren(h("div", { class: "section-head" }, h("h3", {}, "Engineering trace"), h("span", { class: "tag code" }, t.status || "")),
      h("p", { class: "muted-text" }, i.path || ""),
      h("div", { class: "stats" }, stat(i.model_calls, "calls"), stat(tok.prompt, "tokens in"), stat(tok.completion, "tokens out"), stat(i.latency_s != null ? i.latency_s + " s" : null, "latency")),
      pre);
  }

  // ---------- record edits ----------
  async function afterEdit(msg) { toast(msg); await refreshProfile(); }
  async function remove(obsId) { if (await attempt(() => api("DELETE", "/api/observation/" + encodeURIComponent(obsId)))) await afterEdit("Removed. Every conclusion was recomputed from what is left."); }
  async function correct(obsId, value) {
    const n = Number(value); if (value === "" || !Number.isFinite(n)) { toast("Enter a number.", true); return; }
    if (await attempt(() => api("POST", "/api/correct/" + encodeURIComponent(obsId), { answer: n }))) await afterEdit("Answer corrected. Every conclusion was recomputed.");
  }
  async function savePref(key, value, onlyHere) {
    if (!S.token && !(await startSession())) return;
    if (await attempt(() => api("PUT", "/api/preference", { key, value, ...(onlyHere ? { course: S.course } : {}) }))) await afterEdit("Preference saved.");
  }

  // ---------- wiring ----------
  function renderAll() { renderCourses(); renderExercise(); renderMessages(); renderSuggestions(); renderInspector(); renderCode(); }
  function renderCode() { $("code-row").hidden = !S.token; $("session-code").textContent = S.token ? S.token.slice(0, 6) + "…" + S.token.slice(-4) : ""; }
  function autosize() { const m = $("msg"); m.style.height = "auto"; m.style.height = Math.min(m.scrollHeight, 160) + "px"; }

  $("seed").addEventListener("change", () => ($("seed-hint").textContent = SEED_HINTS[$("seed").value]));
  $("start").addEventListener("click", startSession);
  $("form").addEventListener("submit", (e) => { e.preventDefault(); send($("msg").value); });
  $("msg").addEventListener("input", autosize);
  $("msg").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send($("msg").value); } });
  document.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
  $("copy-code").addEventListener("click", async () => { try { await navigator.clipboard.writeText(S.token); toast("Session code copied."); } catch { toast("Copy failed; select the code instead.", true); } });
  $("resume").addEventListener("click", async () => {
    const code = $("resume-code").value.trim(); if (!code) return;
    const prev = S.token; S.token = code;
    try { await api("GET", "/api/profile?course=" + encodeURIComponent(S.course)); }      // the server rejects a code it did not issue
    catch (e) { S.token = prev; toast(e.message, true); return; }
    sessionStorage.setItem("edumas.token", code); S.rooms = {}; S.explained = {}; $("resume-code").value = "";
    renderAll(); await refreshProfile(); toast("Session resumed.");
  });

  (async function init() {
    $("seed-hint").textContent = SEED_HINTS[$("seed").value];
    loadEnv();
    const c = await attempt(() => api("GET", "/api/courses"));
    S.courses = (c && c.courses) || []; S.course = S.courses.length ? S.courses[0].id : null;
    if (S.token) { try { await api("GET", "/api/profile?course=" + encodeURIComponent(S.course)); } catch { S.token = null; sessionStorage.removeItem("edumas.token"); } }
    renderAll(); await refreshProfile();
  })();
})();
