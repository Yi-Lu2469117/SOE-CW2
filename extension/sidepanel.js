const BRIDGE = 'http://127.0.0.1:8787';
const logEl = document.getElementById('log');
const dot = document.getElementById('status-dot');
const statusText = document.getElementById('status-text');
const eventsEl = document.getElementById('events');

function log(message, value) {
  const stamp = new Date().toLocaleTimeString();
  const text = value === undefined ? message : message + ': ' + JSON.stringify(value, null, 2);
  logEl.textContent = '[' + stamp + '] ' + text + '\n' + logEl.textContent;
}

async function invoke(method, args = [], kwargs = {}) {
  const response = await fetch(BRIDGE + '/api/invoke', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ method, args, kwargs })
  });
  const body = await response.json();
  if (!response.ok || !body.ok) throw new Error(body.error || response.statusText);
  return body.result;
}

async function checkStatus() {
  try {
    const response = await fetch(BRIDGE + '/api/status');
    const body = await response.json();
    dot.className = 'dot on';
    statusText.textContent = 'Local bridge online · ' + body.store;
  } catch (error) {
    dot.className = 'dot off';
    statusText.textContent = 'Local bridge offline · run bridge/server.py';
  }
}

async function refreshEvents() {
  const response = await chrome.runtime.sendMessage({ type: 'cw2:get-events' });
  const events = (response && response.events) || [];
  if (!events.length) {
    eventsEl.innerHTML = '<p class="empty">No operation captured yet.</p>';
    return;
  }
  eventsEl.innerHTML = events.slice().reverse().map((e) =>
    '<div class="event"><span class="tag">' + e.fr + '</span>' +
    escapeHtml(e.label) + '<span class="time">' + e.at.slice(11, 19) + '</span></div>'
  ).join('');
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[c]);
}

document.getElementById('demo').addEventListener('click', async () => {
  try {
    const stamp = Date.now();
    const cid = 'demo-' + stamp;
    const uid = 'u-' + stamp;
    const aid = 'a-' + stamp;
    log('create_conversation', await invoke('create_conversation', [cid, 'DeepSeek demo ' + stamp]));
    log('append_user_message', await invoke('append_user_message', [cid, uid, 'Explain XML transaction recovery'], { expected_endpoint_id: null }));
    log('append_assistant_response', await invoke('append_assistant_response', [cid, aid, 'A commit marker separates abort from roll-forward.'], { expected_endpoint_id: uid }));
    log('search', await invoke('search', ['transaction'], { scope: 'all' }));
    log('End-to-end demo completed');
  } catch (error) {
    log('Demo failed', error.message);
  }
});

document.getElementById('search').addEventListener('click', async () => {
  try {
    log('search', await invoke('search', [document.getElementById('query').value], { scope: 'all' }));
  } catch (error) { log('Search failed', error.message); }
});

document.getElementById('list').addEventListener('click', async () => {
  try { log('list_conversations', await invoke('list_conversations', [], { limit: 10 })); }
  catch (error) { log('List failed', error.message); }
});

document.getElementById('export').addEventListener('click', async () => {
  try {
    const response = await fetch(BRIDGE + '/api/export');
    if (!response.ok) throw new Error(await response.text());
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'soe-cw2-collection.xml';
    a.click();
    URL.revokeObjectURL(url);
    log('XML export downloaded', blob.size + ' bytes');
  } catch (error) { log('Export failed', error.message); }
});

document.getElementById('clear-events').addEventListener('click', async () => {
  await chrome.runtime.sendMessage({ type: 'cw2:clear-events' });
  refreshEvents();
});

checkStatus();
refreshEvents();
setInterval(checkStatus, 5000);
setInterval(refreshEvents, 1000);
