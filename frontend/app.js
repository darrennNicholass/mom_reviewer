import { demoReport } from './demo.js';

const $ = id => document.getElementById(id);
let selectedFile = null;
let maxUploadBytes = 10 * 1024 * 1024;
let demoResult = false;
let currentView = 'access';
let memberAttempt = 0;

function showView(name) {
  document.querySelectorAll('.view').forEach(view => { view.hidden = view.id !== `${name}-view`; });
  currentView = name;
  const heading = $(`${name}-view`).querySelector('h1');
  heading?.focus({ preventScroll: true });
  window.scrollTo(0, 0);
}

function showError(id, message = '') {
  $(id).textContent = message;
  $(id).hidden = !message;
}

async function api(path, options = {}) {
  let response;
  try { response = await fetch(path, { credentials: 'same-origin', ...options }); }
  catch { throw new Error('Could not reach the server. Please check your connection and try again.'); }
  let data;
  try { data = await response.json(); }
  catch { throw new Error('The server could not complete this request. Please try again shortly.'); }
  if (!response.ok) {
    const error = new Error(typeof data.detail === 'string' ? data.detail : 'The request could not be completed. Please try again.');
    error.status = response.status;
    throw error;
  }
  return data;
}

function clearDocument() {
  selectedFile = null;
  $('file-input').value = '';
  $('selected-file').hidden = true;
  $('filename').textContent = '';
  $('review-button').disabled = true;
  $('rule-findings').replaceChildren();
  $('ai-findings').replaceChildren();
  $('result-verdict').textContent = '';
  $('result-filename').textContent = '';
  showError('upload-error');
}

function enterUpload(data) {
  if (Number.isFinite(data.max_upload_bytes)) maxUploadBytes = data.max_upload_bytes;
  $('file-limit').textContent = `PDF only · Up to ${maxUploadBytes / 1024 / 1024} MiB · 50 pages`;
  $('password').value = '';
  clearDocument();
  showView('upload');
}

$('member-choice').addEventListener('click', async () => {
  const attempt = ++memberAttempt;
  showError('login-error');
  showView('password');
  try {
    const data = await api('/auth/session');
    if (data.authenticated && currentView === 'password' && attempt === memberAttempt) enterUpload(data);
  } catch { /* The password form remains usable after a cold-start/network failure. */ }
});

$('login-form').addEventListener('submit', async event => {
  event.preventDefault();
  const attempt = ++memberAttempt;
  const button = $('login-button');
  button.disabled = true;
  button.textContent = 'Checking access…';
  showError('login-error');
  try {
    const data = await api('/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ password: $('password').value }) });
    if (attempt === memberAttempt && currentView === 'password') enterUpload(data);
  } catch (error) { showError('login-error', error.message); }
  finally { $('password').value = ''; button.disabled = false; button.textContent = 'Continue →'; }
});

document.querySelectorAll('[data-action="home"]').forEach(button => button.addEventListener('click', () => {
  memberAttempt++;
  $('password').value = '';
  clearDocument();
  showView('access');
}));

document.querySelectorAll('[data-action="logout"]').forEach(button => button.addEventListener('click', async () => {
  button.disabled = true;
  try {
    await api('/auth/logout', { method: 'POST' });
    clearDocument();
    showView('access');
  } catch (error) { showError('upload-error', error.message); }
  finally { button.disabled = false; }
}));

$('demo-choice').addEventListener('click', () => { clearDocument(); showView('demo'); });
$('demo-review-button').addEventListener('click', () => renderReport(demoReport, true));
$('result-back').addEventListener('click', () => { clearDocument(); showView(demoResult ? 'demo' : 'upload'); });
$('choose-file').addEventListener('click', () => $('file-input').click());
$('remove-file').addEventListener('click', clearDocument);
$('file-input').addEventListener('change', event => selectFile(event.target.files[0]));

function selectFile(file) {
  clearDocument();
  if (!file) return;
  if (!file.name.toLowerCase().endsWith('.pdf')) return showError('upload-error', 'Choose a PDF file.');
  if (!file.size) return showError('upload-error', 'This file is empty. Choose a PDF with content.');
  if (file.size > maxUploadBytes) return showError('upload-error', `Choose a PDF no larger than ${maxUploadBytes / 1024 / 1024} MiB.`);
  selectedFile = file;
  $('filename').textContent = `${file.name} · ${(file.size / 1024).toFixed(0)} KiB`;
  $('selected-file').hidden = false;
  $('review-button').disabled = false;
}

const dropzone = $('dropzone');
['dragenter', 'dragover'].forEach(name => dropzone.addEventListener(name, event => { event.preventDefault(); dropzone.classList.add('drag'); }));
['dragleave', 'drop'].forEach(name => dropzone.addEventListener(name, event => { event.preventDefault(); dropzone.classList.remove('drag'); }));
dropzone.addEventListener('drop', event => { if (currentView === 'upload') selectFile(event.dataTransfer.files[0]); });

$('review-button').addEventListener('click', async () => {
  if (!selectedFile || currentView !== 'upload') return;
  const body = new FormData();
  body.append('file', selectedFile);
  $('review-button').disabled = true;
  showView('loading');
  try { renderReport(await api('/review', { method: 'POST', body }), false); }
  catch (error) {
    if (error.status === 401) {
      clearDocument();
      showView('password');
      showError('login-error', 'Your member session has expired. Enter the password to continue.');
    } else { showView('upload'); showError('upload-error', error.message); }
  } finally { $('review-button').disabled = !selectedFile; }
});

function renderFindings(containerId, countId, findings, titleKey, emptyMessage) {
  const container = $(containerId);
  container.replaceChildren();
  $(countId).textContent = `${findings.length} ${findings.length === 1 ? 'finding' : 'findings'}`;
  if (!findings.length) {
    const note = document.createElement('p'); note.className = 'empty-findings'; note.textContent = emptyMessage; container.append(note); return;
  }
  findings.forEach(finding => {
    const item = document.createElement('article'); item.className = 'finding';
    const head = document.createElement('div'); head.className = 'finding-head';
    const title = document.createElement('h3'); title.textContent = finding[titleKey] || 'Finding';
    const badge = document.createElement('span');
    const severity = ['error', 'warning', 'suggestion'].includes(finding.severity) ? finding.severity : 'suggestion';
    badge.className = `badge ${severity}`; badge.textContent = severity;
    const message = document.createElement('p'); message.textContent = finding.message || '';
    head.append(title, badge); item.append(head, message); container.append(item);
  });
}

function renderReport(data, isDemo) {
  if (!Array.isArray(data.rule_based_issues) || !Array.isArray(data.llm_findings) || typeof data.llm_ready_for_legal !== 'boolean') throw new Error('The server returned an incomplete review. Please try again.');
  demoResult = isDemo;
  $('result-mode').textContent = isDemo ? 'Anonymous demonstration' : 'Document review';
  $('result-title').textContent = isDemo ? 'An example review.' : 'Your review, at a glance.';
  $('result-filename').textContent = data.source_file || '';
  $('result-demo-note').hidden = !isDemo;
  $('result-back').textContent = isDemo ? '← Back to example' : 'Review another document';
  $('result-assessment').textContent = data.llm_ready_for_legal ? 'Ready for Legal' : 'Revisions needed';
  $('result-verdict').textContent = data.llm_overall_verdict || '';
  renderFindings('rule-findings', 'rule-count', data.rule_based_issues, 'section', 'No issues reported by the rule-based validator.');
  renderFindings('ai-findings', 'ai-count', data.llm_findings, 'category', 'No additional findings from the AI review.');
  showView('result');
}
