(() => {
  const RULES = [
    { re: /(新建对话|新对话|new chat)/i, fr: 'FR01', method: 'create_conversation' },
    { re: /(重命名|rename)/i, fr: 'FR01', method: 'rename_conversation' },
    { re: /(置顶|取消置顶|pin|unpin)/i, fr: 'FR02', method: 'set_pinned' },
    { re: /(删除对话|删除|delete)/i, fr: 'FR01', method: 'delete_conversation' },
    { re: /(搜索|search)/i, fr: 'FR04', method: 'search' },
    { re: /(编辑|edit message)/i, fr: 'FR06', method: 'edit_user_message' },
    { re: /(重新生成|regenerate|retry)/i, fr: 'FR06', method: 'regenerate_response' },
    { re: /(停止生成|停止|stop generating)/i, fr: 'FR07', method: 'stop_response' },
    { re: /(继续生成|继续|resume|continue)/i, fr: 'FR07', method: 'resume_response' },
    { re: /(深度思考|thinking|reasoning)/i, fr: 'FR11', method: 'update_response_metadata' },
    { re: /(联网搜索|智能搜索|web search)/i, fr: 'FR11', method: 'update_response_metadata' },
    { re: /(分享|share)/i, fr: 'FR09', method: 'create_share' },
    { re: /(点赞|好评|like)/i, fr: 'FR08', method: 'set_feedback' },
    { re: /(点踩|差评|dislike)/i, fr: 'FR08', method: 'set_feedback' },
    { re: /(上传|附件|upload|attach)/i, fr: 'FR10', method: 'add_pending_attachment' },
    { re: /(导出|export|下载|download)/i, fr: 'FR12', method: 'export_collection' },
    { re: /(复制|copy)/i, fr: 'FR12', method: 'copy_content' },
    { re: /(运行|run|execute)/i, fr: 'FR12', method: 'run_action' }
  ];

  let last = 0;
  let lastLabel = '';
  const badge = document.createElement('div');
  badge.id = 'cw2-badge';
  badge.setAttribute('style', [
    'position:fixed', 'right:18px', 'bottom:18px', 'z-index:2147483647',
    'padding:8px 12px', 'border-radius:10px', 'font:12px/1.4 -apple-system,sans-serif',
    'background:#fff', 'color:#4F6BED', 'border:1px solid #E7ECF5',
    'box-shadow:0 2px 8px rgba(27,36,54,.08)', 'cursor:pointer', 'max-width:300px'
  ].join(';'));
  badge.textContent = 'CW2 ready';
  badge.title = 'Click to open the SOE-CW2 side panel';
  badge.addEventListener('click', () => {
    chrome.runtime.sendMessage({ type: 'cw2:open-panel' });
  });
  (document.body || document.documentElement).appendChild(badge);

  function labelOf(el) {
    const direct = el.getAttribute('aria-label') || el.getAttribute('title') ||
      el.getAttribute('data-testid') || '';
    const text = (el.innerText || el.textContent || '').trim().replace(/\s+/g, ' ');
    return (direct + ' ' + text).trim().slice(0, 160);
  }

  function candidate(target) {
    if (!(target instanceof Element)) return null;
    let el = target;
    for (let i = 0; i < 5 && el; i += 1) {
      if (el.matches('button,a,[role="button"],[role="menuitem"],input[type="submit"]')) return el;
      el = el.parentElement;
    }
    return null;
  }

  document.addEventListener('click', (event) => {
    const now = Date.now();
    const el = candidate(event.target);
    if (!el) return;
    const label = labelOf(el);
    if (!label) return;
    if (label === lastLabel && now - last < 350) return;
    const hit = RULES.find((rule) => rule.re.test(label));
    const rule = hit || { fr: 'ACTION', method: 'observed_click' };
    last = now;
    lastLabel = label;
    badge.textContent = 'Captured: ' + label.slice(0, 32);
    chrome.runtime.sendMessage({
      type: 'cw2:operation', label, fr: rule.fr, method: rule.method
    }).catch(() => {});
  }, true);

  window.addEventListener('cw2-record', (event) => {
    const detail = event.detail || {};
    chrome.runtime.sendMessage({
      type: 'cw2:operation',
      label: String(detail.label || 'manual demo action'),
      fr: String(detail.fr || 'FR05'),
      method: String(detail.method || 'append_user_message')
    }).catch(() => {});
  });

  /* ---------- shared helpers ---------- */
  function fingerprint(text) {
    let hash = 0;
    for (let i = 0; i < text.length; i += 1) {
      hash = ((hash << 5) - hash + text.charCodeAt(i)) | 0;
    }
    return String(hash);
  }

  function escapeRegExp(value) {
    return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  }

  function cleanText(text) {
    return String(text || '')
      .replace(/\r\n/g, '\n')
      .replace(/\n{3,}/g, '\n\n')
      .trim();
  }

  /* ---------- XML block capture ---------- */
  const HTML_DOC = /<!doctype\s+html|<html\b|<head\b|<body\b/i;
  const seenXml = new Set();

  function looksLikeXml(text) {
    const value = String(text || '').trim();
    if (value.length < 5 || value.length > 200000) return false;
    if (value[0] !== '<') return false;
    if (HTML_DOC.test(value)) return false;
    const body = value.replace(/^<\?xml[\s\S]*?\?>/i, '')
      .replace(/^<!DOCTYPE[^>\[]*(?:\[[\s\S]*?\])?[^>]*>/i, '')
      .replace(/^<!--[\s\S]*?-->/, '').trim();
    const match = body.match(/^<([A-Za-z][\w:.-]*)/);
    if (!match) return false;
    return new RegExp('</' + escapeRegExp(match[1]) + '\\s*>\\s*$').test(body);
  }

  function captureXml() {
    const blocks = document.querySelectorAll(
      'pre, code, [data-testid*="code"], [class*="code-block"], [class*="CodeBlock"]'
    );
    blocks.forEach((node) => {
      if (node.parentElement && node.parentElement.tagName === 'PRE') return;
      const text = cleanText(node.textContent);
      if (!looksLikeXml(text)) return;
      const id = 'x-' + fingerprint(text);
      if (seenXml.has(id)) return;
      seenXml.add(id);
      const rootMatch = text.match(/^<([A-Za-z][\w:.-]*)/);
      const root = rootMatch ? rootMatch[1] : 'document';
      badge.textContent = 'XML captured: ' + root;
      chrome.runtime.sendMessage({
        type: 'cw2:xml', id, root, text, url: location.href, at: new Date().toISOString()
      }).catch(() => {});
    });
  }

  /* ---------- conversation capture ----------
     DeepSeek real DOM (verified against public adapters):
       - each turn:  .ds-message  or  [data-testid="message_content"]  or [data-virtual-list-item-key]
       - AI answer:  inside .ds-markdown  (exclude .ds-think-content = reasoning)
       - user prompt: text in the turn that is NOT in .ds-markdown
     We iterate turns, and take the deepest .ds-markdown for the answer,
     plus the remaining leading text as the user question.            */
  const TURN_SELECTORS = [
    '[data-virtual-list-item-key] .ds-message',
    '.ds-message',
    '[data-testid="message_content"]'
  ];
  const seenMessages = new Set();

  function emitMessage(role, text) {
    text = cleanText(text);
    if (text.length < 2 || text.length > 50000) return;
    const id = 'm-' + fingerprint(role + '|' + text);
    if (seenMessages.has(id)) return;
    seenMessages.add(id);
    badge.textContent = 'Chat captured: ' + role;
    chrome.runtime.sendMessage({
      type: 'cw2:message', id, role, text, url: location.href, at: new Date().toISOString()
    }).catch(() => {});
  }

  function captureConversation() {
    const turns = document.querySelectorAll(TURN_SELECTORS.join(','));
    turns.forEach((turn) => {
      // skip a turn if a nested turn already covers it
      if (turn.querySelector('.ds-message')) return;

      // 1) AI answer: deepest .ds-markdown, excluding thinking blocks
      const marks = Array.from(turn.querySelectorAll('.ds-markdown'))
        .filter((m) => !m.closest('.ds-think-content'));
      if (marks.length) {
        // keep deepest markdown nodes only (avoid wrapper + child duplicates)
        const deepest = marks.filter((m) => !marks.some((o) => o !== m && m.contains(o)));
        deepest.forEach((m) => emitMessage('assistant', m.innerText || m.textContent));
      }

      // 2) user question: text in the turn outside any .ds-markdown / thinking
      const clone = turn.cloneNode(true);
      clone.querySelectorAll('.ds-markdown, .ds-think-content').forEach((n) => n.remove());
      const userText = cleanText(clone.innerText || clone.textContent);
      if (userText) emitMessage('user', userText);
    });

    // Fallback for pages that only expose message_content without .ds-message
    if (!turns.length) {
      document.querySelectorAll('[data-testid="message_content"]').forEach((node) => {
        const isAi = !!node.querySelector('.ds-markdown') || /assistant|ai/i.test(node.className || '');
        emitMessage(isAi ? 'assistant' : 'user', node.innerText || node.textContent);
      });
    }
  }

  function scan() {
    captureXml();
    captureConversation();
  }

  let scanTimer = null;
  function scheduleScan() {
    clearTimeout(scanTimer);
    scanTimer = setTimeout(scan, 250);
  }

  scan();
  const observer = new MutationObserver(scheduleScan);
  observer.observe(document.documentElement, { childList: true, subtree: true });
})();
