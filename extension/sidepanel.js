const xmlListEl = document.getElementById('xml-list');
const eventsEl = document.getElementById('events');
const xmlCountEl = document.getElementById('xml-count');
const actionCountEl = document.getElementById('action-count');
const statusDot = document.getElementById('status-dot');
const statusText = document.getElementById('status-text');

const seenXml = new Set();
const seenAction = new Set();
const pending = new Set();
let first = true;
let lastXmlCount = -1;
let lastActionCount = -1;

/* Turn a captured DeepSeek label into a short, plain-English action name. */
const ACTION_WORDS = [
  [/(新建对话|新对话|new chat)/i, 'New chat'],
  [/(重命名|rename)/i, 'Rename chat'],
  [/(取消置顶|unpin)/i, 'Unpin chat'],
  [/(置顶|pin)/i, 'Pin chat'],
  [/(删除对话|删除|delete)/i, 'Delete chat'],
  [/(搜索|search)/i, 'Search'],
  [/(编辑|edit)/i, 'Edit message'],
  [/(重新生成|regenerate|retry)/i, 'Regenerate reply'],
  [/(停止生成|停止|stop)/i, 'Stop generating'],
  [/(继续生成|继续|resume|continue)/i, 'Continue reply'],
  [/(深度思考|thinking|reasoning)/i, 'Deep thinking'],
  [/(联网搜索|智能搜索|web search)/i, 'Web search'],
  [/(分享|share)/i, 'Share chat'],
  [/(点赞|好评|like)/i, 'Like reply'],
  [/(点踩|差评|dislike)/i, 'Dislike reply'],
  [/(上传|附件|upload|attach)/i, 'Upload file'],
  [/(导出|export|下载|download)/i, 'Export / download'],
  [/(复制|copy)/i, 'Copy content']
];
function friendlyAction(label) {
  const text = String(label || '');
  for (const [re, name] of ACTION_WORDS) if (re.test(text)) return name;
  return text.trim() ? text.trim().slice(0, 40) : 'Page action';
}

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

function bump(el) {
  el.classList.remove('bump');
  void el.offsetWidth;
  el.classList.add('bump');
}

async function render() {
  const [xmlRes, eventsRes] = await Promise.all([
    chrome.runtime.sendMessage({ type: 'cw2:get-xml' }),
    chrome.runtime.sendMessage({ type: 'cw2:get-events' })
  ]);
  const xmls = (xmlRes && xmlRes.items) || [];
  const actions = (eventsRes && eventsRes.events) || [];

  /* status */
  const active = xmls.length > 0 || actions.length > 0;
  statusText.textContent = active ? 'Capturing live' : 'Watching DeepSeek';
  statusDot.style.background = active ? '#4F6BED' : '#10B981';

  /* counts */
  if (xmlCountEl.textContent !== String(xmls.length)) {
    xmlCountEl.textContent = String(xmls.length);
    if (lastXmlCount >= 0) bump(xmlCountEl);
  }
  lastXmlCount = xmls.length;
  if (actionCountEl.textContent !== String(actions.length)) {
    actionCountEl.textContent = String(actions.length);
    if (lastActionCount >= 0) bump(actionCountEl);
  }
  lastActionCount = actions.length;

  /* XML cards */
  if (!xmls.length) {
    xmlListEl.innerHTML = '<div class="empty"><span class="spark">◇</span><b>No XML yet</b><span>Open a DeepSeek chat with an XML code block. It appears here automatically.</span></div>';
  } else {
    xmlListEl.innerHTML = xmls.slice().reverse().map((item) => {
      const isNew = !seenXml.has(item.id) && !first;
      seenXml.add(item.id);
      const done = pending.has('dl-' + item.id);
      const copied = pending.has('cp-' + item.id);
      return '<div class="xml-item' + (isNew ? ' enter' : '') + '">' +
        '<div class="xml-meta">' +
          '<span class="xml-tag">&lt;' + escapeHtml(item.root) + '&gt;</span>' +
          '<span class="xml-info">' + item.text.length + ' characters</span>' +
          '<span class="xml-info time">' + escapeHtml(relativeTime(item.at)) + '</span>' +
        '</div>' +
        '<pre class="xml-code">' + highlightXml(item.text) + '</pre>' +
        '<div class="xml-actions">' +
          '<button class="dl' + (done ? ' done' : '') + '" data-download="' + escapeHtml(item.id) + '">' +
            (done ? '✓ Downloaded' : '↓ Download .xml') + '</button>' +
          '<button class="copy' + (copied ? ' done' : '') + '" data-copy="' + escapeHtml(item.id) + '">' +
            (copied ? '✓ Copied' : 'Copy') + '</button>' +
        '</div>' +
      '</div>';
    }).join('');
  }

  /* action rows */
  if (!actions.length) {
    eventsEl.innerHTML = '<div class="empty small"><span>Nothing yet — try uploading a file or deleting a chat on DeepSeek.</span></div>';
  } else {
    eventsEl.innerHTML = actions.slice().reverse().map((e) => {
      seenAction.add(e.id);
      return '<div class="event">' +
        '<span class="mark"></span>' +
        '<span class="label">' + escapeHtml(friendlyAction(e.label)) + '</span>' +
        '<span class="time">' + escapeHtml(relativeTime(e.at)) + '</span>' +
      '</div>';
    }).join('');
  }

  first = false;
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

xmlListEl.addEventListener('click', async (event) => {
  const dl = event.target.closest('button[data-download]');
  const cp = event.target.closest('button[data-copy]');
  if (!dl && !cp) return;
  const id = dl ? dl.getAttribute('data-download') : cp.getAttribute('data-copy');
  const response = await chrome.runtime.sendMessage({ type: 'cw2:get-xml' });
  const item = ((response && response.items) || []).find((entry) => entry.id === id);
  if (!item) return;
  if (dl) {
    downloadText(item.text, safeName(item.root) + '-' + id.slice(0, 8) + '.xml');
    flashButton(dl, 'dl-' + id, 'Downloaded');
  } else {
    try { await navigator.clipboard.writeText(item.text); } catch (e) { /* clipboard may be restricted */ }
    flashButton(cp, 'cp-' + id, 'Copied');
  }
});

document.getElementById('clear-xml').addEventListener('click', async () => {
  await chrome.runtime.sendMessage({ type: 'cw2:clear-xml' });
  seenXml.clear();
  render();
});

document.getElementById('clear-actions').addEventListener('click', async () => {
  await chrome.runtime.sendMessage({ type: 'cw2:clear-events' });
  seenAction.clear();
  render();
});

render();
setInterval(render, 900);
