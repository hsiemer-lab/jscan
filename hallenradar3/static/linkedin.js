"use strict";
// LinkedIn area. Uses the helpers from app.js (h, api, act, toast, render, formData, extLink, country, meta).

const LI_SECTIONS = {
  uebersicht: "Übersicht", redaktion: "Redaktion · Ideen & Texte", plan: "Redaktionsplan",
  verbindungen: "Projekte und Verbindungen", suche: "Suche", aktionen: "Aktionen",
  wissen: "Wissensdatenbank", profil: "Profil", hilfe: "Hilfe",
};
const STAGE_LABEL = { idee: "Idee", schreiben: "In Arbeit", eingeplant: "Eingeplant", archiv: "Archiv" };
const PUBLISH_LABEL = { sending: "wird veröffentlicht", published: "veröffentlicht", failed: "fehlgeschlagen – neu einplanen",
  unknown: "unklar – bitte auf LinkedIn prüfen", reconnect: "LinkedIn neu verbinden und neu einplanen" };

function liSearchUrl(kind, terms) {
  const url = new URL(`https://www.linkedin.com/search/results/${kind}/`);
  url.searchParams.set("keywords", terms.filter(Boolean).map((t) => `"${String(t).replace(/"/g, "")}"`).join(" "));
  return url.href;
}
function outLink(text, url) { return h("a", { class: "button", href: url, target: "_blank", rel: "noopener noreferrer" }, text); }
function toLocalInput(ts) {
  const d = ts ? new Date(ts * 1000) : new Date(Date.now() + 864e5);
  d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
  return d.toISOString().slice(0, 16);
}
function aiOutput() { return h("div", { class: "card ai-out", role: "status", hidden: true }); }
function showAI(box, text, sources) {
  box.hidden = false;
  box.replaceChildren(h("dd", {}, text),
    sources && sources.length ? h("p", { class: "meta" }, "Wissen: ", ...sources.flatMap((s, i) => [i ? " · " : "", s.source ? extLink(s.source, s.title) : s.title])) : null);
}

async function viewLinkedIn(section = "uebersicht", query = "") {
  if (query.includes("verbindung=ok")) toast("LinkedIn ist verbunden.");
  if (query.includes("verbindung=fehler")) toast("Die LinkedIn-Verbindung hat nicht geklappt. Bitte erneut versuchen.");
  const data = await api("/api/linkedin");
  const head = h("h1", {}, LI_SECTIONS[section] || LI_SECTIONS.uebersicht);
  const views = { uebersicht: liOverview, redaktion: liCompose, plan: liPlan, verbindungen: liConnections, suche: liSearch,
    aktionen: liActions, wissen: liKnowledge, profil: liProfile, hilfe: liHelp };
  render(head, await (views[section] || liOverview)(data));
}

// ---------- overview ----------
function liOverview(data) {
  const next = data.posts.filter((p) => p.stage === "eingeplant" && p.scheduled_at).sort((a, b) => a.scheduled_at - b.scheduled_at)[0];
  const counts = Object.fromEntries(Object.keys(STAGE_LABEL).map((s) => [s, data.posts.filter((p) => p.stage === s).length]));
  return h("div", { class: "grid2" },
    h("div", { class: "card" }, h("h2", {}, "Dein LinkedIn"),
      h("p", {}, data.linkedin.name || data.brand.displayName || me.name),
      h("p", { class: "meta" }, !data.linkedin.configured ? "LinkedIn ist auf dem Server noch nicht eingerichtet."
        : data.linkedin.ready ? "Verbunden" : data.linkedin.connected ? "Freigabe abgelaufen – bitte unter Profil neu verbinden" : "Nicht verbunden"),
      h("div", { class: "row" }, h("a", { class: "button", href: "#linkedin/plan" }, "Redaktionsplan"),
        h("a", { class: "button", href: "#linkedin/redaktion" }, "Redaktion · Ideen & Texte"))),
    h("div", { class: "card" }, h("h2", {}, "Nächster Beitrag"),
      next ? h("div", {}, h("strong", {}, next.title), h("p", { class: "meta" }, fmtDateTime(next.scheduled_at)),
        next.media.length ? h("p", { class: "meta" }, `${next.media.length} Anhänge`) : null)
        : h("p", { class: "meta" }, "Noch kein Beitrag mit Veröffentlichungstermin.")),
    h("div", { class: "card" }, h("h2", {}, "Redaktionsplan"),
      h("dl", {}, ...Object.entries(STAGE_LABEL).flatMap(([s, l]) => [h("dt", {}, l), h("dd", {}, counts[s])]))),
    h("div", { class: "card" }, h("h2", {}, "LinkedIn-Postfach"),
      h("p", { class: "meta" }, "Nachrichten lassen sich über diese Anbindung nicht lesen oder beantworten."),
      outLink("LinkedIn-Postfach öffnen", "https://www.linkedin.com/messaging/")));
}

// ---------- compose ----------
function liCompose(data) {
  const knowledge = h("select", { name: "knowledge" }, h("option", { value: "" }, "Automatisch passendes Wissen wählen"),
    ...data.knowledge.map((k) => h("option", { value: k.id }, k.title)));
  const briefing = h("textarea", { placeholder: "Worum soll es gehen? Anlass, Zielgruppe, Kernaussage …" });
  const out = h("textarea", { placeholder: "Hier erscheint der Entwurf. Du kannst ihn bearbeiten." });
  const sources = h("p", { class: "meta" });
  const title = h("input", { placeholder: "Arbeitstitel" });
  const gen = h("button", { class: "primary", disabled: !data.ai }, "Entwurf erzeugen");
  gen.addEventListener("click", () => act(gen, async () => {
    const r = await api("/api/linkedin/ai/redaktion", { method: "POST", body: { text: briefing.value, knowledge_id: knowledge.value ? Number(knowledge.value) : null } });
    out.value = r.text;
    if (!title.value) title.value = briefing.value.split("\n")[0].slice(0, 80);
    sources.replaceChildren(r.sources.length ? "Genutztes Wissen: " : "", ...r.sources.flatMap((s, i) => [i ? " · " : "", s.source ? extLink(s.source, s.title) : s.title]));
  }));
  const save = h("button", {}, "In den Redaktionsplan übernehmen");
  save.addEventListener("click", () => act(save, async () => {
    await api("/api/linkedin/posts", { method: "POST", body: { title: title.value || "Neuer Beitrag", text: out.value, stage: out.value ? "schreiben" : "idee" } });
    location.hash = "linkedin/plan";
  }, "Im Redaktionsplan gespeichert."));
  const count = h("span", { class: "meta" });
  out.addEventListener("input", () => { count.textContent = `${out.value.length} / 3.000 Zeichen`; });
  return h("div", {},
    !data.ai ? h("p", { class: "notice" }, "Für die KI-Funktion fehlt der Anthropic-API-Schlüssel (Einstellungen des Inhabers).") : null,
    h("label", {}, "Briefing", briefing), h("label", {}, "Wissenseintrag", knowledge), h("div", { class: "row" }, gen),
    h("h2", {}, "Entwurf"), h("label", {}, "Titel", title), out, h("div", { class: "row" }, count, sources), h("div", { class: "row" }, save));
}

// ---------- plan ----------
function liPlan(data) {
  const wrap = h("div");
  const newBtn = h("button", { class: "primary", onclick: () => wrap.prepend(postEditor(data, null)) }, "+ Neuer Beitrag");
  const groups = Object.entries(STAGE_LABEL).map(([stage, label]) => {
    const items = data.posts.filter((p) => p.stage === stage);
    return h("div", {}, h("h2", {}, `${label} (${items.length})`),
      items.length ? h("div", {}, ...items.map((p) => postEditor(data, p))) : h("p", { class: "empty" }, "Keine Beiträge."));
  });
  wrap.append(...groups);
  return h("div", {}, h("div", { class: "row" }, newBtn,
    !data.linkedin.ready ? h("span", { class: "meta" }, "Zum Einplanen zuerst unter Profil mit LinkedIn verbinden.") : null), wrap);
}

function postEditor(data, post) {
  const p = post || { id: null, title: "", text: "", stage: "idee", media: [], publish_status: "" };
  const locked = ["sending", "unknown", "published"].includes(p.publish_status) || p.stage === "archiv";
  const title = h("input", { value: p.title, placeholder: "Titel", disabled: locked });
  const text = h("textarea", { disabled: locked }); text.value = p.text;
  const stage = h("select", { disabled: locked }, ...["idee", "schreiben", "eingeplant"].map((s) => h("option", { value: s, selected: p.stage === s }, STAGE_LABEL[s])));
  const when = h("input", { type: "datetime-local", value: toLocalInput(p.scheduled_at), disabled: locked });
  const whenLabel = h("label", {}, "Veröffentlichen am", when);
  const syncWhen = () => { whenLabel.hidden = stage.value !== "eingeplant"; };
  stage.addEventListener("change", syncWhen); syncWhen();
  const count = h("span", { class: "meta" }, `${p.text.length} / 3.000`);
  text.addEventListener("input", () => { count.textContent = `${text.value.length} / 3.000`; });
  const reload = () => viewLinkedIn("plan");
  const body = () => ({ title: title.value, text: text.value, stage: stage.value,
    scheduled_at: stage.value === "eingeplant" ? Math.floor(new Date(when.value).getTime() / 1000) : null });
  const buttons = [];
  if (!locked) {
    buttons.push(h("button", { class: "primary", onclick: (e) => act(e.currentTarget, async () => {
      if (p.id) await api(`/api/linkedin/posts/${p.id}`, { method: "PUT", body: body() });
      else await api("/api/linkedin/posts", { method: "POST", body: body() });
      reload();
    }, "Gespeichert.") }, "Speichern"));
    if (p.id) buttons.push(h("button", { onclick: (e) => {
      if (!confirm("Diesen Beitrag jetzt auf deinem LinkedIn-Profil veröffentlichen?")) return;
      act(e.currentTarget, async () => {
        await api(`/api/linkedin/posts/${p.id}`, { method: "PUT", body: { ...body(), stage: "schreiben" } });
        await api(`/api/linkedin/posts/${p.id}/publish-now`, { method: "POST" }); reload();
      }, "Wird veröffentlicht.");
    } }, "Jetzt veröffentlichen"));
  }
  if (p.id && p.publish_status !== "sending") buttons.push(h("button", { class: "danger", onclick: (e) => {
    if (confirm("Beitrag hier löschen? Auf LinkedIn veröffentlichte Beiträge bleiben dort bestehen.")) act(e.currentTarget, async () => { await api(`/api/linkedin/posts/${p.id}`, { method: "DELETE" }); reload(); });
  } }, "Löschen"));

  const mediaRow = h("div", { class: "media" }, ...p.media.map((m) => h("div", { class: "thumb" },
    m.preview ? h("img", { src: m.preview, alt: m.name }) : h("span", { class: "pill" }, m.name),
    !locked ? h("button", { class: "ghost danger", "aria-label": `${m.name} entfernen`, onclick: (e) => act(e.currentTarget, async () => {
      await api(`/api/linkedin/posts/${p.id}/media/${m.id}`, { method: "DELETE" }); reload(); }) }, "×") : null)));
  let upload = null;
  if (p.id && !locked) {
    const input = h("input", { type: "file", multiple: true, accept: "image/*,video/mp4,application/pdf" });
    input.addEventListener("change", async () => {
      for (const file of input.files) {
        const res = await fetch(`/api/linkedin/posts/${p.id}/media`, { method: "POST", body: file, credentials: "same-origin",
          headers: { "x-hallenradar": "1", "content-type": file.type || "application/octet-stream", "x-file-name": encodeURIComponent(file.name) } });
        if (!res.ok) { toast((await res.json().catch(() => ({}))).detail || "Upload fehlgeschlagen."); break; }
      }
      reload();
    });
    upload = h("label", {}, "Bilder (bis 20), ein Video (MP4) oder ein PDF, je bis 25 MB", input);
  }
  return h("div", { class: "card" },
    h("div", { class: "row" }, h("span", { class: "pill" }, STAGE_LABEL[p.stage]),
      p.publish_status ? h("span", { class: "pill " + (p.publish_status === "published" ? "ok" : "warn") }, PUBLISH_LABEL[p.publish_status] || p.publish_status) : null,
      p.scheduled_at ? h("span", { class: "meta" }, fmtDateTime(p.scheduled_at)) : null,
      p.post_url ? extLink(p.post_url, "Auf LinkedIn ansehen") : null),
    h("div", { class: "stack" }, title, text, h("div", { class: "row" }, count),
      !locked ? h("div", { class: "row" }, h("label", {}, "Status", stage), whenLabel) : null),
    p.id ? mediaRow : h("p", { class: "meta" }, "Anhänge lassen sich nach dem ersten Speichern hinzufügen."), upload,
    h("div", { class: "row" }, ...buttons));
}

// ---------- projects and connections ----------
async function liConnections(data) {
  const projects = await api("/api/projects?min_relevance=0");
  const q = h("input", { type: "search", placeholder: "Projekte suchen …" });
  const list = h("div", { class: "list" });
  const draw = () => {
    const terms = q.value.toLowerCase().split(/\s+/).filter(Boolean);
    const rows = projects.filter((p) => terms.every((t) => `${p.title} ${p.city} ${country(p.country)}`.toLowerCase().includes(t))).slice(0, 40);
    list.replaceChildren(...rows.map((p) => {
      const out = aiOutput();
      const btn = h("button", { disabled: !data.ai }, "Kontaktvorschlag erstellen");
      btn.addEventListener("click", () => act(btn, async () => { showAI(out, (await api("/api/linkedin/ai/kontakt", { method: "POST", body: { project_id: p.id } })).text); }));
      return h("div", { class: "card" }, h("h3", {}, h("a", { href: `#projekt/${p.id}` }, p.title)),
        h("p", { class: "meta" }, [p.city, country(p.country), STATUS_LABEL[p.status]].filter(Boolean).join(" · ")),
        h("div", { class: "row" },
          outLink("Zuständige auf LinkedIn suchen", liSearchUrl("people", ["Sportstätten", p.city])),
          outLink("Organisation suchen", liSearchUrl("companies", [p.city])),
          outLink("Beiträge zum Projekt", liSearchUrl("content", [p.title.split(" ").slice(0, 4).join(" "), p.city])), btn), out);
    }));
  };
  q.addEventListener("input", draw); draw();
  return h("div", {}, h("p", { class: "meta" }, "Radarprojekte mit vorbereiteten LinkedIn-Suchen. Nachrichten sendest du selbst in LinkedIn; der Kontaktvorschlag ist ein Entwurf."), q, list);
}

// ---------- search ----------
function liSearch() {
  const fields = [["query", "Stichwörter"], ["industry", "Branche"], ["place", "Ort"], ["role", "Position oder Funktion"],
    ["person", "Name der Person"], ["company", "Aktuelle Firma"], ["previous", "Frühere Firma"]];
  const form = h("form", { class: "stack" },
    h("label", {}, "Suchbereich", h("select", { name: "category" }, h("option", { value: "people" }, "Personen"),
      h("option", { value: "companies" }, "Unternehmen"), h("option", { value: "content" }, "Beiträge"))),
    ...fields.map(([n, l]) => h("label", {}, l, h("input", { name: n }))));
  const preview = h("output", { class: "link-box" });
  const run = h("button", { class: "primary" }, "Auf LinkedIn suchen");
  const build = () => {
    const f = formData(form);
    const terms = fields.slice(1).map(([n]) => (f[n] || "").replace(/"/g, "").trim()).filter(Boolean).map((v) => `"${v}"`);
    if ((f.query || "").trim()) terms.unshift(terms.length ? `(${f.query.trim()})` : f.query.trim());
    return terms.join(" AND ");
  };
  const update = () => { const s = build(); preview.textContent = s || "Mindestens einen Suchbegriff eingeben."; run.disabled = !s; };
  form.addEventListener("input", update);
  run.addEventListener("click", () => {
    const url = new URL(`https://www.linkedin.com/search/results/${formData(form).category}/`);
    url.searchParams.set("keywords", build());
    window.open(url.href, "_blank", "noopener,noreferrer");
  });
  update();
  return h("div", { class: "grid2" }, form, h("div", { class: "card" }, h("h2", {}, "Suchvorschau"), preview, h("div", { class: "row" }, run),
    h("p", { class: "meta" }, "Netzwerkgrad und genaue Filter stellst du in LinkedIn unter „Alle Filter“ ein."),
    outLink("Sales Navigator öffnen", "https://www.linkedin.com/sales/search/people")));
}

// ---------- actions (engagement suggestions) ----------
function liActions(data) {
  const keywords = h("input", { value: data.keywords, placeholder: "z. B. Sporthallenboden, Schulsport, Parkett" });
  const saveKw = h("button", {}, "Stichwörter speichern");
  saveKw.addEventListener("click", () => act(saveKw, () => api("/api/linkedin/keywords", { method: "PUT", body: { keywords: keywords.value } }), "Gespeichert."));
  const openSearch = h("button", { onclick: () => { const u = new URL("https://www.linkedin.com/search/results/content/"); u.searchParams.set("keywords", keywords.value); window.open(u.href, "_blank", "noopener,noreferrer"); } }, "Beitragssuche öffnen");
  const post = h("textarea", { placeholder: "Text eines LinkedIn-Beitrags hier einfügen …" });
  const out = aiOutput();
  const go = h("button", { class: "primary", disabled: !data.ai }, "Reaktion und Kommentare vorschlagen");
  go.addEventListener("click", () => act(go, async () => showAI(out, (await api("/api/linkedin/ai/aktion", { method: "POST", body: { text: post.value } })).text)));
  return h("div", {}, h("div", { class: "card" }, h("h2", {}, "Beiträge finden"), keywords, h("div", { class: "row" }, saveKw, openSearch)),
    h("div", { class: "card" }, h("h2", {}, "Kommentarvorschläge"), h("p", { class: "meta" }, "Vorschläge werden nicht automatisch veröffentlicht."), post, h("div", { class: "row" }, go), out));
}

// ---------- knowledge ----------
function liKnowledge(data) {
  const form = h("form", { class: "stack card" }, h("h2", {}, "Neuer Eintrag"),
    h("label", {}, "Titel", h("input", { name: "title", required: true })),
    h("label", {}, "Text", h("textarea", { name: "text", required: true })),
    h("label", {}, "Quelle (Link)", h("input", { name: "source", type: "url" })),
    h("div", { class: "row" }, h("button", { class: "primary" }, "Speichern")));
  const importUrl = h("input", { type: "url", placeholder: "https://… öffentliche Webseite" });
  const importBtn = h("button", { disabled: !data.ai }, "Link mit KI auslesen");
  importBtn.addEventListener("click", () => act(importBtn, async () => {
    const r = await api("/api/linkedin/ai/wissen-import", { method: "POST", body: { source: importUrl.value } });
    form.elements.title.value = r.title; form.elements.text.value = r.text; form.elements.source.value = r.source;
    toast("Bitte prüfen und speichern.");
  }));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    await act(form.querySelector("button.primary"), async () => { await api("/api/linkedin/knowledge", { method: "POST", body: formData(form) }); viewLinkedIn("wissen"); }, "Gespeichert.");
  });
  const question = h("input", { placeholder: "Frage an die Wissensdatenbank …" });
  const answer = aiOutput();
  const askBtn = h("button", { disabled: !data.ai }, "Fragen");
  askBtn.addEventListener("click", () => act(askBtn, async () => { const r = await api("/api/linkedin/ai/frage", { method: "POST", body: { text: question.value } }); showAI(answer, r.text, r.sources); }));
  const filter = h("input", { type: "search", placeholder: "Wissen durchsuchen" });
  const list = h("div");
  const draw = () => {
    const t = filter.value.toLowerCase();
    list.replaceChildren(...data.knowledge.filter((k) => !t || `${k.title} ${k.text}`.toLowerCase().includes(t)).map((k) => knowledgeCard(k)));
  };
  filter.addEventListener("input", draw); draw();
  return h("div", {}, h("p", { class: "meta" }, "Gemeinsames Firmenwissen für alle Kollegen. Es fließt in Redaktion, Antworten und die Strategien des Assistenten ein."),
    h("div", { class: "card" }, h("h2", {}, "Fragen"), h("div", { class: "row" }, question, askBtn), answer),
    h("div", { class: "card" }, h("h2", {}, "Aus einer Webseite übernehmen"), h("div", { class: "row" }, importUrl, importBtn)),
    form, h("h2", {}, `Einträge (${data.knowledge.length})`), filter, list);
}

function knowledgeCard(k) {
  const card = h("div", { class: "card" }, h("strong", {}, k.title), h("p", { class: "meta" }, `${k.author || "–"} · ${fmtDate(k.updated)}`),
    h("dd", {}, k.text), k.source ? h("p", {}, extLink(k.source, "Quelle")) : null);
  if (k.editable) {
    card.append(h("div", { class: "row" },
      h("button", { onclick: () => {
        const form = h("form", { class: "stack" }, h("input", { name: "title", value: k.title }),
          Object.assign(h("textarea", { name: "text" }), { value: k.text }), h("input", { name: "source", value: k.source, type: "url" }),
          h("div", { class: "row" }, h("button", { class: "primary" }, "Speichern")));
        form.addEventListener("submit", async (e) => { e.preventDefault(); await act(form.querySelector("button"), async () => { await api(`/api/linkedin/knowledge/${k.id}`, { method: "PUT", body: formData(form) }); viewLinkedIn("wissen"); }); });
        card.replaceChildren(form);
      } }, "Bearbeiten"),
      h("button", { class: "danger", onclick: (e) => { if (confirm(`„${k.title}“ löschen?`)) act(e.currentTarget, async () => { await api(`/api/linkedin/knowledge/${k.id}`, { method: "DELETE" }); viewLinkedIn("wissen"); }); } }, "Löschen")));
  }
  return card;
}

// ---------- profile ----------
function liProfile(data) {
  const li = data.linkedin;
  const conn = h("div", { class: "card" }, h("h2", {}, "LinkedIn-Verbindung"),
    h("p", {}, !li.configured ? "LinkedIn ist auf dem Server noch nicht eingerichtet (LinkedIn-App, siehe Anleitung)."
      : li.ready ? `Verbunden als ${li.name}` : li.connected ? "Freigabe abgelaufen." : "Nicht verbunden."),
    h("div", { class: "row" },
      li.configured ? h("button", { class: "primary", onclick: (e) => act(e.currentTarget, async () => { location.href = (await api("/api/linkedin/connect", { method: "POST" })).url; }) },
        li.connected ? "Neu verbinden" : "Mit LinkedIn verbinden") : null,
      li.connected ? h("button", { onclick: (e) => act(e.currentTarget, async () => { const r = await api("/api/linkedin/refresh-profile", { method: "POST" }); toast(`Profil aktualisiert: ${r.name}`); viewLinkedIn("profil"); }) }, "LinkedIn-Daten abrufen") : null,
      li.connected ? h("button", { class: "danger", onclick: (e) => { if (confirm("LinkedIn-Verbindung trennen? Eingeplante Beiträge werden dann nicht veröffentlicht.")) act(e.currentTarget, async () => { await api("/api/linkedin/disconnect", { method: "POST" }); viewLinkedIn("profil"); }); } }, "Trennen") : null));

  const b = data.brand;
  const groups = [
    ["Identität", [["displayName", "Anzeigename"], ["position", "Position"], ["company", "Firma"]]],
    ["Hintergrund", [["background", "Hintergrund und Erfahrung", true], ["mission", "Mission", true], ["vision", "Vision", true], ["values", "Werte", true]]],
    ["Zielgruppe und Stil", [["audience", "Zielgruppe", true], ["tone", "Tonalität", true], ["preferred", "Bevorzugte Themen und Wörter", true], ["avoid", "Vermeiden", true]]],
    ["Aktuelles LinkedIn-Profil", [["headline", "Profilslogan"], ["about", "Info-Text", true]]],
  ];
  const form = h("form", { class: "stack" }, ...groups.map(([title, fields]) => h("fieldset", { class: "card" }, h("legend", {}, title),
    ...fields.map(([name, label, long]) => h("label", {}, label, long ? Object.assign(h("textarea", { name }), { value: b[name] || "" })
      : h("input", { name, value: b[name] || "", readonly: name === "displayName" && li.connected ? true : null }))))),
    h("label", {}, "Schreibsprache", h("select", { name: "writingLanguage" }, h("option", { value: "" }, "wie Oberfläche"),
      ...Object.entries(data.languages).map(([c, n]) => h("option", { value: c, selected: b.writingLanguage === c }, n)))),
    h("div", { class: "row" }, h("button", { class: "primary" }, "Persönliche Marke speichern")));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    await act(form.querySelector("button.primary"), () => api("/api/linkedin/brand", { method: "PUT", body: formData(form) }), "Gespeichert.");
  });

  const check = aiOutput();
  const checkBtn = h("button", { disabled: !data.ai }, "Profil prüfen lassen");
  checkBtn.addEventListener("click", () => act(checkBtn, async () => {
    const r = await api("/api/linkedin/ai/profilcheck", { method: "POST", body: { text: `${form.elements.headline.value}\n\n${form.elements.about.value}` } });
    check.hidden = false;
    check.replaceChildren(h("h3", {}, "Vorgeschlagener Profilslogan"), h("dd", {}, r.headline), h("h3", {}, "Vorgeschlagener Info-Text"), h("dd", {}, r.about),
      h("h3", {}, "Checkliste"), h("dd", {}, r.checklist),
      h("div", { class: "row" }, h("button", { onclick: () => { form.elements.headline.value = r.headline; form.elements.about.value = r.about; toast("Übernommen – bitte speichern und in LinkedIn eintragen."); } }, "Vorschläge übernehmen")));
  }));

  const photos = h("div", { class: "media" }, ...data.photos.map((id) => h("div", { class: "thumb" }, h("img", { src: `/api/linkedin/photos/${id}`, alt: "" }),
    h("button", { class: "ghost danger", "aria-label": "Bild entfernen", onclick: (e) => act(e.currentTarget, async () => { await api(`/api/linkedin/photos/${id}`, { method: "DELETE" }); viewLinkedIn("profil"); }) }, "×"))));
  const photoInput = h("input", { type: "file", accept: "image/jpeg,image/png" });
  photoInput.addEventListener("change", async () => {
    const file = photoInput.files[0]; if (!file) return;
    const res = await fetch("/api/linkedin/photos", { method: "POST", body: file, credentials: "same-origin", headers: { "x-hallenradar": "1", "content-type": file.type } });
    if (!res.ok) toast((await res.json().catch(() => ({}))).detail || "Upload fehlgeschlagen."); else viewLinkedIn("profil");
  });
  return h("div", {}, conn, h("h2", {}, "Persönliche Marke"),
    h("p", { class: "meta" }, "Diese Angaben nutzt Claude für Profilcheck, Redaktion, Kontaktvorschläge und Kommentare."), form,
    h("div", { class: "card" }, h("h2", {}, "Profilcheck"), h("div", { class: "row" }, checkBtn), check),
    h("div", { class: "card" }, h("h2", {}, "Private Referenzbilder (bis 6)"), photos, h("label", {}, "JPG oder PNG bis 5 MB", photoInput)));
}

// ---------- help ----------
function liHelp() {
  const steps = [
    ["1. Verbinden", "Unter Profil „Mit LinkedIn verbinden“ wählen und die Freigabe bei LinkedIn bestätigen. Jedes Konto verbindet sein eigenes Profil."],
    ["2. Persönliche Marke", "Position, Firma, Hintergrund, Zielgruppe und Tonalität eintragen. Claude schreibt damit in deinem Stil."],
    ["3. Wissensdatenbank", "Firmenwissen mit Quelle ablegen oder eine öffentliche Webseite auslesen lassen. Alle Kollegen sehen die Einträge."],
    ["4. Redaktion", "Briefing eingeben, Entwurf erzeugen, bearbeiten und in den Redaktionsplan übernehmen."],
    ["5. Redaktionsplan", "Status „Eingeplant“ mit Termin wählen. Zum Termin wird der Beitrag mit bis zu 20 Bildern, einem Video oder einem PDF auf deinem Profil veröffentlicht und landet im Archiv. Bei „unklar“ zuerst auf LinkedIn prüfen."],
    ["6. Aktionen", "Stichwörter speichern, Beitragssuche öffnen, einen Beitrag einfügen und Kommentarvorschläge erhalten. Nichts wird automatisch kommentiert."],
    ["7. Projekte und Verbindungen", "Radarprojekte mit vorbereiteten LinkedIn-Suchen und einem Kontaktvorschlag. Nachrichten sendest du selbst."],
  ];
  return h("div", {}, ...steps.map(([t, d]) => h("div", { class: "card" }, h("h3", {}, t), h("p", {}, d))));
}
