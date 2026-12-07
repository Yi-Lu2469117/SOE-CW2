chrome.runtime.onInstalled.addListener(() => {
  chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true });
});

function normalizeMessage(message) {
  return {
    id: String(message.id || Date.now()),
    role: String(message.role || 'assistant'),
    text: String(message.text || ''),
    url: String(message.url || ''),
    at: String(message.at || new Date().toISOString())
  };
}

/* Make sure the content script is actually running in the active DeepSeek
   tab, then deliver a command. Chrome does NOT re-inject scripts into tabs
   that were already open before an extension reload — so we inject here. */
function ensureContentAndSend(type, callback) {
  chrome.tabs.query({ active: true, lastFocusedWindow: true }, (tabs) => {
    const tab = tabs && tabs[0];
    if (!tab || !tab.id || !/chat\.deepseek\.com/.test(tab.url || '')) {
      if (callback) callback({ ok: false, reason: 'no DeepSeek tab' });
      return;
    }
    const deliver = () => {
      chrome.tabs.sendMessage(tab.id, { type }, () => {
        if (callback) callback({ ok: true });
      });
    };
    try {
      chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ['content.js'] }, () => {
        /* Re-injection is harmless: the in-page guard stops duplicates. */
        if (chrome.runtime.lastError) { /* noop */ }
        deliver();
      });
    } catch (e) {
      deliver();
    }
  });
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (!message || !message.type) return undefined;

  if (message.type === 'cw2:panel-open') {
    ensureContentAndSend('cw2:arm', (res) => sendResponse(res || { ok: true }));
    return true;
  }
  if (message.type === 'cw2:reset') {
    ensureContentAndSend('cw2:reset', (res) => sendResponse(res || { ok: true }));
    return true;
  }
  if (message.type === 'cw2:capture-current') {
    ensureContentAndSend('cw2:capture-current', (res) => sendResponse(res || { ok: true }));
    return true;
  }

  if (message.type === 'cw2:message') {
    const item = normalizeMessage(message);
    chrome.storage.session.get('cw2_messages', (data) => {
      const list = (data.cw2_messages || []).filter((entry) => entry.id !== item.id);
      list.push(item);
      const next = list.slice(-200);
      chrome.storage.session.set({ cw2_messages: next }, () => {
        sendResponse({ ok: true, item, count: next.length });
      });
    });
    return true;
  }

  if (message.type === 'cw2:get-messages') {
    chrome.storage.session.get('cw2_messages', (data) => {
      sendResponse({ ok: true, items: data.cw2_messages || [] });
    });
    return true;
  }

  if (message.type === 'cw2:clear-messages') {
    chrome.storage.session.set({ cw2_messages: [] }, () => sendResponse({ ok: true }));
    return true;
  }

  if (message.type === 'cw2:open-panel') {
    if (sender.tab && sender.tab.id) chrome.sidePanel.open({ tabId: sender.tab.id }).catch(() => {});
    sendResponse({ ok: true });
    return true;
  }
  return undefined;
});
