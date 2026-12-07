const chatListEl = document.getElementById('chat-list');
const chatCountEl = document.getElementById('chat-count');
const downloadCountEl = document.getElementById('download-count');
const downloadAllBtn = document.getElementById('download-all');
const statusDot = document.getElementById('status-dot');
const statusText = document.getElementById('status-text');
const noticeText = document.getElementById('notice-text');

const seenChat = new Set();
let first = true;
let lastChatCount = -1;
let snapshot = { chat: [] };

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[c]);
}

function downloadText(text, filename, mime) {
  const blob = new Blob([text], { type: mime || 'text/plain;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function bump(el) {
  el.classList.remove('bump');
  void el.offsetWidth;
  el.classList.add('bump');
}

async function render() {
  const res = await chrome.runtime.sendMessage({ type: 'cw2:get-messages' });
  const chat = (res && res.items) || [];
  snapshot = { chat };

  if (chat.length) {
    statusText.textContent = 'Capturing live';
    statusDot.style.background = '#4F6BED';
    statusDot.style.boxShadow = '0 0 0 3px rgba(79,107,237,.14)';
    noticeText.textContent = 'Capturing new messages from this point on. Ask on DeepSeek to add more.';
  } else {
    statusText.textContent = 'Waiting…';
    statusDot.style.background = '#10B981';
    statusDot.style.boxShadow = '';
    noticeText.textContent = 'Ask something on DeepSeek after opening this panel. Messages already on the page are ignored.';
  }

  if (chatCountEl.textContent !== String(chat.length)) {
    chatCountEl.textContent = String(chat.length);
    if (lastChatCount >= 0) bump(chatCountEl);
  }
  lastChatCount = chat.length;
  downloadCountEl.textContent = '(' + chat.length + (chat.length === 1 ? ' message)' : ' messages)');
  downloadAllBtn.disabled = chat.length === 0;

  if (!chat.length) {
    chatListEl.innerHTML = '<div class="empty"><span class="spark">◇</span><b>No messages yet</b><span>Ask something on DeepSeek after opening this panel. Old messages are ignored.</span></div>';
  } else {
    chatListEl.innerHTML = chat.map((m) => {
      const isNew = !seenChat.has(m.id) && !first;
      seenChat.add(m.id);
      const role = m.role === 'user' ? 'user' : 'assistant';
      return '<div class="msg ' + role + (isNew ? ' enter' : '') + '">' +
        '<span class="msg-role">' + (role === 'user' ? 'You' : 'AI') + '</span>' +
        '<div class="msg-text">' + escapeHtml(m.text) + '</div>' +
      '</div>';
    }).join('');
    chatListEl.scrollTop = chatListEl.scrollHeight;
  }
  first = false;
}

/* Export just the captured conversation as a clean XML file. */
function buildExportXml() {
  const esc = (v) => String(v == null ? '' : v)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&apos;');
  const lines = [];
  lines.push('<?xml version="1.0" encoding="UTF-8"?>');
  lines.push('<capture exported="' + esc(new Date().toISOString()) + '" source="chat.deepseek.com">');
  lines.push('  <conversation count="' + snapshot.chat.length + '">');
  snapshot.chat.forEach((m) => {
    lines.push('    <message role="' + esc(m.role) + '" at="' + esc(m.at) + '">' + esc(m.text) + '</message>');
  });
  lines.push('  </conversation>');
  lines.push('</capture>');
  return lines.join('\n');
}

downloadAllBtn.addEventListener('click', () => {
  if (!snapshot.chat.length) return;
  const stamp = new Date().toISOString().replace(/[:.]/g, '-');
  downloadText(buildExportXml(), 'soe-cw2-conversation-' + stamp + '.xml', 'application/xml;charset=utf-8');
  downloadAllBtn.classList.add('done');
  downloadAllBtn.firstChild.textContent = '✓ Downloaded ';
  setTimeout(() => {
    downloadAllBtn.classList.remove('done');
    downloadAllBtn.firstChild.textContent = '↓ Download conversation ';
  }, 1800);
});

/* Clear = wipe captured messages and re-arm so current page history is skipped. */
document.getElementById('clear-chat').addEventListener('click', async () => {
  await chrome.runtime.sendMessage({ type: 'cw2:reset' });
  seenChat.clear();
  first = true;
  render();
});

/* Tell the background to arm capture on the active DeepSeek tab when this panel opens. */
async function armOnOpen() {
  try { await chrome.runtime.sendMessage({ type: 'cw2:panel-open' }); } catch (e) { /* no tab yet */ }
}

/* Explicitly capture the conversation already on the page. */
document.getElementById('capture-current').addEventListener('click', async (event) => {
  const btn = event.currentTarget;
  try {
    await chrome.runtime.sendMessage({ type: 'cw2:capture-current' });
    const original = btn.textContent;
    btn.textContent = '✓ Captured the current chat';
    btn.classList.add('done');
    setTimeout(() => { btn.textContent = original; btn.classList.remove('done'); }, 2000);
  } catch (e) {
    btn.textContent = 'Open a chat.deepseek.com tab first';
    setTimeout(() => { btn.textContent = 'Capture the chat already on this page →'; }, 2200);
  }
  render();
});

/* Arm once on load. Do NOT re-arm on visibilitychange: clicking back into the
   panel would otherwise swallow the message the user just sent. */
armOnOpen();
render();
setInterval(render, 700);
