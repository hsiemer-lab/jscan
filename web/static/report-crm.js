import {translate} from './drafts.js';

const form = document.getElementById('report-crm');
const status = document.getElementById('report-crm-status');
const button = form.querySelector('button');
const language = document.documentElement.lang;
const checks = [...form.elements].filter(field => field.name === 'project');
let translations = {};
let saving = false;
const t = (source, values) => translate(translations, language, source, values);

function updateButton() {
  const count = checks.filter(check => check.isConnected && check.checked).length;
  button.disabled = saving || count === 0;
  button.textContent = count
    ? t('{count} ausgewählte Projekte ins CRM übernehmen', {count})
    : t('Auswahl ins CRM übernehmen');
}

async function setup() {

  try {
    const response = await fetch('translations.json');
    if (response.ok) translations = await response.json();
  } catch {
    // The report and its default CRM labels remain available.
  }
  for (const dismiss of document.querySelectorAll('[data-dismiss-project]')) {
    dismiss.onclick=async () => {
      if (saving || !confirm(t('Dieses Projekt dauerhaft für den gesamten Suchbereich ausblenden?'))) return;
      dismiss.disabled=true;
      try {
        const response=await fetch('/api/records?workspace='+encodeURIComponent(form.dataset.workspace),{
          method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({type:'dismissed',projectId:dismiss.dataset.dismissProject})});
        const result=await response.json();
        if (!response.ok) throw new Error(t(result.error || 'Die Anfrage ist fehlgeschlagen.'));
        dismiss.closest('tr').remove(); updateButton();
      } catch(error) { status.textContent=error.message; dismiss.disabled=false; }
    };
  }
  form.hidden = false;
  for (const check of checks) {
    check.disabled = false;
    check.addEventListener('change', updateButton);
  }
  updateButton();

  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (saving) return;
    const selected = checks.filter(check => check.isConnected && check.checked);
    if (!selected.length) return;
    saving = true;
    status.textContent = t('Wird gespeichert …');
    for (const check of checks) check.disabled = true;
    updateButton();
    let count = 0;
    try {
      for (let offset = 0; offset < selected.length; offset += 50) {
        const batch = selected.slice(offset, offset + 50);
        const response = await fetch('/api/records?workspace=' + encodeURIComponent(form.dataset.workspace), {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({type: 'lead-batch', projectIds: batch.map(check => check.value)}),
        });
        const result = await response.json().catch(() => ({}));
        if (!response.ok || !result.saved) throw new Error(t(result.error || 'Die Anfrage ist fehlgeschlagen.'));
        for (const check of batch) check.closest('td').textContent =
          [t('Im CRM'), result.ownerCode].filter(Boolean).join(' · ');
        count += batch.length;
      }
      status.textContent = count === 1
        ? t('Projekt ins CRM übernommen.')
        : t('{count} Projekte im CRM übernommen.', {count});
    } catch (error) {
      status.textContent = error.message;
    } finally {
      saving = false;
      for (const check of checks) check.disabled = false;
      updateButton();
    }
  });
}

setup();
