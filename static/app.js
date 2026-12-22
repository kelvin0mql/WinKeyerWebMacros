'use strict';

const $ = id => document.getElementById(id);
let macros = [];
let sending = false;
let polling = false;

function notice(message, error = false) {
  $('notice').textContent = message;
  $('notice').className = error ? 'error' : 'success';
}

async function request(path, method = 'GET', body) {
  const options = { method, headers: { Accept: 'application/json' } };
  if (body !== undefined) {
    options.headers['Content-Type'] = 'application/json';
    options.body = JSON.stringify(body);
  }
  const response = await fetch(path, options);
  let data;
  try {
    data = await response.json();
  } catch (_) {
    throw new Error(`Invalid response from ${path} (HTTP ${response.status})`);
  }
  if (!response.ok || (data && data.error)) {
    throw new Error(data && data.error ? String(data.error) : `HTTP ${response.status}`);
  }
  return data;
}

function fields() {
  return Object.fromEntries(['mycall', 'call', 'name', 'rst'].map(id => [id, $(id).value.trim()]));
}

function qsoFields() {
  const contact = fields();
  const qso = { call: contact.call, name: contact.name };
  for (const id of ['rst_sent', 'rst_received', 'frequency', 'band', 'exchange_sent', 'exchange_received', 'start', 'end']) {
    qso[id] = $(id).value.trim();
    if ((id === 'start' || id === 'end') && qso[id]) qso[id] = new Date(qso[id]).toISOString();
  }
  return qso;
}

function renderMacros() {
  const container = $('macros');
  container.replaceChildren();
  macros.forEach((macro, index) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = macro.name || `Macro ${index + 1}`;
    button.title = macro.text;
    button.addEventListener('click', () => send(macro.text, index));
    container.append(button);
  });
  if (!macros.length) container.textContent = 'No macros configured.';
}

function editMacros() {
  const editor = $('macro-editor');
  editor.replaceChildren();
  macros.forEach((macro, index) => {
    const group = document.createElement('fieldset');
    const legend = document.createElement('legend');
    legend.textContent = `Macro ${index + 1}`;
    const nameLabel = document.createElement('label');
    nameLabel.textContent = 'Name';
    const name = document.createElement('input');
    name.value = macro.name;
    nameLabel.append(name);
    const textLabel = document.createElement('label');
    textLabel.textContent = 'Text';
    const text = document.createElement('textarea');
    text.rows = 3;
    text.value = macro.text;
    textLabel.append(text);
    group.append(legend, nameLabel, textLabel);
    editor.append(group);
  });
  $('macro-form').hidden = false;
  $('edit-macros').disabled = true;
}

async function send(text, macroIndex) {
  if (sending) {
    notice('A send request is already in progress.', true);
    return;
  }
  sending = true;
  const payload = { text, fields: fields(), qso: qsoFields() };
  if (macroIndex !== undefined) payload.macro_index = macroIndex;
  try {
    const result = await request('/api/send', 'POST', payload);
    if (result.clear_tx) $('message').value = '';
    notice(result.message || 'Send request accepted. Check status for device state.');
    pollStatus();
  } catch (error) {
    notice(`Send failed: ${error.message}`, true);
  } finally {
    sending = false;
  }
}

async function pollStatus() {
  if (polling) return;
  polling = true;
  try {
    const status = await request('/api/status');
    $('status-summary').textContent = 'Status received from server.';
    $('status-details').textContent = JSON.stringify(status, null, 2);
  } catch (error) {
    $('status-summary').textContent = `Status unavailable: ${error.message}`;
    $('status-details').textContent = '';
  } finally {
    polling = false;
  }
}

async function initialize() {
  try {
    const config = await request('/api/config');
    if (!config || !Array.isArray(config.macros) || !config.macros.every(m => m && typeof m.name === 'string' && typeof m.text === 'string')) {
      throw new Error('Invalid macro configuration');
    }
    macros = config.macros.map(({ name, text }) => ({ name, text }));
    $('mycall').value = config.mycall ?? '';
    $('speed').value = config.speed ?? '';
    renderMacros();
    $('edit-macros').disabled = false;
  } catch (error) {
    $('macros').textContent = 'Macros unavailable. Reload to try again.';
    notice(`Configuration failed: ${error.message}`, true);
  }
}

$('edit-macros').addEventListener('click', editMacros);
$('connect').addEventListener('click', async () => {
  try { await request('/api/connect', 'POST', {}); notice('Connected. Check the keyer is idle before confirming.'); pollStatus(); }
  catch (error) { notice(`Connection failed: ${error.message}`, true); }
});
$('confirm-idle').addEventListener('click', async () => {
  if (!confirm('Have you independently verified that the keyer has finished and no output is buffered?')) return;
  try { await request('/api/confirm-idle', 'POST', {}); notice('Idle confirmed by operator.'); pollStatus(); }
  catch (error) { notice(`Could not confirm idle: ${error.message}`, true); }
});
$('cancel-edit').addEventListener('click', () => {
  $('macro-form').hidden = true;
  $('edit-macros').disabled = false;
});
$('macro-form').addEventListener('submit', async event => {
  event.preventDefault();
  const button = event.submitter;
  const updated = Array.from($('macro-editor').querySelectorAll('fieldset'), group => ({
    name: group.querySelector('input').value,
    text: group.querySelector('textarea').value
  }));
  button.disabled = true;
  try {
    await request('/api/macros', 'PUT', { macros: updated });
    macros = updated;
    renderMacros();
    $('macro-form').hidden = true;
    $('edit-macros').disabled = false;
    notice('Macros saved.');
  } catch (error) {
    notice(`Could not save macros: ${error.message}`, true);
  } finally {
    button.disabled = false;
  }
});
$('send-form').addEventListener('submit', event => {
  event.preventDefault();
  send($('message').value);
});
$('stop').addEventListener('click', async () => {
  try {
    await request('/api/stop', 'POST', {});
    notice('Stop request accepted. Check status for device state.');
    pollStatus();
  } catch (error) {
    notice(`Stop failed: ${error.message}`, true);
  }
});
$('speed-form').addEventListener('submit', async event => {
  event.preventDefault();
  const button = event.submitter;
  button.disabled = true;
  try {
    await request('/api/speed', 'POST', { speed: Number($('speed').value) });
    notice('Speed request accepted.');
  } catch (error) {
    notice(`Could not set speed: ${error.message}`, true);
  } finally {
    button.disabled = false;
  }
});
$('log-form').addEventListener('submit', async event => {
  event.preventDefault();
  const button = event.submitter;
  const qso = qsoFields();
  button.disabled = true;
  try {
    await request('/api/log', 'POST', qso);
    notice('QSO sent to CQRLOG; saving is not confirmed.');
  } catch (error) {
    notice(`Could not log QSO: ${error.message}`, true);
  } finally {
    button.disabled = false;
  }
});

initialize();
pollStatus();
setInterval(pollStatus, 3000);