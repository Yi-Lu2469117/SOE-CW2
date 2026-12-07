(() => {
  /* Guard against duplicate injection (auto-inject on panel open). */
  if (window.__cw2Loaded) return;
  window.__cw2Loaded = true;

  /* ------------------------------------------------------------------
     SOE-CW2 conversation capture
     Armed only after the side panel is opened. Messages already on the
     page at that moment form the baseline and are ignored; only new
     messages are captured. One clean bubble per message.
     ------------------------------------------------------------------ */

  let armed = false;
  const baseline = new Set();

  function cleanText(text) {
    return String(text || '')
      .replace(/\r\n/g, '\n')
      .replace(/\n{3,}/g, '\n\n')
      .trim();
  }

  function fingerprint(text) {
    let h = 0;
    for (let i = 0; i < text.length; i += 1) h = ((h << 5) - h + text.charCodeAt(i)) | 0;
    return String(h);
  }

  /* DeepSeek status/reasoning text is not conversation. */
  const STATUS_RE = /^(正在搜索|搜索中|搜索到|已搜索|已找到|引用|正在思考|思考中|思考过程|深度思考|已深度思考|正在生成|生成中|正在分析|分析中|联网搜索|智能搜索|搜索网页|正在读取|读取中|正在查询|查询中|正在打开|阅读中)|^\d+\s*(个网页|篇资料|条结果|个来源)|\b(Searching|Thinking|Thought for|Sources|References|Search results)\b/i;

  function stripStatus(text) {
    return cleanText(text).split('\n').map((l) => l.trim())
      .filter((l) => l && !STATUS_RE.test(l)).join('\n').trim();
  }

  function getTurns() {
    const visible = document.querySelector('.ds-virtual-list-visible-items');
    if (visible) {
      const kids = Array.from(visible.children).filter((el) =>
        el.matches('.ds-message, [data-testid="message_content"]') ||
        el.querySelector('.ds-message, .ds-markdown, [data-testid="message_content"]'));
      if (kids.length) return kids;
    }
    const keyed = Array.from(document.querySelectorAll('[data-virtual-list-item-key]'));
    if (keyed.length) return keyed;
    return Array.from(document.querySelectorAll('.ds-message, [data-testid="message_content"]'));
  }

  function turnKey(turn, index) {
    return turn.getAttribute('data-virtual-list-item-key') ||
      ('i' + index + '-' + fingerprint((turn.innerText || turn.textContent || '').slice(0, 60)));
  }

  function extractTurn(turn) {
    const isAssistant = !!turn.querySelector('.ds-markdown');
    const clone = turn.cloneNode(true);
    clone.querySelectorAll('.ds-think-content, [class*="think-content"], [class*="Thinking"], button, [role="button"], svg').forEach((n) => n.remove());

    if (isAssistant) {
      const marks = Array.from(clone.querySelectorAll('.ds-markdown'));
      const deepest = marks.filter((m) => !marks.some((o) => o !== m && m.contains(o)));
      const text = cleanText(deepest.map((m) => m.innerText || m.textContent).join('\n'));
      return text ? { role: 'assistant', text } : null;
    }

    const text = stripStatus(clone.innerText || clone.textContent);
    return text ? { role: 'user', text } : null;
  }

  function capture() {
    if (!armed) return;
    getTurns().forEach((turn, index) => {
      const key = turnKey(turn, index);
      if (baseline.has(key)) return;
      const msg = extractTurn(turn);
      if (!msg) return;
      const id = 'm-' + key + '-' + msg.role;
      chrome.runtime.sendMessage({
        type: 'cw2:message', id, role: msg.role, text: msg.text,
        url: location.href, at: new Date().toISOString()
      }).catch(() => {});
    });
  }

  function arm(reset) {
    baseline.clear();
    getTurns().forEach((turn, index) => baseline.add(turnKey(turn, index)));
    armed = true;
    try { chrome.storage.session.set({ cw2_armed: true }); } catch (e) { /* storage may be unavailable */ }
    if (reset) chrome.runtime.sendMessage({ type: 'cw2:clear-messages' }).catch(() => {});
  }

  chrome.runtime.onMessage.addListener((message, sender, reply) => {
    if (!message || !message.type) return;
    if (message.type === 'cw2:arm') {
      arm(false);
      if (reply) reply({ ok: true, armed: true });
    } else if (message.type === 'cw2:reset') {
      arm(true);
      if (reply) reply({ ok: true, armed: true, reset: true });
    } else if (message.type === 'cw2:capture-current') {
      /* Explicitly capture everything currently on the page. */
      baseline.clear();
      armed = true;
      try { chrome.storage.session.set({ cw2_armed: true }); } catch (e) { /* noop */ }
      capture();
      if (reply) reply({ ok: true, captured: true });
    } else if (message.type === 'cw2:is-armed') {
      if (reply) reply({ ok: true, armed });
    }
  });

  /* Stay armed across in-site navigation (New chat). */
  try {
    chrome.storage.session.get('cw2_armed', (data) => {
      if (data && data.cw2_armed) arm(false);
    });
  } catch (e) { /* noop */ }

  let timer = null;
  const observer = new MutationObserver(() => {
    clearTimeout(timer);
    timer = setTimeout(capture, 300);
  });
  observer.observe(document.documentElement, { childList: true, subtree: true, characterData: true });
})();
