const streamEl = document.getElementById('stream');
const countEl = document.getElementById('count');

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

function stampOf(at) {
  return (at || '').slice(11, 19);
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
    kind: 'action', at: e.at, fr: e.fr, label: e.label,
    id: e.id, stamp: stampOf(e.at)
  }));
  xmls.forEach((x) => items.push({
    kind: 'xml', at: x.at, root: x.root, text: x.text,
    id: x.id, stamp: stampOf(x.at)
  }));
  items.sort((a, b) => String(b.at).localeCompare(String(a.at)));

  countEl.textContent = items.length + (items.length === 1 ? ' event' : ' events');

  if (!items.length) {
    streamEl.innerHTML = '<p class="empty">Interact with chat.deepseek.com — actions and XML appear here live.</p>';
    return;
  }

  streamEl.innerHTML = items.map((item) => {
    if (item.kind === 'xml') {
      return '<div class="entry xml">' +
        '<div class="entry-head"><span class="tag">XML</span>' +
        '<span class="time">' + escapeHtml(item.stamp) + '</span></div>' +
        '<div class="entry-label">&lt;' + escapeHtml(item.root) + '&gt; · ' + item.text.length + ' chars</div>' +
        '<pre class="xml-code">' + highlightXml(item.text) + '</pre>' +
        '<button class="dl" data-download="' + escapeHtml(item.id) + '">↓ Download .xml</button>' +
      '</div>';
    }
    return '<div class="entry">' +
      '<div class="entry-head"><span class="tag">' + escapeHtml(item.fr || 'ACTION') + '</span>' +
      '<span class="time">' + escapeHtml(item.stamp) + '</span></div>' +
      '<div class="entry-label">' + escapeHtml(item.label || '') + '</div>' +
    '</div>';
  }).join('');
}

streamEl.addEventListener('click', async (event) => {
  const button = event.target.closest('button[data-download]');
  if (!button) return;
  const id = button.getAttribute('data-download');
  const response = await chrome.runtime.sendMessage({ type: 'cw2:get-xml' });
  const item = ((response && response.items) || []).find((entry) => entry.id === id);
  if (!item) return;
  downloadText(item.text, safeName(item.root) + '-' + id.slice(0, 8) + '.xml');
});

document.getElementById('clear').addEventListener('click', async () => {
  await chrome.runtime.sendMessage({ type: 'cw2:clear-events' });
  await chrome.runtime.sendMessage({ type: 'cw2:clear-xml' });
  render();
});

render();
setInterval(render, 800);
