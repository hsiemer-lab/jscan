import {bindDraft, translate, updateAvatar, monitorSession, setupNavigation} from './drafts.js';

const $ = id => document.getElementById(id);
const languages = {en: 'en-GB', de: 'de-DE', da: 'da-DK'};
let language = 'en';
let translations = {};
const staticText = [];
const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
while (walker.nextNode()) {
  const node = walker.currentNode;
  const source = node.nodeValue.trim();
  if (source) staticText.push([source, value => { node.nodeValue = node.nodeValue.replace(node.nodeValue.trim(), () => value); }]);
}
for (const element of document.querySelectorAll('[aria-label], [placeholder], [alt]')) {
  for (const attr of ['aria-label', 'placeholder', 'alt']) {
    if (element.hasAttribute(attr)) staticText.push([element.getAttribute(attr), value => element.setAttribute(attr, value)]);
  }
}

function t(source, values) {
  return translate(translations, language, source, values);
}

function savedLanguage() {
  try { return localStorage.getItem('hallenradar-language'); }
  catch { return null; }
}

function setLanguage(value) {
  language = Object.hasOwn(languages, value) ? value : 'en';
  document.documentElement.lang = language;
  try { localStorage.setItem('hallenradar-language', language); } catch {}
  for (const [source, update] of staticText) update(t(source));
  $('page-language').value = language;
  $('help-link').href = {de: 'hilfe.html', en: 'help.html', da: 'hjaelp.html'}[language];
  for (const form of ['register-form', 'language-form']) $(form).elements.language.value = language;
  for (const path of ['bericht.html', 'projekte.xlsx']) {
    const link = document.querySelector(`[href^="${path}"]`);
    link.href = path + '?lang=' + language;
  }
}

function locale() {
  return languages[language];
}

function dateLabel(value) {
  const date = new Date(value + 'T00:00:00');
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat(locale()).format(date);
}

function countryLabel(value) {
  return /^[A-Z]{2}$/.test(value) ? new Intl.DisplayNames([locale()], {type: 'region'}).of(value) : t(value);
}

const el = (tag, text, className) => {
  const element = document.createElement(tag);
  if (text) element.textContent = text;
  if (className) element.className = className;
  return element;
};
const statusNames = {
  sent: 'E-Mail gesendet', note: 'Notiz', rescheduled: 'Wiedervorlage geplant',
  replied: 'Antwort erhalten', closed: 'Abgeschlossen',
};
const fieldNames = {
  projekt_id: 'Projekt-ID', titel: 'Projekt', land: 'Land', ort: 'Ort', standort: 'Standort',
  phase: 'Phase', baustart: 'Baustart', boden: 'Sportboden', relevanz: 'Relevanz für Junckers',
  bauherr: 'Bauherr', kontakt: 'Kontakt', kontaktrolle: 'Funktion', email: 'E-Mail',
  telefon: 'Telefon', projektquelle: 'Projektquelle', kontaktquelle: 'Kontaktquelle',
  naechster_schritt: 'Nächster Schritt', zuletzt_geprueft: 'Zuletzt geprüft',
};
let records = new Map(), activeView = 'radar', selected = null, busy = false, isAdmin = false;
const chosen = new Set();

function today(days = 0) {
  const date = new Date();
  date.setDate(date.getDate() + days);
  return [date.getFullYear(), date.getMonth() + 1, date.getDate()]
    .map(part => String(part).padStart(2, '0')).join('-');
}

const workspaceNames = {dach: 'DACH', emea: 'EMEA & Afrika', southamerica: 'Südamerika'};
let workspace = 'dach';
let researchAvailable = false;

function workspaceUrl(path) {
  const url = new URL(path, location.origin);
  url.searchParams.set('workspace', workspace);
  return url.pathname + url.search;
}

function selectWorkspace(value) {
  try { sessionStorage.setItem('hallenradar-workspace', value); } catch {}
  workspace = value;
}

function rememberedWorkspace() {
  try { return sessionStorage.getItem('hallenradar-workspace') || 'dach'; }
  catch { return 'dach'; }
}

function configureWorkspace(account) {
  const picker = $('workspace-picker');
  picker.replaceChildren();
  const requested = new URLSearchParams(location.search).get('workspace') || rememberedWorkspace();
  const allowed = account?.workspaces || ['dach'];
  picker.hidden = allowed.length < 2;
  if (!allowed.length) return false;
  selectWorkspace(allowed.includes(requested) ? requested : allowed[0]);
  for (const value of allowed) {
    const option = el('option', t(workspaceNames[value]));
    option.value = value;
    picker.append(option);
  }
  picker.value = workspace;
  picker.onchange = () => {
    selectWorkspace(picker.value);
    const url = new URL(location.href);
    url.searchParams.set('workspace', workspace);
    location.assign(url);
  };
  for (const path of ['bericht.html', 'projekte.xlsx']) {
    document.querySelector(`[href^="${path}"]`).href = workspaceUrl(path + '?lang=' + language);
  }
  return true;
}

async function configureSearch() {
  const {groups} = await request('/api/search-options');
  const countries = $('search-countries');
  const names = new Intl.DisplayNames([locale()], {type: 'region'});
  for (const [group, codes] of Object.entries(groups)) {
    const section = workspace === 'dach' ? countries : el('details', '', 'search-group');
    if (section !== countries) {
      section.append(el('summary', t(group)));
      countries.append(section);
    }
    for (const code of [...codes].sort((a, b) => workspace === 'dach' ? 0 : names.of(a).localeCompare(names.of(b), language))) {
      const input = el('input');
      input.type = 'checkbox';
      input.name = 'country';
      input.value = code;
      input.checked = workspace === 'dach' && code === 'DE';
      const label = el('label');
      label.append(input, ' ' + names.of(code));
      section.append(label);
    }
  }
}

async function request(path, options = {}) {
  const response = await fetch(path.startsWith('/api/auth/') || path === '/api/session' ? path : workspaceUrl(path), {
    ...options, headers: options.body ? {'Content-Type': 'application/json'} : {}, cache: 'no-store',
  });
  if (response.redirected && new URL(response.url).origin !== location.origin) {
    throw new Error(t('Bitte lade die Seite neu und melde dich mit dem Junckers-Konto an.'));
  }
  const result = await response.json();
  if (!response.ok) throw new Error(t(result.error || '') || t('Die Anfrage ist fehlgeschlagen.'));
  return result;
}

let translationState = '', translationTimer, translationChanged = false;

async function refresh() {
  const page = await request('/api/records?lang=' + language);
  const previous = translationState;
  translationState = page.translation || '';
  const notice = $('content-language-status');
  notice.hidden = !translationState;
  notice.textContent = translationState === 'pending'
    ? t('Projekttexte werden übersetzt …')
    : t('Einige Texte erscheinen im Original. Die Übersetzung ist derzeit nicht verfügbar.');
  if (previous === 'pending' && !translationState) translationChanged = true;
  records = new Map(page.value.map(item => [
    item.fields.Title, {...JSON.parse(item.fields.Payload), sequence: Number(item.id)},
  ]));
}

async function add(record) {
  await request('/api/records', {method: 'POST', body: JSON.stringify(record)});
}

function getProjects(kind) {
  const result = new Map();
  for (const item of records.values()) {
    if (item.type !== kind) continue;
    const previous = result.get(item.projectId);
    const date = item.project.zuletzt_geprueft || '';
    const previousDate = previous?.project.zuletzt_geprueft || '';
    if (!previous || date > previousDate || (date === previousDate && item.sequence > previous.sequence)) {
      result.set(item.projectId, item);
    }
  }
  return result;
}

function activities(id) {
  return [...records.values()].filter(item => item.type === 'activity' && item.projectId === id)
    .sort((a, b) => Date.parse(b.recorded) - Date.parse(a.recorded) || b.sequence - a.sequence);
}

function crmStatus(id) {
  return activities(id).find(item => item.kind !== 'note');
}

function followup(event) {
  return event && ['sent', 'rescheduled'].includes(event.kind) ? event.detail : '';
}

async function dismissProject(id) {
  if (!confirm(t('Dieses Projekt dauerhaft für den gesamten Suchbereich ausblenden?'))) return;
  await act(async () => { await add({type:'dismissed',projectId:id}); chosen.delete(id); selected=null;
    $('detail').hidden=true; $('workspace').hidden=false; });
}
function linkedinProject(id) {
  const link=el('a',t('Check on LinkedIn'),'button');
  link.href='/linkedin.html?view=connections&project='+encodeURIComponent(id);
  return link;
}
function renderList() {
  const list = $('projects');
  list.replaceChildren();
  list.classList.toggle('crm-list', activeView === 'crm');
  $('crm-tab').setAttribute('aria-pressed', !$('radar-content').hidden && activeView === 'crm');
  $('radar-tab').setAttribute('aria-pressed', !$('radar-content').hidden && activeView === 'radar');
  const radar = getProjects('radar');
  const leads = getProjects('lead');
  const showAll = isAdmin && $('crm-all').checked;
  const assignments = new Map([...records.values()].filter(record => record.type === 'assignment')
    .map(record => [record.projectId, record]));
  $('crm-filter').hidden = activeView !== 'crm' || !isAdmin;
  $('crm-reset-all').hidden = activeView !== 'crm' || !isAdmin || !leads.size;
  const mine = new Map([...leads].filter(([, lead]) => lead.editable !== false));
  const projects = activeView === 'radar' ? radar : (showAll ? leads : mine);
  const search = $('search').value.trim().toLocaleLowerCase(language);
  const statuses = new Map([...leads.keys()].map(id => [id, crmStatus(id)]));
  const deadlines = new Map([...statuses].map(([id, event]) => [
    id, followup(event),
  ]));
  const pending = [...mine.keys()].map(id => deadlines.get(id)).filter(due => due && due <= today());
  $('radar-count').textContent = radar.size;
  $('crm-count').textContent = mine.size;
  $('due-count').textContent = pending.length;
  for (const id of [...leads.keys(), ...assignments.keys()]) chosen.delete(id);
  $('selection-bar').hidden = activeView !== 'radar' || !chosen.size;
  $('import-selected').textContent = t('{count} ausgewählte Projekte ins CRM übernehmen', {count: chosen.size});
  const entries = [...projects.keys()].map(id => ({ id, project: (radar.get(id) || leads.get(id)).project, due: deadlines.get(id) || '' }));
  entries.sort((a, b) => (a.due || '9999').localeCompare(b.due || '9999') || (a.project.titel || '').localeCompare(b.project.titel || '', language));
  for (const {id, project, due} of entries) {
    const name = project.titel || id;
    if (![name, project.ort, project.kontakt].join(' ').toLocaleLowerCase(language).includes(search)) continue;
    const open = () => { selected = id; renderDetail(); };
    const lead = leads.get(id) || assignments.get(id);
    if (activeView === 'crm') {
      const wrapper=el('article','','crm-project');
      wrapper.append(renderCrmRow(project, name, lead, statuses.get(id), due, open),linkedinProject(id));
      list.append(wrapper);
      continue;
    }
    const card = el('button', '', 'card');
    card.append(el('strong', name), el('small', [project.ort, lead?.ownerCode && t('In Bearbeitung: {owner}', {owner: lead.ownerCode}), due && t('Wiedervorlage') + ' ' + dateLabel(due)].filter(Boolean).join(' · '),
      due && due <= today() ? 'due' : ''));
    card.addEventListener('click', open);
    if (!lead) {
      const wrapper = el('div', '', 'project-select');
      const check = el('input');
      check.type = 'checkbox';
      check.checked = chosen.has(id);
      check.setAttribute('aria-label', t('{name} auswählen', {name}));
      check.addEventListener('change', () => {
        if (check.checked) chosen.add(id);
        else chosen.delete(id);
        $('selection-bar').hidden = !chosen.size;
        $('import-selected').textContent = t('{count} ausgewählte Projekte ins CRM übernehmen', {count: chosen.size});
      });
      wrapper.append(card, check, control(t('Uninteressant'), () => dismissProject(id)));
      list.append(wrapper);
    } else {
      const wrapper=el('article','','project-select');
      wrapper.append(card);
      if (isAdmin || lead.editable !== false && lead.type !== 'assignment') wrapper.append(control(t('Uninteressant'), () => dismissProject(id)));
      list.append(wrapper);
    }
  }
  if (!list.childElementCount) list.append(el('p', search ? t('Keine passenden Projekte.') : t('Hier sind noch keine Projekte.')));
}

function renderCrmRow(project, name, lead, event, due, open) {
  const row = control('', open);
  row.className = 'crm-row';
  const identity = el('span', '', 'crm-identity');
  identity.append(el('strong', name), el('small', [project.ort, t(project.phase)].filter(Boolean).join(' · ')));
  if (lead.ownerCode) identity.append(el('small', t('In Bearbeitung: {owner}', {owner: lead.ownerCode})));
  const contact = el('span', '', 'crm-row-field');
  contact.append(el('small', t('Kontakt')), el('span', project.kontakt || project.email || t('Kontakt offen')));
  const status = el('span', '', 'crm-row-field');
  status.append(el('small', t('CRM-Status')),
    el('strong', event ? t(statusNames[event.kind]) : t('Neu im CRM'), 'crm-status'));
  const recorded = Date.parse(event?.recorded);
  if (Number.isFinite(recorded)) {
    status.append(el('small', new Intl.DateTimeFormat(locale(), {dateStyle: 'medium'}).format(recorded)));
  }
  const deadline = el('span', '', 'crm-row-field');
  deadline.append(el('small', t('Wiedervorlage')),
    el('span', due ? dateLabel(due) : '–', due && due <= today() ? 'due' : ''));
  row.append(identity, contact, status, deadline);
  return row;
}

let personalizedDrafts = false;

function draft(project, follow, id) {
  const address = project.email;
  if (typeof address !== 'string' || !/^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}$/.test(address) ||
      !webLink(project.kontaktquelle)) return null;
  const link = el('a', follow ? t('Nachfassen entwerfen') : t('Erstkontakt entwerfen'), 'button');
  bindDraft(link, project, follow, id, language, translations, personalizedDrafts);
  return link;
}

function webLink(value) {
  try { const url = new URL(value); return /^https?:$/.test(url.protocol) ? url.href : ''; }
  catch { return ''; }
}

function control(label, action, primary = false) {
  const button = el('button', label, primary ? 'primary' : '');
  button.type = 'button';
  button.addEventListener('click', action);
  return button;
}

function renderDetail() {
  const radar = getProjects('radar').get(selected);
  const lead = getProjects('lead').get(selected);
  const assignment = records.get('assignment:' + selected);
  const item = radar || lead;
  if (!item) return;
  const id = selected;
  const project = item.project;
  $('workspace').hidden = true;
  $('detail').hidden = false;
  const panel = $('project');
  panel.replaceChildren(el('h1', project.titel || id));
  if (assignment) {
    panel.append(el('p', t('In Bearbeitung: {owner}', {owner: assignment.ownerCode})));
  } else if (!lead) {
    panel.append(control(t('Ins CRM übernehmen'), () => act(async () => {
      await refresh();
      if (!getProjects('lead').has(id) && !records.has('assignment:' + id)) {
        await add({type: 'lead', projectId: id});
      }
    }), true));
  } else {
    const due = followup(crmStatus(id));
    if (due) panel.append(el('p', t('Wiedervorlage') + ' ' + dateLabel(due), due <= today() ? 'due' : ''));
    if (lead.ownerCode) panel.append(el('p', t('In Bearbeitung: {owner}', {owner: lead.ownerCode})));
    if (isAdmin) panel.append(control(t('Projekt wieder freigeben'), () => resetCrm(id)));
    if (lead.editable === false) panel.append(el('p', t('Dieses CRM-Projekt ist nur zur Ansicht verfügbar.')));
    if (lead.editable !== false) {
      const actions = el('div', '', 'actions');
      for (const link of [draft(project, false, id), draft(project, true, id)]) if (link) actions.append(link);
      actions.append(control(t('E-Mail gesendet'), () => saveEvent(id, 'sent', today(7)), true),
        control(t('Antwort erhalten'), () => saveEvent(id, 'replied')),
        control(t('Abgeschlossen'), () => saveEvent(id, 'closed')));
      panel.append(actions);
      const date = el('input');
      date.type = 'date'; date.min = today(); date.value = due >= today() ? due : today(7);
      const followupLabel = el('label', t('Wiedervorlage'));
      followupLabel.append(' ', date);
      panel.append(followupLabel, ' ', control(t('Termin setzen'), () => {
        if (date.value >= today()) saveEvent(id, 'rescheduled', date.value);
        else $('message').textContent = t('Bitte ein Datum ab heute wählen.');
      }));
      const note = el('textarea');
      note.rows = 2; note.maxLength = 20000;
      note.setAttribute('aria-label', t('Notiz'));
      const form = el('form');
      form.append(note, control(t('Notiz speichern'), () => {
        if (note.value.trim()) return saveEvent(id, 'note', note.value.trim());
      }));
      panel.append(form);
    }
    panel.append(el('h2', t('Kontaktverlauf')));
    for (const event of activities(id)) {
      const stamp = new Intl.DateTimeFormat(locale(), { dateStyle: 'short', timeStyle: 'short' }).format(new Date(event.recorded));
      panel.append(el('p', [stamp, t(statusNames[event.kind] || event.kind), ['sent', 'rescheduled'].includes(event.kind) ? dateLabel(event.detail) : event.detail].filter(Boolean).join(' · '), 'card'));
    }
  }
  if (lead || assignment) panel.append(linkedinProject(id));
  if (radar && (!lead || lead.editable !== false) && !assignment) panel.append(control(t('Uninteressant'), () => dismissProject(id)));
  const updates=[...records.values()].filter(item=>item.type==='project-update' && item.projectId===id)
    .sort((a,b)=>b.recorded.localeCompare(a.recorded));
  if (updates.length) panel.append(el('h2',t('Projekt-History')));
  for (const update of updates) {
    const block=el('details','','card');
    block.append(el('summary',new Date(update.recorded).toLocaleString(language)+' · '+t('Recherche aktualisiert')));
    for (const [key,value] of Object.entries(update.changes)) block.append(el('p',t(fieldNames[key] || key)+': '+String(value.before || '–')+' → '+String(value.after || '–')));
    panel.append(block);
  }
  panel.append(el('h2', t('Projekt und Quellen')));
  const fields = el('dl');
  for (const [key, value] of Object.entries(project)) {
    if (!value) continue;
    const description = el('dd');
    const link = key.endsWith('quelle') && webLink(value);
    if (link) {
      const anchor = el('a', value); anchor.href = link; anchor.target = '_blank'; anchor.rel = 'noopener noreferrer';
      description.append(anchor);
    } else {
      description.textContent = key === 'phase' ? t(value) : key === 'land' ? countryLabel(value) : typeof value === 'string' ? value : JSON.stringify(value);
    }
    fields.append(el('dt', t(fieldNames[key] || key)), description);
  }
  panel.append(fields);
}

function saveEvent(projectId, kind, detail = '') {
  if (busy) return;
  const eventId = crypto.randomUUID();
  return act(() => add({
    type: 'activity', projectId, eventId, kind, detail,
  }));
}

function resetCrm(projectId) {
  const prompt = projectId
    ? 'Dieses Projekt wieder freigeben? CRM-Status, Wiedervorlagen und Notizen zu diesem Projekt werden gelöscht.'
    : 'Gesamtes CRM zurücksetzen? Alle Projekte werden wieder frei. CRM-Status, Wiedervorlagen und Notizen werden gelöscht.';
  if (!window.confirm(t(prompt))) return;
  const body = projectId ? {scope: 'project', projectId} : {scope: 'all'};
  return act(async () => {
    await request('/api/crm/reset', {method: 'POST', body: JSON.stringify(body)});
    if (projectId) $('back').click();
  });
}

async function act(action, silent = false) {
  if (busy) return;
  busy = true;
  if (action) $('message').textContent = t('Wird gespeichert …');
  try {
    if (action) await action();
    await refresh();
    $('message').textContent = '';
    // Keep an open form intact during background refresh.
    renderList();
    const panel = $('project');
    if (selected && (!silent || (translationChanged && !panel.contains(document.activeElement)
      && !panel.querySelector('textarea')?.value))) renderDetail();
    translationChanged = false;
  } catch (error) {
    $('message').textContent = error.message;
  } finally {
    busy = false;
    clearTimeout(translationTimer);
    if (translationState === 'pending') translationTimer = setTimeout(() => act(null, true), 4000);
  }
}

let researchTimer, lastSearchResult, occupiedCountries = new Set();

function updateSearchButton() {
  const selected = new FormData($('research')).getAll('country');
  $('research-start').disabled = !researchAvailable || !selected.length ||
    selected.some(country => occupiedCountries.has(country));
}

async function pollResearch() {
  clearTimeout(researchTimer);
  researchTimer = undefined;
  try {
    const job = await request('/api/research');
    occupiedCountries = new Set(job.countries || []);
    const messages = job.jobs?.map(entry => entry.message + ' · ' + entry.countries.map(code => countryLabel(code)).join(', ')) ||
      [job.message || ''];
    $('research-status').textContent = messages.map(message => message.split(' · ').map(part => {
      const contacts = part.match(/^Ansprechpartner (\d+)–(\d+) von (\d+)$/);
      return contacts ? t('Ansprechpartner {start}–{end} von {total}', {
        start: contacts[1], end: contacts[2], total: contacts[3],
      }) : /^[A-Z]{2}$/.test(part) ? countryLabel(part) : t(part);
    }).join(' · ')).join(' / ');
    updateSearchButton();
    if (job.state === 'running') researchTimer = setTimeout(pollResearch, 1500);
    if (job.id && job.id !== lastSearchResult) {
      lastSearchResult = job.id;
      await act(null, true);
    }
  } catch (error) {
    $('research-status').textContent = error.message;
    updateSearchButton();
  }
}

async function startResearch(event) {
  event.preventDefault();
  $('research-start').disabled = true;
  const values = new FormData(event.currentTarget);
  const countries = values.getAll('country');
  try {
    await request('/api/research', {
      method: 'POST', body: JSON.stringify({countries, mode: 'deep'}),
    });
    await pollResearch();
  } catch (error) {
    $('research-status').textContent = error.message;
    updateSearchButton();
  }
}

function authPost(action, body = {}) {
  return request('/api/auth/' + action, {method: 'POST', body: JSON.stringify(body)});
}

function formAction(id, message, action) {
  $(id).onsubmit = async event => {
    event.preventDefault();
    const button = event.submitter || $(id).querySelector('button');
    if (button.disabled) return;
    button.disabled = true;
    $(message).textContent = '';
    try {
      await action(Object.fromEntries(new FormData(event.currentTarget)));
    } catch (error) {
      $(message).textContent = error.message;
    } finally {
      button.disabled = false;
    }
  };
}

function decodeCredential(value) {
  return Uint8Array.from(atob(value.replace(/-/g, '+').replace(/_/g, '/')), char => char.charCodeAt(0));
}

function encodeCredential(bytes) {
  return btoa(String.fromCharCode(...new Uint8Array(bytes))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

async function usePasskey(action, password = '') {
  const registering = action === 'register';
  const options = await authPost('passkey/' + action + '-options', {password});
  const parse = registering ? PublicKeyCredential.parseCreationOptionsFromJSON : PublicKeyCredential.parseRequestOptionsFromJSON;
  let publicKey;
  if (parse) publicKey = parse.call(PublicKeyCredential, options);
  else {
    publicKey = {...options, challenge: decodeCredential(options.challenge)};
    if (registering) publicKey.user = {...options.user, id: decodeCredential(options.user.id)};
    const list = registering ? 'excludeCredentials' : 'allowCredentials';
    if (options[list]) publicKey[list] = options[list].map(key => ({...key, id: decodeCredential(key.id)}));
  }
  let credential;
  try { credential = registering ? await navigator.credentials.create({publicKey}) : await navigator.credentials.get({publicKey}); }
  catch { throw new Error(t('Der Passkey konnte nicht bestätigt werden.')); }
  if (!credential) throw new Error(t('Der Passkey konnte nicht bestätigt werden.'));
  const response = credential.response;
  const payload = credential.toJSON ? credential.toJSON() : {
    id: credential.id, rawId: encodeCredential(credential.rawId), type: credential.type,
    clientExtensionResults: credential.getClientExtensionResults(),
    response: Object.fromEntries(['clientDataJSON', 'attestationObject', 'authenticatorData', 'signature', 'userHandle']
      .filter(field => response[field]).map(field => [field, encodeCredential(response[field])])),
  };
  return authPost('passkey/' + action, {credential: payload});
}

let authMethods;

function verificationMethods(methods) {
  authMethods = methods;
  $('verify-passkey').hidden = !(methods?.passkey && window.PublicKeyCredential);
  const text = methods?.totp ? 'Authenticator- oder Wiederherstellungscode' : 'Wiederherstellungscode';
  const label = $('verify-code-label');
  label.firstChild.nodeValue = t(text) + ' ';
  $('verify-passkey').onclick = async event => {
    const button = event.currentTarget;
    button.disabled = true;
    try { await usePasskey('verify'); location.reload(); }
    catch (error) { $('auth-message').textContent = error.message; }
    finally { button.disabled = false; }
  };
}

function showRecovery(codes) {
  if (!codes?.length) return;
  $('recovery-codes').textContent = codes.join('\n');
  $('recovery').hidden = false;
}

function authScreen(challenge, resetToken = '', methods = {}) {
  verificationMethods(methods);
  let portal = new URLSearchParams(location.search).get('portal') === 'court' ? 'court' : 'jscan';
  function choosePortal(value) {
    portal = value;
    document.title = portal === 'court' ? 'COURT MEMBER' : 'JSCAN';
    document.querySelector('link[rel=manifest]').href = portal === 'court' ? '/court.webmanifest' : '/manifest.webmanifest';
    document.querySelector('meta[name=apple-mobile-web-app-title]').content = document.title;
    const url = new URL(location.href);
    url.searchParams.set('portal', portal);
    history.replaceState(null, '', url);
    $('login-jscan').setAttribute('aria-pressed', String(portal === 'jscan'));
    $('login-court').setAttribute('aria-pressed', String(portal === 'court'));
    $(portal === 'court' ? 'court-login-block' : 'jscan-login-block').append($('auth-controls'));
    $('auth-panel').dataset.portal = portal;
    $('login-workspace').hidden = portal === 'court';
    $('show-register').hidden = portal === 'court';
    $('court-invite-hint').hidden = portal !== 'court';
    switchAuth('login');
  }
  $('login-jscan').onclick = () => choosePortal('jscan');
  $('login-court').onclick = () => choosePortal('court');
  $('message').textContent = '';
  $('auth-panel').hidden = false;
  function switchAuth(mode) {
    $('auth-tabs').hidden = mode === 'verify' || mode === 'reset';
    $('login-jscan').hidden = $('login-court').hidden = mode === 'verify' || mode === 'reset';
    for (const name of ['login', 'register', 'verify', 'forgot', 'reset']) $(name + '-form').hidden = mode !== name;
    $('show-login').setAttribute('aria-pressed', mode === 'login');
    $('show-register').setAttribute('aria-pressed', mode === 'register');
    $('auth-message').textContent = '';
  }
  $('show-login').onclick = () => switchAuth('login');
  $('show-register').onclick = () => switchAuth('register');
  $('show-forgot').onclick = () => {
    $('forgot-form').elements.email.value = $('login-form').elements.email.value;
    switchAuth('forgot');
  };
  $('cancel-verify').onclick = async () => {
    try { await authPost('logout'); switchAuth('login'); }
    catch (error) { $('auth-message').textContent = error.message; }
  };
  formAction('login-form', 'auth-message', async values => {
    const session = await authPost('login', {...values, portal});
    selectWorkspace(values.workspace);
    const url = new URL(location.href);
    url.searchParams.set('workspace', workspace);
    history.replaceState(null, '', url);
    $('login-form').reset();
    if (session.challenge) {
      const pending = await request('/api/session');
      setLanguage(pending.language || language);
      verificationMethods(pending);
      switchAuth('verify');
    }
    else location.reload();
  });
  formAction('register-form', 'auth-message', async values => {
    await authPost('register', values);
    $('register-form').reset();
    $('register-form').elements.language.value = language;
    switchAuth('login');
    $('auth-message').textContent = t('Registrierung erfasst. Sobald Harm dein Konto freigegeben hat, kannst du dich anmelden.');
  });
  formAction('verify-form', 'auth-message', async values => {
    await authPost('verify', values);
    location.reload();
  });
  formAction('forgot-form', 'auth-message', async values => {
    await authPost('password/request', values);
    $('forgot-form').reset();
    $('auth-message').textContent = t('Wenn die Adresse zu einem freigegebenen Konto gehört, erhältst du einen Link per E-Mail.');
  });
  formAction('reset-form', 'auth-message', async values => {
    if (values.password !== values.confirmation) throw new Error(t('Die Passwörter stimmen nicht überein.'));
    await authPost('password/reset', {token: resetToken, password: values.password});
    $('reset-form').reset();
    switchAuth('login');
    $('auth-message').textContent = t('Dein neues Passwort ist gespeichert. Du kannst dich jetzt anmelden.');
  });
  choosePortal(portal);
  switchAuth(resetToken ? 'reset' : challenge ? 'verify' : 'login');
}

async function loadMembers() {
  try {
    const {members, mailConfigured} = await request('/api/auth/members');
    const list = $('members');
    list.replaceChildren();
    $('mail-status').textContent = mailConfigured ? '' : t('Für Benachrichtigungen fehlt die SMTP-Einrichtung auf dem Server.');
    const names = {pending: t('Wartet auf Freigabe'), approved: t('Freigegeben'), blocked: t('Gesperrt'), rejected: t('Abgelehnt')};
    const query = new URLSearchParams(location.search);
    const requested = query.get('member');
    const decision = query.get('decision');
    let highlighted;
    for (const member of members) {
      const row = el('article', '', 'member');
      row.append(el('strong', member.name), el('p', member.email + ' · ' + names[member.status]));
      const environments = el('fieldset');
      environments.append(el('legend', t('Freigegebene Umgebungen')));
      const access = [];
      for (const [value, name] of Object.entries(workspaceNames)) {
        const check = el('input');
        check.type = 'checkbox';
        check.value = value;
        check.checked = member.workspaces.includes(value);
        const label = el('label');
        label.append(check, ' ' + t(name));
        environments.append(label);
        access.push(check);
      }
      const saveAccess = async () => {
        await authPost('workspaces', {id: member.id, workspaces: access.filter(check => check.checked).map(check => check.value)});
      };
      const save = control(t('Zugriff speichern'), async () => {
        save.disabled = true;
        try {
          await saveAccess();
          $('admin-message').textContent = t('Zugriff gespeichert.');
        } catch (error) {
          $('admin-message').textContent = error.message;
        } finally { save.disabled = false; }
      });
      environments.append(save);
      row.append(environments);
      const actions = el('div', '', 'actions');
      const options = member.status === 'pending' ? [['approved', t('Freigeben')], ['rejected', t('Ablehnen')]]
        : member.status === 'approved' ? [['blocked', t('Sperren')]] : [['approved', t('Freigeben')]];
      for (const [status, label] of options) {
        const button = control(label, async () => {
          for (const option of actions.children) option.disabled = true;
          try {
            if (status === 'approved') await saveAccess();
            await authPost('members', {id: member.id, status, pendingOnly: member.status === 'pending'});
            if (requested === String(member.id)) history.replaceState(null, '', location.pathname);
            await loadMembers();
            if (status === 'approved' && mailConfigured) $('admin-message').textContent = t('Konto freigegeben. Die Bestätigungsmail steht zum Versand bereit.');
          } catch (error) {
            $('admin-message').textContent = error.message;
            for (const option of actions.children) option.disabled = false;
          }
        }, status === 'approved');
        actions.append(button);
        if (requested === String(member.id) && member.status === 'pending' && status === decision) {
          highlighted = {row, button};
        }
      }
      if (member.status === 'approved' && mailConfigured) {
        const reset = control(t('Passwort-Link senden'), async () => {
          reset.disabled = true;
          try {
            await authPost('members/password', {id: member.id});
            $('admin-message').textContent = t('Die Passwort-Mail steht zum Versand bereit.');
          } catch (error) {
            $('admin-message').textContent = error.message;
          } finally {
            reset.disabled = false;
          }
        });
        actions.append(reset);
      }
      const remove = control(t('Konto löschen'), async () => {
        if (!window.confirm(t('Das Konto von {name} ({email}) endgültig löschen?', member))) return;
        remove.disabled = true;
        try {
          await authPost('members/delete', {id: member.id});
          if (requested === String(member.id)) history.replaceState(null, '', location.pathname);
          await loadMembers();
          $('admin-message').textContent = t('Konto gelöscht.');
        } catch (error) {
          $('admin-message').textContent = error.message;
          remove.disabled = false;
        }
      });
      actions.append(remove);
      row.append(actions);
      list.append(row);
    }
    if (!members.length) list.append(el('p', t('Es liegen noch keine Registrierungen vor.')));
    $('admin-message').textContent = requested && !highlighted ? t('Diese Registrierung wurde bereits bearbeitet oder ist nicht verfügbar.') : '';
    if (highlighted) {
      highlighted.row.classList.add('requested-member');
      highlighted.button.focus();
      highlighted.row.scrollIntoView({block: 'center'});
    }
  } catch (error) {
    $('admin-message').textContent = error.message;
  }
}

function accountControls(account) {
  $('account-actions').hidden = false;
  formAction('language-form', 'account-message', async values => {
    await authPost('language', values);
    setLanguage(values.language);
    location.reload();
  });
  $('account-name').textContent = account.name;
  $('passkey-start').hidden = !window.PublicKeyCredential;
  $('passkey-status').textContent = account.passkey ? t('Aktiv') : '';
  formAction('passkey-start', 'account-message', async values => {
    const {codes} = await usePasskey('register', values.password);
    $('passkey-start').reset();
    $('passkey-status').textContent = t('Aktiv');
    $('account-message').textContent = t('Passkey eingerichtet.');
    showRecovery(codes);
  });
  const setup = $('totp-confirm').elements.setup;
  function updateSetup() {
    const manual = setup.value === 'manual';
    $('totp-qr').hidden = manual;
    $('totp-manual').hidden = !manual;
  }
  for (const option of setup) option.onchange = updateSetup;
  $('totp-status').textContent = account.totp ? t('Aktiv') : t('Optionaler Schutz für dein Konto');
  $('totp-start').hidden = account.totp;
  $('account-open').onclick = () => {
    selected = null;
    $('account-open').setAttribute('aria-pressed', 'true');
    $('radar-tab').setAttribute('aria-pressed', 'false');
    $('crm-tab').setAttribute('aria-pressed', 'false');
    $('radar-content').hidden = true;
    $('message').hidden = true;
    $('account-panel').hidden = false;
    $('admin-panel').hidden = !account.admin;
    $('page-heading').textContent = t('Mein Konto');
    $('page-heading').focus();
    if (account.admin) loadMembers();
  };
  $('members-refresh').onclick = loadMembers;
  if (account.admin) {
    $('research-key-status').textContent = account.research ? t('Ein Schlüssel ist hinterlegt.') : t('Noch kein Schlüssel hinterlegt.');
    formAction('research-key-form', 'research-key-message', async values => {
      await authPost('research-key', values);
      $('research-key-form').reset();
      researchAvailable = true;
      $('research-key-status').textContent = t('Ein Schlüssel ist hinterlegt.');
      $('research-key-message').textContent = t('Schlüssel gespeichert. Du kannst jetzt eine Recherche starten.');
      await pollResearch();
    });
    if (new URLSearchParams(location.search).has('member')) $('account-open').click();
  }
  $('sign-out').onclick = async () => {
    try { await authPost('logout'); location.reload(); }
    catch (error) { $('message').textContent = error.message; }
  };
  formAction('totp-start', 'account-message', async values => {
    const {secret} = await authPost('totp/start', values);
    $('totp-start').reset();
    $('totp-start').hidden = true;
    $('totp-confirm').hidden = false;
    $('totp-secret').textContent = secret;
    $('totp-qr').src = '/api/auth/totp/qr?' + Date.now();
    updateSetup();
  });
  formAction('totp-confirm', 'account-message', async values => {
    const {codes} = await authPost('totp/confirm', values);
    $('totp-confirm').reset();
    $('totp-confirm').hidden = true;
    $('totp-qr').removeAttribute('src');
    $('totp-secret').textContent = '';
    $('totp-status').textContent = t('Aktiv');
    showRecovery(codes);
  });
}

async function main() {
  try {
    const response = await fetch('translations.json');
    if (response.ok) translations = await response.json();
  } catch {
    // Keep sign-in available in German if the translation catalog cannot load.
  }
  setLanguage(new URLSearchParams(location.search).get('lang') || savedLanguage());
  $('page-language').onchange = event => {
    setLanguage(event.target.value);
    $('auth-message').textContent = '';
    if (authMethods) verificationMethods(authMethods);
  };
  $('register-form').elements.language.onchange = event => setLanguage(event.target.value);
  const resetToken = new URLSearchParams(location.hash.slice(1)).get('reset');
  if (resetToken) {
    history.replaceState(null, '', location.pathname + location.search);
    $('page-language').hidden = false;
    return authScreen(false, resetToken);
  }
  const session = await request('/api/session');
  if (session.loginRequired) {
    if (session.language) setLanguage(session.language);
    $('page-language').hidden = false;
    return authScreen(session.challenge, '', session);
  }
  if (session.account?.courtMember) { location.replace('/court.html'); return; }
  $('court-link').hidden = !session.account?.courtManager;
  if (session.account) setLanguage(session.account.language);
  updateAvatar(session.account?.linkedinPhoto);
  monitorSession(session.account);
  personalizedDrafts = Boolean(session.account?.personalizedDrafts);
  isAdmin = Boolean(session.account?.admin);
  $('linkedin-link').hidden = !session.account?.workspaces?.length;
  if (session.account) accountControls({...session.account, research: session.research});
  if (!configureWorkspace(session.account)) {
    $('message').textContent = t('Für diese Umgebung fehlt die Freigabe. Bitte wende dich an Harm.');
    return;
  }
  await configureSearch();
  researchAvailable = session.research;
  const requestedView = new URLSearchParams(location.search).get('view');
  if (requestedView === 'crm') activeView = 'crm';
  $('radar-shell').classList.add('radar-ready');
  setupNavigation(language);
  $('radar-rail').hidden = $('radar-navigation').hidden = false;
  $('workspace').hidden = false;
  $('dashboard').hidden = false;
  $('demo').hidden = !session.demo;
  $('research-start').disabled = !session.research;
  if (!session.research) $('research-status').textContent = session.demo
    ? t('Vorschau mit Beispieldaten. Die Online-Recherche ist hier deaktiviert.')
    : t('Für die Online-Recherche fehlt der serverseitige API-Schlüssel.');
  $('research').onsubmit = startResearch;
  $('research').onchange = updateSearchButton;
  updateSearchButton();
  $('refresh').onclick = () => {
    if ($('radar-content').hidden) showOverview('radar');
    return act();
  };
  $('import-selected').onclick = () => act(() => add({type: 'lead-batch', projectIds: [...chosen]}));
  $('clear-selection').onclick = () => { chosen.clear(); renderList(); };
  $('search').oninput = renderList;
  $('crm-all').onchange = renderList;
  $('crm-reset-all').onclick = () => resetCrm();
  $('back').onclick = () => {
    selected = null; $('detail').hidden = true; $('workspace').hidden = false; renderList();
  };
  function showOverview(view) {
    activeView = view;
    selected = null;
    $('account-panel').hidden = $('admin-panel').hidden = true;
    $('account-open').setAttribute('aria-pressed', 'false');
    $('radar-content').hidden = $('message').hidden = false;
    $('detail').hidden = true;
    $('workspace').hidden = false;
    $('page-heading').textContent = view === 'crm' ? 'CRM' : 'JSCAN';
    renderList();
    $('page-heading').focus();
  }
  for (const view of ['crm', 'radar']) {
    $(view + '-tab').onclick = () => showOverview(view);
  }
  await act();
  if (requestedView === 'account') $('account-open').click();
  if (session.research) await pollResearch();
  setInterval(() => { if (!researchTimer && researchAvailable) pollResearch(); }, 5000);
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible' && !selected) act(null, true);
  });
  setInterval(() => {
    if (document.visibilityState === 'visible' && !selected) act(null, true);
  }, 60000);
}
main().catch(error => { $('message').textContent = error.message; });
