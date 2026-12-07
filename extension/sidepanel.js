const streamEl = document.getElementById('stream');
const countEl = document.getElementById('count');
const known = new Set();
const pending = new Set();
let firstRender = true;
let lastCount = -1;

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[c]);
}

function highlightXml(raw) {
  return escapeHtml(raw)
    .replace(/(&lt;!--[\s\S]*?--&gt;)/g, '<span class="tok-comment">$1</span>')
    .replace(/(&lt;\/?)([\w:.-]+)/g, '$1<span class="tok-tag">$2</span>')
    .replace(/([\w:.-]+)=(&quot;[\s\S]*?&quot;|'[^']*')/g, '<span class="tok-attr">$1</span>=<span class="tok-value">$2</span>');
}

function relativeTime(at) {
  const diff = Date.now() - new Date(at).getTime();
  const s = Math.max(0, Math.floor(diff / 1000));
  if (s < 5) return 'just now';
  if (s < 60) return s + 's ago';
  const m = Math.floor(s / 60);
  if (m < 60) return m + 'm ago';
  return String(at || '').slice(11, 19);
}

function downloadText(text, filename) {
  const blob = new Blob([text], { type: 'application/xml;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function safeName(root) {
  return String(root || 'document').replace(/[^A-Za-z0-9_.-]/g, '_');
}

async function render() {
  const [eventsRes, xmlRes] = await Promise.all([
    chrome.runtime.sendMessage({ type: 'cw2:get-events' }),
    chrome.runtime.sendMessage({ type: 'cw2:get-xml' })
  ]);
  const events = (eventsRes && eventsRes.events) || [];
  const xmls = (xmlRes && xmlRes.items) || [];

  const items = [];
  events.forEach((e) => items.push({
    kind: 'action', at: e.at, fr: e.fr, label: e.label, id: e.id
  }));
  xmls.forEach((x) => items.push({
    kind: 'xml', at: x.at, root: x.root, text: x.text, id: x.id
  }));
  items.sort((a, b) => String(b.at).localeCompare(String(a.at)));

  const newCount = items.length;
  countEl.innerHTML = '<b id="count-num">' + newCount + '</b> ' + (newCount === 1 ? 'event' : 'events');
  if (lastCount >= 0 && newCount !== lastCount) {
    const num = countEl.querySelector('b');
    num.classList.add('bump');
    setTimeout(() => num.classList.remove('bump'), 320);
  }
  lastCount = newCount;

  if (!items.length) {
    streamEl.innerHTML = '<p class="empty"><span class="spark">◇</span>Interact with chat.deepseek.com — actions and XML appear here live.</p>';
    firstRender = false;
    return;
  }

  streamEl.innerHTML = items.map((item) => {
    const isNew = !known.has(item.id) && !firstRender;
    known.add(item.id);
    const enter = isNew ? ' enter' : '';
    if (item.kind === 'xml') {
      const done = pending.has('dl-' + item.id);
      const copied = pending.has('cp-' + item.id);
      return '<div class="entry xml' + enter + '">' +
        '<div class="entry-head"><span class="tag">XML</span>' +
        '<span class="time">' + escapeHtml(relativeTime(item.at)) + '</span></div>' +
        '<div class="entry-label">&lt;' + escapeHtml(item.root) + '&gt; · ' + item.text.length + ' chars</div>' +
        '<div class="xml-card">' +
          '<pre class="xml-code">' + highlightXml(item.text) + '</pre>' +
          '<div class="xml-actions">' +
            '<button class="dl' + (done ? ' done' : '') + '" data-download="' + escapeHtml(item.id) + '">' +
              (done ? '✓ Downloaded' : '↓ Download .xml') + '</button>' +
            '<button class="copy' + (copied ? ' done' : '') + '" data-copy="' + escapeHtml(item.id) + '">' +
              (copied ? '✓' : 'Copy') + '</button>' +
          '</div>' +
        '</div>' +
      '</div>';
    }
    return '<div class="entry' + enter + '">' +
      '<div class="entry-head"><span class="tag">' + escapeHtml(item.fr || 'ACTION') + '</span>' +
      '<span class="time">' + escapeHtml(relativeTime(item.at)) + '</span></div>' +
      '<div class="entry-label">' + escapeHtml(item.label || '') + '</div>' +
    '</div>';
  }).join('');

  firstRender = false;
}

function flashButton(button, key, labelText) {
  pending.add(key);
  button.classList.add('done');
  button.textContent = '✓ ' + labelText;
  setTimeout(() => {
    pending.delete(key);
    if (button.isConnected) {
      button.classList.remove('done');
      button.textContent = button.classList.contains('dl') ? '↓ Download .xml' : 'Copy';
    }
  }, 1600);
}

streamEl.addEventListener('click', async (event) => {
  const downloadBtn = event.target.closest('button[data-download]');
  const copyBtn = event.target.closest('button[data-copy]');
  if (!downloadBtn && !copyBtn) return;

  const id = downloadBtn ? downloadBtn.getAttribute('data-download') : copyBtn.getAttribute('data-copy');
  const response = await chrome.runtime.sendMessage({ type: 'cw2:get-xml' });
  const item = ((response && response.items) || []).find((entry) => entry.id === id);
  if (!item) return;

  if (downloadBtn) {
    downloadText(item.text, safeName(item.root) + '-' + id.slice(0, 8) + '.xml');
    flashButton(downloadBtn, 'dl-' + id, 'Downloaded');
  } else {
    try { await navigator.clipboard.writeText(item.text); } catch (e) { /* clipboard may be restricted */ }
    flashButton(copyBtn, 'cp-' + id, '');
  }
});

document.getElementById('clear').addEventListener('click', async () => {
  await chrome.runtime.sendMessage({ type: 'cw2:clear-events' });
  await chrome.runtime.sendMessage({ type: 'cw2:clear-xml' });
  known.clear();
  pending.clear();
  render();
});

render();
setInterval(render, 900);
