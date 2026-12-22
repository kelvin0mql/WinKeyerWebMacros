'use strict';

const $ = id => document.getElementById(id);
let macros = [];
let sending = false;
let polling = false;
let logging = false;
let callsignCursor;
let callsignPolling = false;
const revisions = Object.fromEntries(['mycall', 'myname', 'call', 'name', 'start', 'end', 'message'].map(id => [id, 0]));
for (const id of Object.keys(revisions)) {
  $(id).addEventListener('input', () => revisions[id]++);
}

function localTime(date) {
  const pad = number => String(number).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
}

function beginLog(now) {
  const previousEnd = $('end').value;
  const endRevision = revisions.end;
  $('end').value = localTime(now);
  return { previousEnd, endRevision, callRevision: revisions.call, nameRevision: revisions.name };
}

function finishLog(snapshot, success) {
  if (!success && revisions.end === snapshot.endRevision) $('end').value = snapshot.previousEnd;
  if (success && revisions.call === snapshot.callRevision && revisions.name === snapshot.nameRevision) {
    $('call').value = '';
    $('name').value = '';
    revisions.call++;
    revisions.name++;
  }
}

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
  return Object.fromEntries(['mycall', 'myname', 'call', 'name', 'rst'].map(id => [id, $(id).value.trim()]));
}

function qsoFields() {
  const contact = fields();
  const qso = { call: contact.call, name: contact.name, rst_sent: contact.rst };
  for (const id of ['rst_received', 'frequency', 'band', 'exchange_sent', 'exchange_received', 'start', 'end']) {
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
  const wantsLog = text.includes('<LOG>');
  if (wantsLog && logging) {
    notice('A log request is already in progress.', true);
    return;
  }
  sending = true;
  if (wantsLog) logging = true;
  const now = new Date();
  const startRevision = revisions.start;
  const messageRevision = revisions.message;
  const log = wantsLog ? beginLog(now) : null;
  try {
    const payload = { text, fields: fields(), qso: qsoFields() };
    if (macroIndex !== undefined) payload.macro_index = macroIndex;
    const result = await request('/api/send', 'POST', payload);
    if (result.start_qso && revisions.start === startRevision) $('start').value = localTime(now);
    if (log) finishLog(log, true);
    if (result.clear_tx && revisions.message === messageRevision) $('message').value = '';
    notice(result.message || 'Send request accepted. Check status for device state.');
    pollStatus();
  } catch (error) {
    if (log) finishLog(log, false);
    notice(`Send failed: ${error.message}`, true);
  } finally {
    sending = false;
    if (wantsLog) logging = false;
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

async function pollCallsign() {
  if (callsignPolling) return;
  callsignPolling = true;
  try {
    const result = await request('/api/callsign');
    if (callsignCursor !== undefined && result.cursor && result.cursor !== callsignCursor && result.call) {
      $('call').value = result.call;
      revisions.call++;
      notice(`Call received from YWC: ${result.call}`);
    }
    callsignCursor = result.cursor;
  } catch (_) {
    // Keep the last cursor so the next successful poll can receive an update.
  } finally {
    callsignPolling = false;
  }
}

async function initialize() {
  const stationRevisions = { mycall: revisions.mycall, myname: revisions.myname };
  try {
    const config = await request('/api/config');
    if (!config || !Array.isArray(config.macros) || !config.macros.every(m => m && typeof m.name === 'string' && typeof m.text === 'string')) {
      throw new Error('Invalid macro configuration');
    }
    macros = config.macros.map(({ name, text }) => ({ name, text }));
    for (const id of ['mycall', 'myname']) {
      if (revisions[id] === stationRevisions[id]) $(id).value = config[id] ?? '';
    }
    $('speed').value = config.speed ?? '';
    renderMacros();
    $('edit-macros').disabled = false;
  } catch (error) {
    $('macros').textContent = 'Macros unavailable. Reload to try again.';
    notice(`Configuration failed: ${error.message}`, true);
  }
}

let stationSave = Promise.resolve();
for (const id of ['mycall', 'myname']) {
  $(id).addEventListener('change', () => {
    const value = $(id).value;
    stationSave = stationSave.then(async () => {
      try {
        await request('/api/station', 'PUT', { [id]: value });
      } catch (error) {
        notice(`Could not save ${id === 'mycall' ? 'My call' : 'My name'}: ${error.message}`, true);
      }
    });
  });
}

$('edit-macros').addEventListener('click', editMacros);
$('connect').addEventListener('click', async () => {
  try { await request('/api/connect', 'POST', {}); notice('Connected; the keyer buffer was cleared.'); pollStatus(); }
  catch (error) { notice(`Connection failed: ${error.message}`, true); }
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
  if (logging) {
    notice('A log request is already in progress.', true);
    return;
  }
  const button = event.submitter;
  logging = true;
  const log = beginLog(new Date());
  button.disabled = true;
  try {
    await request('/api/log', 'POST', qsoFields());
    finishLog(log, true);
    notice('QSO sent to CQRLOG; saving is not confirmed.');
  } catch (error) {
    finishLog(log, false);
    notice(`Could not log QSO: ${error.message}`, true);
  } finally {
    button.disabled = false;
    logging = false;
  }
});

initialize();
pollStatus();
pollCallsign();
setInterval(pollStatus, 3000);
setInterval(pollCallsign, 1000);