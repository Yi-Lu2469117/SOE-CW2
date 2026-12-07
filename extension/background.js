chrome.runtime.onInstalled.addListener(() => {
  chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true });
});

let buffer = [];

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
