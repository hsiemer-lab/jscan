"use strict";
// COURT-MEMBER: customers see their courts, documents, service and J-SHOP; Court Buddies and the
// owner manage customers, courts and files and work through the requests.

const COURT_CUSTOMER = [["court", "Start"], ["court/courts", "Deine Courts"], ["court/service", "Service"],
  ["court/shop", "J-SHOP"], ["einstellungen", "Mein Konto"]];
const COURT_STAFF = [["court", "Anfragen"], ["court/mitglieder", "Court Member"], ["court/einladen", "Court Member einladen"],
  ["court/profil", "Mein Court-Buddy-Profil"]];
const REQUEST_KIND = { service: "Serviceanfrage", bestellung: "Bestellanfrage" };
let courtBasket = [];

function courtSections() {
  if (me.role === "kunde") return COURT_CUSTOMER;
  return me.court_buddy ? COURT_STAFF : [];
}

async function upload(url, file, method = "POST") {
  const res = await fetch(url, { method, body: file, credentials: "same-origin",
    headers: { "x-hallenradar": "1", "content-type": file.type || "application/octet-stream", "x-file-name": encodeURIComponent(file.name) } });
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || "Upload fehlgeschlagen.");
}

function sizeLabel(bytes) {
  return bytes >= 1048576 ? `${(bytes / 1048576).toLocaleString(LOCALE[LANG], { maximumFractionDigits: 1 })} MB` : `${Math.max(1, Math.ceil(bytes / 1024))} KB`;
}

function courtPhoto(court, big = false) {
  const cls = "court-photo" + (big ? " big" : "");
  if (!court.photo) return h("span", { class: cls + " placeholder", "aria-hidden": "true" }, court.name.slice(0, 2).toUpperCase());
  return h("img", { class: cls, src: court.photo, alt: court.name, loading: "lazy" });
}

// Name typed back as confirmation for anything that cannot be undone.
async function confirmByName(name, warning, fn) {
  const typed = window.prompt(`${tr(warning)}\n\n${tr("Zur Bestätigung den Namen eingeben:")}\n${name}`);
  if (typed === null) return;
  if (typed.trim() !== name) return toast("Der Name stimmt nicht überein. Es wurde nichts gelöscht.");
  await fn(typed.trim());
}

function documentLibrary(court, canEdit, reload) {
  const groupOf = (name) => {
    const ext = name.split(".").pop().toLowerCase();
    return ["dwg", "dxf"].includes(ext) ? "Zeichnungen & Pläne" : ["jpg", "jpeg", "png", "webp"].includes(ext) ? "Bilder"
      : ["xlsx", "csv"].includes(ext) ? "Tabellen" : ext === "zip" ? "Archive" : "Dokumente";
  };
  const search = h("input", { type: "search", placeholder: "Dokumente durchsuchen" });
  const box = h("div");
  function draw() {
    const q = search.value.trim().toLowerCase();
    const groups = {};
    for (const f of court.files.filter((f) => f.name.toLowerCase().includes(q))) (groups[groupOf(f.name)] ||= []).push(f);
    box.replaceChildren(...["Zeichnungen & Pläne", "Dokumente", "Bilder", "Tabellen", "Archive"].filter((g) => groups[g]).flatMap((g) => [
      h("h4", {}, g),
      h("div", { class: "doc-grid" }, ...groups[g].map((f) => h("div", { class: "doc" },
        h("a", { href: `/api/court/files/${f.id}`, class: "doc-link" },
          h("span", { class: "doc-type" }, f.name.split(".").pop().toUpperCase()),
          h("span", {}, h("strong", { "data-raw": "" }, f.name), h("small", { class: "meta" }, `${sizeLabel(f.size)} · Herunterladen`))),
        canEdit ? h("button", { class: "danger", "aria-label": `${f.name} löschen`, onclick: (e) => {
          const btn = e.currentTarget;
          if (confirm(`Datei „${f.name}“ endgültig löschen?`)) act(btn, async () => { await api(`/api/court/files/${f.id}`, { method: "DELETE" }); reload(); }, "Gelöscht.");
        } }, "Löschen") : null)))]));
    if (!box.children.length) box.append(h("p", { class: "empty" }, court.files.length ? "Keine passenden Dokumente." : "Hier findest du bald die Unterlagen zu deinem Court."));
  }
  search.addEventListener("input", draw);
  draw();
  const parts = [h("h3", {}, `Dokumentenbibliothek (${court.files.length})`)];
  if (court.files.length > 4) parts.push(search);
  parts.push(box);
  if (canEdit) {
    const input = h("input", { type: "file", multiple: true, accept: ".pdf,.jpg,.jpeg,.jfif,.png,.webp,.heic,.heif,.dwg,.dxf,.docx,.xlsx,.csv,.zip" });
    input.addEventListener("change", () => act(input, async () => {
      for (const file of input.files) await upload(`/api/court/courts/${court.id}/files`, file);
      reload();
    }, "Hochgeladen."));
    parts.push(h("label", {}, "Dateien hinzufügen (PDF, Bilder, DWG/DXF, DOCX, XLSX, CSV, ZIP – je bis 15 MB)", input));
  }
  return h("div", { class: "library" }, ...parts);
}

async function viewCourt(sub = "", query = "") {
  const data = await api("/api/court");
  const refresh = () => viewCourt(sub, query);
  if (data.view === "keiner") {
    return render(h("h1", {}, "COURT-MEMBER"), h("div", { class: "card" },
      h("p", {}, "Im COURT-MEMBER-Bereich betreuen Court Buddies ihre Kunden: Courts, Dokumente, Service- und Bestellanfragen."),
      h("p", { class: "meta" }, "Der Inhaber kann dich unter Team als Court Buddy freischalten.")));
  }
  if (data.view === "kunde") await customerView(data, sub, query, refresh);
  else await staffView(data, sub, query, refresh);
  whenTranslated(data.translating, refresh);
}

// ---------- customers ----------
function customerView(data, sub, query, refresh) {
  const params = new URLSearchParams(query);
  const open = data.courts.find((c) => String(c.id) === params.get("id"));
  if (sub === "courts" && open) {
    return render(h("p", { class: "meta" }, h("a", { href: "#court/courts" }, "← Deine Courts")),
      h("div", { class: "court-head" }, courtPhoto(open, true), h("div", {}, h("h1", {}, open.name), h("p", { class: "meta" }, open.location))),
      open.details ? h("p", {}, open.details) : null,
      h("div", { class: "row" }, h("a", { class: "button", href: `#court/service?court=${open.id}` }, "Service anfragen"),
        h("a", { class: "button", href: `#court/shop?court=${open.id}` }, "J-SHOP")),
      documentLibrary(open, false, refresh));
  }
  const courtList = () => data.courts.length ? h("div", { class: "list" }, ...data.courts.map((c) =>
    h("a", { class: "item court-item", href: `#court/courts?id=${c.id}` }, courtPhoto(c),
      h("span", {}, h("strong", {}, c.name), h("span", { class: "meta" }, [c.location, `${c.files.length} Dokumente`].filter(Boolean).join(" · ")))))) :
    h("p", { class: "empty" }, "Noch keine Courts hinterlegt. Dein Court Buddy legt sie für dich an.");
  if (sub === "courts") return render(h("h1", {}, "Deine Courts"), courtList());
  if (sub === "service") return render(h("h1", {}, "Service"), requestForm(data, "service", params.get("court"), refresh));
  if (sub === "shop") return render(h("h1", {}, "J-SHOP"), shop(data, params.get("court"), refresh));

  const m = data.member;
  const buddy = h("div", { class: "card" }, h("p", { class: "eyebrow" }, "Dein Court Buddy"),
    m.buddy_name ? h("h2", {}, m.buddy_name) : h("p", {}, "Noch kein Court Buddy zugeordnet."),
    m.buddy_email ? h("p", {}, h("a", { href: `mailto:${m.buddy_email}` }, m.buddy_email)) : null,
    m.buddy_phone ? h("p", {}, h("a", { href: `tel:${m.buddy_phone.replace(/[^+\d]/g, "")}` }, m.buddy_phone)) : null);
  const recent = data.requests.slice(0, 5);
  render(h("h1", {}, `Willkommen, ${me.name}`),
    h("div", { class: "metrics" }, ...[["#court/courts", "Deine Courts", data.courts.length],
      ["#court/service", "Service", "→"], ["#court/shop", "J-SHOP", "→"]].map(([href, label, n]) => h("a", { href }, h("span", {}, label), h("strong", {}, n)))),
    buddy, h("h2", {}, "Deine Courts"), courtList(),
    recent.length ? h("div", {}, h("h2", {}, "Deine Anfragen"), ...recent.map((r) => requestCard(r))) : null);
}

function requestCard(r, staffActions) {
  return h("div", { class: "card" },
    h("div", { class: "row" }, h("strong", {}, REQUEST_KIND[r.kind]), h("span", { class: "pill" + (r.status === "offen" ? " warn" : " ok") }, r.status),
      h("span", { class: "meta" }, `${fmtDateTime(r.created)}${r.court_name ? " · " + r.court_name : ""}`)),
    staffActions ? h("p", { class: "meta" }, `${r.member_name}${r.company ? " · " + r.company : ""}`) : null,
    r.items.length ? h("ul", {}, ...r.items.map((i) => h("li", { "data-raw": "" }, i.summary))) : null,
    r.message ? h("p", {}, r.message) : null,
    staffActions ? staffActions(r) : null);
}

function courtChoice(courts, selected, required) {
  return h("label", {}, "Court", h("select", { name: "court_id", required: required || null },
    h("option", { value: "" }, required ? "Court auswählen" : "Allgemeine Anfrage"),
    ...courts.map((c) => h("option", { value: c.id, selected: String(c.id) === String(selected) }, c.name))));
}

function requestForm(data, kind, selected, refresh) {
  const form = h("form", { class: "card stack" }, courtChoice(data.courts, selected, false),
    h("label", {}, "Wie können wir dir helfen?", h("textarea", { name: "message", required: true, maxlength: 5000 })),
    h("button", { class: "primary" }, "Serviceanfrage senden"));
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const v = formData(form);
    act(form.querySelector("button"), async () => {
      await api("/api/court/requests", { method: "POST", body: { kind, court_id: v.court_id ? Number(v.court_id) : null, message: v.message } });
      form.reset(); refresh();
    }, "Deine Anfrage ist bei deinem Court Buddy angekommen.");
  });
  return h("div", {}, h("p", { class: "meta" }, "Dein Court Buddy bekommt die Anfrage sofort und meldet sich bei dir."), form);
}

function shop(data, selected, refresh) {
  if (!data.courts.length) return h("p", { class: "empty" }, "Sobald dein Court angelegt ist, kannst du eine Bestellanfrage senden.");
  const basket = h("div", { class: "card basket" });
  function drawBasket() {
    basket.replaceChildren(h("h2", {}, `Deine Bestellanfrage (${courtBasket.length})`),
      ...(courtBasket.length ? courtBasket.map((item, i) => h("div", { class: "row" }, h("span", { "data-raw": "" }, item.summary),
        h("button", { type: "button", onclick: () => { courtBasket.splice(i, 1); drawBasket(); } }, "Entfernen")))
        : [h("p", { class: "empty" }, "Wähle ein Produkt und füge die gewünschte Menge zu deiner Anfrage hinzu.")]),
      order);
  }
  const order = h("form", { class: "stack" }, courtChoice(data.courts, selected, true),
    h("label", {}, "Hinweise (Lieferadresse, Termin …)", h("textarea", { name: "message", maxlength: 5000 })),
    h("p", { class: "meta" }, "Richtwerte ohne Reserve, aufgerundet auf volle Gebinde. Preis, Verfügbarkeit und Lieferung klärt dein Court Buddy mit dir."),
    h("button", { class: "primary" }, "Bestellanfrage senden"));
  order.addEventListener("submit", (e) => {
    e.preventDefault();
    const v = formData(order);
    if (!courtBasket.length) return toast("Wähle mindestens ein Produkt.");
    act(order.querySelector("button"), async () => {
      await api("/api/court/requests", { method: "POST", body: { kind: "bestellung", court_id: Number(v.court_id), message: v.message,
        selections: courtBasket.map((i) => i.selection) } });
      courtBasket = []; refresh();
    }, "Deine Bestellanfrage ist bei deinem Court Buddy angekommen.");
  });

  const cards = Object.entries(data.catalog).map(([id, p]) => {
    const variant = h("select", {}, ...Object.keys(p.variants).map((v) => h("option", { value: v }, v)));
    const pack = h("select");
    const modes = [["manual", "Anzahl Gebinde eingeben"]];
    if (p.calculator) modes.push(["area", "Menge aus Fläche berechnen"]);
    if (p.calculator === "lines") modes.push(["lines", "Menge aus Linien berechnen"]);
    const mode = h("select", {}, ...modes.map(([k, l]) => h("option", { value: k }, l)));
    mode.value = p.calculator === "lines" ? "lines" : p.calculator ? "area" : "manual";
    const num = (attrs) => h("input", { type: "number", step: "any", min: "0.01", ...attrs });
    const fields = { quantity: num({ value: "1", min: "1", max: "999", step: "1" }), area: num({}), coats: h("select", {}, h("option", { value: "1" }, "1"), h("option", { value: "2" }, "2")),
      length: num({}), width: num({ value: "5" }) };
    const labels = { quantity: "Anzahl Gebinde", area: "Fläche (m²)", coats: "Anzahl Aufträge", length: "Linienlänge (m)", width: "Linienbreite (cm)" };
    const wraps = Object.fromEntries(Object.entries(fields).map(([k, input]) => [k, h("label", {}, labels[k], input)]));
    const result = h("p", { class: "meta", "aria-live": "polite" });
    function update() {
      pack.replaceChildren(...p.variants[variant.value].map((s) => h("option", { value: s }, `${s.toLocaleString(LOCALE[LANG])} L`)));
      const single = p.calculator === "lines" || (id === "wb-primer-11" && variant.value === "Clear");
      if (single) fields.coats.value = "1";
      fields.coats.disabled = single;
      wraps.quantity.hidden = mode.value !== "manual";
      wraps.area.hidden = wraps.coats.hidden = mode.value !== "area";
      wraps.length.hidden = wraps.width.hidden = mode.value !== "lines";
      result.textContent = "";
    }
    variant.addEventListener("change", update); mode.addEventListener("change", update); update();
    const hint = { lines: "120 m × 5 cm ≈ 1 L. Flächen: 6–8 m²/L.", primer: "8 m²/L je Auftrag. Clear: 1 Auftrag; White/Nordic: 1 oder 2 Aufträge.",
      area: "10 m²/L je Auftrag. Gebinde inklusive Härter." }[p.calculator];
    const add = h("button", { type: "button", class: "primary" }, "Berechnen und hinzufügen");
    add.addEventListener("click", () => act(add, async () => {
      if (courtBasket.length >= 50) throw new Error("Maximal 50 Positionen pro Anfrage.");
      const est = await api("/api/court/estimate", { method: "POST", body: { product: id, variant: variant.value, pack: pack.value, mode: mode.value,
        ...Object.fromEntries(Object.entries(fields).map(([k, input]) => [k, input.value])) } });
      courtBasket.push(est); drawBasket();
      const litres = (n) => n.toLocaleString(LOCALE[LANG], { maximumFractionDigits: 1 });
      const need = est.litres_min === est.litres_max ? litres(est.litres_max) : `${litres(est.litres_min)}–${litres(est.litres_max)}`;
      result.textContent = est.litres_max ? `${est.summary} · ${tr("Bedarf ca.")} ${need} L` : est.summary;
    }));
    return h("article", { class: "card product" },
      h("div", { class: "product-head" }, h("img", { src: p.image, alt: "", loading: "lazy" }),
        h("div", {}, h("strong", {}, p.name), h("div", { class: "meta" }, extLink(p.page, "Produktseite"), " · ", extLink(p.technicalPage, "Datenblatt")))),
      h("details", {}, h("summary", {}, "Produkt und Menge auswählen"),
        h("div", { class: "stack" }, h("label", {}, id === "hp800-sport" ? "Glanzgrad" : "Variante", variant), h("label", {}, "Gebindegröße", pack),
          h("label", {}, "Mengenbestimmung", mode), ...Object.values(wraps), hint ? h("p", { class: "meta" }, hint) : null, add, result)));
  });
  drawBasket();
  return h("div", { class: "shop" }, h("div", { class: "products" }, ...cards), basket);
}

// ---------- Court Buddies and owner ----------
function courtInviteBox(target, { link, name, email, language, sent }, reset = false) {
  if (sent) { target.replaceChildren(sentCard(name, email, link, reset)); target.scrollIntoView({ block: "nearest" }); return; }
  const texts = reset ? RESET_MAIL : INVITE_MAIL;
  const [subjectT, bodyT] = texts[language] || texts.de;
  const fill = (t) => t.replace("{area}", "COURT-MEMBER").replace("{name}", name).replace("{link}", link).replace("{me}", me.name);
  target.replaceChildren(h("div", { class: "card" },
    h("p", {}, reset ? `Link für ein neues Passwort für ${name} (72 Stunden gültig). Der Link ist persönlich – nur an diese Person senden:`
      : `Einladungslink für ${name} (72 Stunden gültig). Der Link ist persönlich – nur an diese Person senden:`),
    h("div", { class: "link-box" }, link),
    h("div", { class: "row" },
      h("button", { class: "primary", onclick: (e) => act(e.currentTarget, () => openInMail(email, fill(subjectT), fill(bodyT))) }, "Einladung in Outlook / E-Mail-App öffnen"),
      h("button", { onclick: (e) => act(e.currentTarget, () => navigator.clipboard.writeText(link), "Link kopiert.") }, "Link kopieren"))));
  target.scrollIntoView({ block: "nearest" });
}

function memberFields(m = {}, data, withAccount = false) {
  const fields = [];
  if (withAccount) fields.push(h("label", {}, "E-Mail", h("input", { name: "email", type: "email", required: true })));
  fields.push(h("label", {}, "Name", h("input", { name: "name", required: true, value: m.name || "" })),
    h("label", {}, "Organisation (Verein, Schule, Gemeinde)", h("input", { name: "company", value: m.company || "" })),
    h("label", {}, "Telefon", h("input", { name: "phone", type: "tel", value: m.phone || "" })),
    h("label", {}, "Adresse", h("textarea", { name: "address" }, m.address || "")));
  if (data.owner) fields.push(h("label", {}, "Court Buddy", h("select", { name: "buddy_id" },
    h("option", { value: "" }, "Ohne – liegt beim Inhaber"),
    ...data.buddies.map((b) => h("option", { value: b.id, selected: b.id === m.buddy_id }, b.name)))));
  return fields;
}

function staffView(data, sub, query, refresh) {
  if (sub === "einladen") {
    const out = h("div");
    const form = h("form", { class: "card stack" }, ...memberFields({ buddy_id: me.id }, data, true),
      h("label", {}, "Sprache", h("select", { name: "language" }, ...Object.entries(LANGUAGE_NAMES).map(([c, n]) => h("option", { value: c, selected: c === LANG }, n)))),
      h("label", {}, "Region", h("select", { name: "region" }, ...REGION_KEYS.map((k) => h("option", { value: k }, regionName(k))))),
      h("button", { class: "primary" }, "Einladung senden"));
    form.addEventListener("submit", (e) => {
      e.preventDefault();
      const v = formData(form);
      act(form.querySelector("button"), async () => {
        const r = await api("/api/court/members", { method: "POST", body: { ...v, buddy_id: v.buddy_id ? Number(v.buddy_id) : null } });
        form.reset();
        courtInviteBox(out, { name: v.name, email: v.email, language: v.language, ...r });
      });
    });
    return render(h("h1", {}, "Court Member einladen"),
      h("p", { class: "meta" }, "Der Kunde bekommt vom Court-Buddy-Postfach eine gestaltete Einladung mit persönlichem Link, legt sein Passwort fest und sieht danach seine Courts, Dokumente, Service und J-SHOP. Antworten landen bei dir."),
      out, form);
  }
  if (sub === "profil") {
    const form = h("form", { class: "card stack" }, h("label", {}, "Telefon (sehen deine Court Member)", h("input", { name: "phone", type: "tel", value: data.phone || "" })),
      h("button", { class: "primary" }, "Speichern"));
    form.addEventListener("submit", (e) => { e.preventDefault(); act(form.querySelector("button"), () => api("/api/court/phone", { method: "PUT", body: formData(form) }), "Gespeichert."); });
    return render(h("h1", {}, "Mein Court-Buddy-Profil"),
      h("p", { class: "meta" }, "Deine Court Member sehen deinen Namen, deine E-Mail-Adresse und diese Telefonnummer."), form);
  }
  if (sub === "mitglieder") return membersView(data, query, refresh);

  // requests
  const open = data.requests.filter((r) => r.status === "offen");
  const done = data.requests.filter((r) => r.status !== "offen");
  const actions = (r) => h("div", { class: "row" },
    h("button", { class: "primary", onclick: (e) => act(e.currentTarget, () => openInMail(r.member_email,
      `${tr(REQUEST_KIND[r.kind])}${r.court_name ? " · " + r.court_name : ""}`, "")) }, "Antwort in Outlook / E-Mail-App öffnen"),
    r.member_phone ? h("a", { class: "button", href: `tel:${r.member_phone.replace(/[^+\d]/g, "")}` }, r.member_phone) : null,
    h("button", { onclick: (e) => act(e.currentTarget, async () => {
      await api(`/api/court/requests/${r.id}/status`, { method: "POST", body: { done: r.status === "offen" } }); refresh();
    }) }, r.status === "offen" ? "Als erledigt markieren" : "Wieder öffnen"));
  render(h("h1", {}, "Anfragen"),
    h("div", { class: "metrics" }, ...[["#court", "Offene Anfragen", open.length], ["#court/mitglieder", "Court Member", data.members.length],
      ["#court/mitglieder", "Courts", data.members.reduce((n, m) => n + m.courts.length, 0)]].map(([href, label, n]) => h("a", { href }, h("span", {}, label), h("strong", {}, n)))),
    open.length ? h("div", {}, ...open.map((r) => requestCard(r, actions))) : h("p", { class: "empty" }, "Keine offenen Anfragen."),
    done.length ? h("details", {}, h("summary", {}, `Erledigt (${done.length})`), ...done.map((r) => requestCard(r, actions))) : null);
}

function membersView(data, query, refresh) {
  const params = new URLSearchParams(query);
  const m = data.members.find((x) => String(x.user_id) === params.get("id"));
  if (!m) {
    return render(h("h1", {}, "Court Member"),
      h("div", { class: "row" }, h("a", { class: "button primary", href: "#court/einladen" }, "+ Court Member einladen")),
      data.members.length ? h("div", { class: "list" }, ...data.members.map((x) => h("a", { class: "item", href: `#court/mitglieder?id=${x.user_id}` },
        h("strong", {}, x.name), h("span", { class: "meta" }, [x.company, `${x.courts.length} Courts`, data.owner ? (x.buddy_name || "ohne Court Buddy") : null].filter(Boolean).join(" · ")),
        h("span", { class: "meta" }, x.activated ? x.email : `${x.email} · Einladung offen`)))) : h("p", { class: "empty" }, "Noch keine Court Member."));
  }
  const reload = () => viewCourt("mitglieder", query);
  const linkOut = h("div");
  const form = h("form", { class: "stack" }, ...memberFields(m, data), h("button", { class: "primary" }, "Kontaktdaten speichern"));
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const v = formData(form);
    act(form.querySelector("button"), async () => {
      await api(`/api/court/members/${m.user_id}`, { method: "PATCH", body: { ...v, buddy_id: v.buddy_id ? Number(v.buddy_id) : null } }); reload();
    }, "Gespeichert.");
  });
  const courtCards = m.courts.map((c) => {
    const edit = h("form", { class: "stack" },
      h("label", {}, "Court-Name", h("input", { name: "name", required: true, value: c.name })),
      h("label", {}, "Standort", h("input", { name: "location", value: c.location })),
      h("label", {}, "Beschreibung (Boden, Baujahr, Pflegehinweise)", h("textarea", { name: "details" }, c.details)),
      h("button", { class: "primary" }, "Court speichern"));
    edit.addEventListener("submit", (e) => { e.preventDefault(); act(edit.querySelector("button"), async () => { await api(`/api/court/courts/${c.id}`, { method: "PATCH", body: formData(edit) }); reload(); }, "Gespeichert."); });
    const photo = h("input", { type: "file", accept: "image/*,.heic,.heif" });
    photo.addEventListener("change", () => act(photo, async () => { await upload(`/api/court/courts/${c.id}/photo`, photo.files[0], "PUT"); reload(); }, "Foto gespeichert."));
    return h("details", { class: "card", open: params.get("court") === String(c.id) || null },
      h("summary", { class: "court-item" }, courtPhoto(c), h("span", {}, h("strong", {}, c.name), h("span", { class: "meta" }, ` ${c.location}`))),
      edit,
      h("label", {}, c.photo ? "Court-Foto ersetzen" : "Court-Foto hochladen (JPG, PNG, WebP, HEIC)", photo),
      c.photo ? h("button", { class: "danger", onclick: (e) => { if (confirm("Court-Foto löschen?")) act(e.currentTarget, async () => { await api(`/api/court/courts/${c.id}/photo`, { method: "DELETE" }); reload(); }); } }, "Foto löschen") : null,
      documentLibrary(c, true, reload),
      data.owner ? h("button", { class: "danger", onclick: () => confirmByName(c.name, "Dieser Court und alle seine Dateien werden endgültig gelöscht.",
        (confirmation) => api(`/api/court/courts/${c.id}/delete`, { method: "POST", body: { confirmation } }).then(reload).catch((err) => toast(err.message))) }, "Court löschen") : null);
  });
  const add = h("form", { class: "stack" }, h("label", {}, "Court-Name", h("input", { name: "name", required: true, placeholder: "z. B. Sporthalle Nord" })),
    h("label", {}, "Standort", h("input", { name: "location" })), h("button", { class: "primary" }, "Court anlegen"));
  add.addEventListener("submit", (e) => {
    e.preventDefault();
    act(add.querySelector("button"), async () => {
      const r = await api(`/api/court/members/${m.user_id}/courts`, { method: "POST", body: formData(add) });
      location.hash = `court/mitglieder?id=${m.user_id}&court=${r.id}`;
    });
  });
  render(h("p", { class: "meta" }, h("a", { href: "#court/mitglieder" }, "← Court Member")),
    h("h1", {}, m.name), h("p", { class: "meta" }, `${m.email}${m.activated ? "" : " · Einladung offen"}`),
    h("div", { class: "row" }, h("button", { onclick: (e) => act(e.currentTarget, async () => courtInviteBox(linkOut, await api(`/api/court/members/${m.user_id}/invite`, { method: "POST" }), !!m.activated)) },
      m.activated ? "Link für neues Passwort senden" : "Einladung erneut senden"),
      m.email ? h("button", { onclick: () => openInMail(m.email, "", "") }, "E-Mail schreiben") : null),
    linkOut,
    h("div", { class: "card" }, h("h2", {}, "Kontaktdaten"), form),
    h("h2", {}, `Courts (${m.courts.length})`), ...courtCards,
    h("div", { class: "card" }, h("h3", {}, "Court anlegen"), add),
    data.owner ? h("button", { class: "danger", onclick: () => confirmByName(m.name, "Dieses Kundenkonto mit allen Courts, Dateien und Anfragen wird endgültig gelöscht.",
      (confirmation) => api(`/api/court/members/${m.user_id}/delete`, { method: "POST", body: { confirmation } })
        .then(() => { location.hash = "court/mitglieder"; }).catch((err) => toast(err.message))) }, "Court Member löschen") : null);
}
