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
    { re: /(导出|export)/i, fr: 'FR12', method: 'export_collection' }
  ];

  let last = 0;
  const badge = document.createElement('div');
  badge.id = 'cw2-badge';
  badge.setAttribute('style', [
    'position:fixed', 'right:18px', 'bottom:18px', 'z-index:2147483647',
    'padding:8px 12px', 'border-radius:8px', 'font:12px/1.4 -apple-system,sans-serif',
    'background:rgba(255,255,255,.82)', 'color:#4F6BED', 'border:1px solid rgba(79,107,237,.28)',
    'backdrop-filter:blur(14px) saturate(150%)', '-webkit-backdrop-filter:blur(14px) saturate(150%)',
    'box-shadow:0 4px 16px rgba(79,107,237,.18)', 'cursor:pointer', 'max-width:300px'
  ].join(';'));
  badge.textContent = 'CW2 bridge ready';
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
    if (now - last < 400) return;
    const el = candidate(event.target);
    if (!el) return;
    const label = labelOf(el);
    if (!label) return;
    const hit = RULES.find((rule) => rule.re.test(label));
    const rule = hit || { fr: 'unmapped', method: 'observed_click' };
    last = now;
    badge.textContent = rule.fr + '  ' + label.slice(0, 40);
    chrome.runtime.sendMessage({
      type: 'cw2:operation',
      label,
      fr: rule.fr,
      method: rule.method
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
})();
