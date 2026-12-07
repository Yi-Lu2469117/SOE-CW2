chrome.runtime.onInstalled.addListener(() => {
  chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true });
});

let buffer = [];

function normalizeXml(message) {
  return {
    id: String(message.id || Date.now()),
    root: String(message.root || 'document'),
    text: String(message.text || ''),
    url: String(message.url || ''),
    at: String(message.at || new Date().toISOString())
  };
}

function normalizeMessage(message) {
  return {
    id: String(message.id || Date.now()),
    role: String(message.role || 'assistant'),
    text: String(message.text || ''),
    url: String(message.url || ''),
    at: String(message.at || new Date().toISOString())
  };
}

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  if (message && message.type === 'cw2:operation') {
    const event = {
      id: Date.now() + '-' + Math.random().toString(16).slice(2),
      at: new Date().toISOString(),
      label: String(message.label || '').slice(0, 120),
      fr: String(message.fr || 'unmapped'),
      method: String(message.method || ''),
      page: sender.tab ? sender.tab.url : 'unknown'
    };
    buffer.push(event);
    buffer = buffer.slice(-200);
    chrome.storage.session.set({ cw2_events: buffer });
    sendResponse({ ok: true, event });
    return true;
  }

  if (message && message.type === 'cw2:xml') {
    const item = normalizeXml(message);
    chrome.storage.session.get('cw2_xml', (data) => {
      const list = (data.cw2_xml || []).filter((entry) => entry.id !== item.id);
      list.push(item);
      const next = list.slice(-20);
      chrome.storage.session.set({ cw2_xml: next }, () => {
        sendResponse({ ok: true, item, count: next.length });
      });
    });
    return true;
  }

  if (message && message.type === 'cw2:message') {
    const item = normalizeMessage(message);
    chrome.storage.session.get('cw2_messages', (data) => {
      const list = (data.cw2_messages || []).filter((entry) => entry.id !== item.id);
      list.push(item);
      const next = list.slice(-120);
      chrome.storage.session.set({ cw2_messages: next }, () => {
        sendResponse({ ok: true, item, count: next.length });
      });
    });
    return true;
  }

  if (message && message.type === 'cw2:get-messages') {
    chrome.storage.session.get('cw2_messages', (data) => {
      sendResponse({ ok: true, items: data.cw2_messages || [] });
    });
    return true;
  }

  if (message && message.type === 'cw2:clear-messages') {
    chrome.storage.session.set({ cw2_messages: [] }, () => sendResponse({ ok: true }));
    return true;
  }

  if (message && message.type === 'cw2:get-xml') {
    chrome.storage.session.get('cw2_xml', (data) => {
      sendResponse({ ok: true, items: data.cw2_xml || [] });
    });
    return true;
  }

  if (message && message.type === 'cw2:clear-xml') {
    chrome.storage.session.set({ cw2_xml: [] }, () => sendResponse({ ok: true }));
    return true;
  }

  if (message && message.type === 'cw2:open-panel') {
    if (sender.tab && sender.tab.id) {
      chrome.sidePanel.open({ tabId: sender.tab.id }).catch(() => {});
    }
    sendResponse({ ok: true });
    return true;
  }
  if (message && message.type === 'cw2:get-events') {
    chrome.storage.session.get('cw2_events', (data) => {
      sendResponse({ ok: true, events: data.cw2_events || [] });
    });
    return true;
  }
  if (message && message.type === 'cw2:clear-events') {
    buffer = [];
    chrome.storage.session.set({ cw2_events: [] });
    sendResponse({ ok: true });
    return true;
  }
  return undefined;
});
