"""Self-contained HTML/CSS/JS for the fromm archive viewer.

Three screens managed by hash routing (#/rooms, #/rooms/<slug>, #/rooms/<slug>/media):
- Room list
- Chat timeline  
- Media gallery (separate screen, press back to return to chat)

State is preserved across refreshes via URL hash + localStorage for settings.
"""

INDEX_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#121315">
<title>fromm archive</title>
<style>
  :root {
    --primary: #fa5571; --bg: #121315; --surface-1: #17181b; --surface-2: #26282e; --surface-3: #36383f;
    --text-strong: #eaeaed; --text-1: #dfe0e3; --text-2: #cacbd0; --text-3: #a2a4ac; --text-5: #575a63;
    --line: #2a2c33; --bubble-fan: #fa5571; --bubble-fan-text: #ffffff;
    --bubble-star: #26282e; --bubble-star-text: #eaeaed;
    --safe-top: env(safe-area-inset-top, 0px); --safe-bottom: env(safe-area-inset-bottom, 0px);
  }
  body.light-mode {
    --bg: #ffffff; --surface-1: #f7f7f8; --surface-2: #efeef0; --surface-3: #e2e0e4;
    --text-strong: #1a1a1f; --text-1: #2a2a32; --text-2: #54585f; --text-3: #7a7e88;
    --text-5: #a0a4ad; --line: #e0dde3; --bubble-star: #f0eef1; --bubble-star-text: #1a1a1f;
  }
  * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
  html, body { height: 100%; margin: 0; }
  body {
    background: var(--bg); color: var(--text-1);
    font: 15px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, "Noto Sans CJK JP", "Noto Sans CJK KR", sans-serif;
    -webkit-font-smoothing: antialiased; overscroll-behavior: none;
  }
  .app { max-width: 900px; margin: 0 auto; height: 100vh; height: 100dvh; display: flex; flex-direction: column; }

  /* ===== Top bar (shared) ===== */
  .topbar {
    display: flex; align-items: center; gap: 4px;
    padding: calc(10px + var(--safe-top)) 8px 8px;
    background: var(--surface-1); border-bottom: 1px solid var(--line);
    flex-shrink: 0;
  }
  .topbar-btn {
    background: none; border: none; color: var(--text-2);
    width: 38px; height: 38px; flex-shrink: 0;
    display: flex; align-items: center; justify-content: center;
    cursor: pointer; border-radius: 8px; padding: 0; transition: background 0.1s;
  }
  .topbar-btn:hover { background: var(--surface-2); }
  .topbar-btn svg { width: 22px; height: 22px; }
  .topbar-btn.back { color: var(--primary); }
  .topbar-title {
    flex: 1; text-align: center; font-weight: 700; font-size: 16px; color: var(--text-strong);
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap; padding: 0 4px;
  }
  .topbar-sub { font-size: 12px; color: var(--text-5); font-weight: 400; }

  /* Search bar */
  .search-bar, .date-bar {
    display: none; align-items: center; gap: 8px; padding: 6px 12px;
    background: var(--surface-1); border-bottom: 1px solid var(--line); flex-shrink: 0;
  }
  .search-bar.open, .date-bar.open { display: flex; }
  .date-bar input[type="date"] {
    flex: 1; background: var(--surface-2); border: 1px solid var(--line);
    border-radius: 8px; padding: 8px 12px; color: var(--text-1); font: inherit; font-size: 15px;
    color-scheme: dark;
  }
  .date-bar input[type="date"]:focus { outline: none; border-color: var(--primary); }
  .search-bar input {
    flex: 1; background: var(--surface-2); border: 1px solid var(--line);
    border-radius: 8px; padding: 8px 12px; color: var(--text-1); font: inherit; font-size: 15px;
  }
  .search-bar input:focus { outline: none; border-color: var(--primary); }

  /* ===== Screen management ===== */
  .screen { display: none; flex: 1; flex-direction: column; min-height: 0; }
  .screen.active { display: flex; }

  /* ===== Room list ===== */
  .room-list { flex: 1; overflow-y: auto; padding: 6px 0; }
  .room-item {
    display: flex; align-items: center; gap: 12px; padding: 11px 16px;
    cursor: pointer; border: none; background: none; width: 100%; text-align: left;
    font: inherit; color: inherit; transition: background 0.1s;
  }
  .room-item:hover, .room-item:active { background: var(--surface-2); }
  .room-item img.avatar, .room-item .avatar-fallback {
    width: 44px; height: 44px; border-radius: 50%; object-fit: cover; background: var(--surface-3); flex: 0 0 44px;
  }
  .room-item .avatar-fallback { display: flex; align-items: center; justify-content: center; color: var(--text-3); font-size: 18px; }
  .room-item .info { min-width: 0; flex: 1; }
  .room-item .name { font-weight: 600; font-size: 14px; color: var(--text-strong); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .room-item .count { color: var(--text-5); font-size: 12px; margin-top: 1px; }
  .settings-btn {
    display: flex; align-items: center; gap: 10px; padding: 12px 16px; cursor: pointer;
    border: none; background: none; width: 100%; text-align: left; font: inherit; color: var(--text-1); font-size: 14px;
    border-top: 1px solid var(--line); flex-shrink: 0;
  }
  .settings-btn:hover { background: var(--surface-2); }
  .settings-btn svg { width: 20px; height: 20px; color: var(--text-3); flex-shrink: 0; }

  /* ===== Messages ===== */
  .messages { flex: 1; overflow-y: auto; overscroll-behavior: contain; padding: 16px 0 calc(20px + var(--safe-bottom)); }
  .messages-inner { max-width: 720px; margin: 0 auto; padding: 0 16px; }
  .empty { color: var(--text-5); text-align: center; padding: 60px 20px; }
  .day-sep { display: flex; align-items: center; gap: 12px; margin: 20px 0 12px; }
  .day-sep::before, .day-sep::after { content: ""; flex: 1; height: 1px; background: var(--line); }
  .day-sep span { color: var(--text-5); font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px; }
  .row { display: flex; margin: 4px 0; gap: 8px; align-items: flex-end; }
  .row.star { flex-direction: row; }
  .row.fan { flex-direction: row-reverse; }
  .avatar-slot { flex: 0 0 36px; width: 36px; height: 36px; }
  .avatar-slot img { width: 36px; height: 36px; border-radius: 50%; object-fit: cover; background: var(--surface-3); }
  .row.fan .avatar-slot { display: none; }
  .col { max-width: 76%; min-width: 0; }
  .row.star .col { display: flex; flex-direction: column; align-items: flex-start; }
  .row.fan .col { display: flex; flex-direction: column; align-items: flex-end; }
  .sender-name { font-size: 11px; color: var(--text-3); margin: 0 4px 3px; font-weight: 500; }
  .row.fan .sender-name { display: none; }
  .bubble-row { display: flex; align-items: flex-end; gap: 6px; }
  .row.fan .bubble-row { flex-direction: row-reverse; }
  .bubble {
    display: inline-block; padding: 9px 13px; border-radius: 18px;
    word-wrap: break-word; word-break: break-word; overflow-wrap: anywhere;
    max-width: 100%; font-size: 15px; line-height: 1.45;
  }
  .row.star .bubble { background: var(--bubble-star); color: var(--bubble-star-text); border-bottom-left-radius: 4px; }
  .row.fan .bubble { background: var(--bubble-fan); color: var(--bubble-fan-text); border-bottom-right-radius: 4px; }
  .time { font-size: 10px; color: var(--text-5); margin: 3px 4px 0; flex: 0 0 auto; align-self: flex-end; padding-bottom: 2px; }
  .deleted { font-style: italic; color: var(--text-3); }
  .nick-tag { color: var(--primary); font-weight: 600; }
  .bubble img.media, .bubble video.media { max-width: 240px; max-height: 320px; border-radius: 12px; display: block; margin: -2px -4px; cursor: pointer; object-fit: cover; }
  .bubble audio { width: 220px; max-width: 100%; }
  .voice-label { color: var(--primary); font-size: 13px; margin-bottom: 4px; }
  .emoticon { max-width: 110px; max-height: 110px; vertical-align: middle; }
  .reply-quote { border-left: 3px solid var(--primary); padding: 4px 8px; margin: 2px 0 6px; background: rgba(250,85,113,0.08); border-radius: 4px; font-size: 13px; color: var(--text-3); overflow: hidden; text-overflow: ellipsis; }

  /* ===== Media gallery screen ===== */
  .media-filter { display: flex; gap: 8px; padding: 10px 16px; overflow-x: auto; border-bottom: 1px solid var(--line); flex-shrink: 0; }
  .tab-btn { background: none; border: none; color: var(--text-3); font: inherit; font-size: 13px; font-weight: 600; padding: 6px 14px; border-radius: 8px; cursor: pointer; white-space: nowrap; transition: all 0.15s; }
  .tab-btn.active { background: var(--surface-3); color: var(--text-strong); }
  .media-grid {
    flex: 1; overflow-y: auto; padding: 12px 16px calc(20px + var(--safe-bottom));
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(100px, 1fr));
    grid-auto-rows: min-content;
    gap: 8px;
    align-content: start;
    background: var(--bg);
  }
  .media-grid .empty { grid-column: 1/-1; }
  .media-item {
    position: relative; width: 100%; padding-bottom: 100%;
    overflow: hidden; border-radius: 10px; background: var(--surface-2); cursor: pointer;
  }
  .media-item > img, .media-item > video { position: absolute; top: 0; left: 0; width: 100%; height: 100%; }
  .media-item img, .media-item video { width: 100%; height: 100%; object-fit: cover; }
  .media-item .media-badge { position: absolute; bottom: 4px; left: 4px; background: rgba(0,0,0,0.7); color: #fff; font-size: 9px; padding: 2px 5px; border-radius: 4px; }
  .media-item .play-icon { position: absolute; inset: 0; display: flex; align-items: center; justify-content: center; color: #fff; font-size: 28px; pointer-events: none; }
  .media-item.audio .audio-icon {
    position: absolute; top: 50%; left: 50%; transform: translate(-50%, -50%);
    color: var(--text-3); font-size: 24px; z-index: 0;
  }

  /* ===== Settings modal ===== */
  .modal-overlay { position: fixed; inset: 0; background: rgba(0,0,0,0.6); display: none; align-items: center; justify-content: center; z-index: 60; backdrop-filter: blur(4px); }
  .modal-overlay.open { display: flex; }
  .modal { background: var(--surface-1); border-radius: 16px; width: 90%; max-width: 380px; max-height: 80vh; overflow-y: auto; border: 1px solid var(--line); }
  .modal-header { padding: 20px 20px 12px; border-bottom: 1px solid var(--line); display: flex; align-items: center; justify-content: space-between; }
  .modal-header h2 { margin: 0; font-size: 18px; font-weight: 700; color: var(--text-strong); }
  .close-btn { background: none; border: none; color: var(--text-3); font-size: 24px; cursor: pointer; padding: 0 4px; line-height: 1; }
  .modal-body { padding: 16px 20px 24px; }
  .setting-row { display: flex; align-items: center; justify-content: space-between; padding: 14px 0; border-bottom: 1px solid var(--line); }
  .setting-row:last-child { border-bottom: none; }
  .setting-label { font-size: 15px; color: var(--text-1); }
  .setting-desc { font-size: 12px; color: var(--text-5); margin-top: 2px; }
  .toggle { position: relative; width: 44px; height: 26px; flex-shrink: 0; background: var(--surface-3); border-radius: 13px; cursor: pointer; transition: background 0.2s; }
  .toggle.on { background: var(--primary); }
  .toggle::after { content: ''; position: absolute; top: 3px; left: 3px; width: 20px; height: 20px; border-radius: 50%; background: #fff; transition: transform 0.2s; }
  .toggle.on::after { transform: translateX(18px); }
  .setting-input { background: var(--surface-2); border: 1px solid var(--line); border-radius: 8px; padding: 8px 12px; color: var(--text-1); font: inherit; font-size: 14px; width: 160px; text-align: right; }
  .setting-input:focus { outline: none; border-color: var(--primary); }
  .setting-input::placeholder { color: var(--text-5); }
  .theme-select { background: var(--surface-2); border: 1px solid var(--line); border-radius: 8px; padding: 8px 12px; color: var(--text-1); font: inherit; font-size: 14px; cursor: pointer; }

  /* ===== Lightbox ===== */
  .lightbox { position: fixed; inset: 0; background: rgba(0,0,0,0.7); display: none; align-items: center; justify-content: center; z-index: 80; cursor: zoom-out; padding: 20px; backdrop-filter: blur(4px); }
  .lightbox.open { display: flex; }
  .lightbox img, .lightbox video { max-width: 90vw; max-height: 85vh; object-fit: contain; border-radius: 6px; }
  .lightbox-hint { position: fixed; bottom: 20px; left: 50%; transform: translateX(-50%); color: rgba(255,255,255,0.6); font-size: 13px; pointer-events: none; }
</style>
</head>
<body>
<div class="app">
  <!-- Room list screen -->
  <div class="screen" id="screen-rooms">
    <div class="topbar">
      <div class="topbar-title">fromm archive</div>
      <button class="topbar-btn" onclick="openSettings()" aria-label="Settings" style="margin-left:auto">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>
      </button>
    </div>
    <div class="room-list" id="room-list"></div>
  </div>

  <!-- Chat screen -->
  <div class="screen" id="screen-chat">
    <div class="topbar">
      <button class="topbar-btn back" onclick="navigate('rooms')" aria-label="Back">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="15 18 9 12 15 6"/></svg>
      </button>
      <div class="topbar-title" id="chat-title"></div>
      <button class="topbar-btn" onclick="toggleSearch()" aria-label="Search">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
      </button>
      <button class="topbar-btn" onclick="toggleDatePicker()" aria-label="Date">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="18" rx="2" ry="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/></svg>
      </button>
      <button class="topbar-btn" onclick="navigate('media', currentRoom?.slug)" aria-label="Media">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"/><circle cx="8.5" cy="8.5" r="1.5"/><polyline points="21 15 16 10 5 21"/></svg>
      </button>
    </div>
    <div class="date-bar" id="date-bar">
      <input type="date" id="date-picker" onchange="jumpToDate(this.value)">
      <button class="topbar-btn" onclick="clearDateFilter()" aria-label="Clear date">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
      </button>
    </div>
    <div class="search-bar" id="search-bar">
      <input type="text" id="search-input" placeholder="Search messages..." oninput="doSearch(this.value)">
      <button class="topbar-btn" onclick="toggleSearch()" aria-label="Close">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
      </button>
    </div>
    <div class="messages" id="messages"></div>
  </div>

  <!-- Media screen -->
  <div class="screen" id="screen-media">
    <div class="topbar">
      <button class="topbar-btn back" onclick="navigate('chat', currentRoom?.slug)" aria-label="Back">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="15 18 9 12 15 6"/></svg>
      </button>
      <div class="topbar-title">Media</div>
    </div>
    <div class="media-filter" id="media-filter"></div>
    <div class="media-grid" id="media-grid"></div>
  </div>
</div>

<!-- Settings modal -->
<div class="modal-overlay" id="settings-modal" onclick="if(event.target===this)closeSettings()">
  <div class="modal">
    <div class="modal-header"><h2>Settings</h2><button class="close-btn" onclick="closeSettings()">&times;</button></div>
    <div class="modal-body">
      <div class="setting-row"><div><div class="setting-label">Theme</div><div class="setting-desc">Dark, light, or system</div></div>
        <select class="theme-select" id="setting-theme" onchange="setTheme(this.value)"><option value="dark">Dark</option><option value="light">Light</option><option value="system">System</option></select></div>
      <div class="setting-row"><div><div class="setting-label">Show my messages</div><div class="setting-desc">Display fan-sent messages</div></div>
        <div class="toggle on" id="setting-show-fan" onclick="toggleSetting('show-fan')"></div></div>
      <div class="setting-row"><div><div class="setting-label">Override my name</div><div class="setting-desc">Custom display name for your messages</div></div>
        <input type="text" class="setting-input" id="setting-fan-name" placeholder="use account nick" oninput="setFanNameOverride(this.value)"></div>
      <div class="setting-row"><div><div class="setting-label">Nickname substitution</div><div class="setting-desc">Show fan name in artist mentions</div></div>
        <div class="toggle on" id="setting-nick-sub" onclick="toggleSetting('nick-sub')"></div></div>
    </div>
  </div>
</div>

<!-- Lightbox -->
<div class="lightbox" id="lightbox"><div id="lightbox-content"></div><div class="lightbox-hint">tap anywhere to close</div></div>

<script>
// ===== State =====
let settings = JSON.parse(localStorage.getItem('fromm-settings') || '{}');
if (settings.showFan === undefined) settings.showFan = true;
if (settings.nickSub === undefined) settings.nickSub = true;
let rooms = [];
let currentRoom = null;
let currentMessages = [];
let mediaCache = {};
let searchActive = false;
let hasMoreMessages = false;
let oldestTimestamp = null;
let loadingMoreMessages = false;
let hasNewerMessages = false;
let newestTimestamp = null;
let suppressScrollToBottom = false;  // set during date jumps
let jumpInProgress = false;  // suppress scroll pagination during date jump
let scrollPositions = {}; // preserve scroll per room/screen

// ===== Settings =====
function saveSettings() { localStorage.setItem('fromm-settings', JSON.stringify(settings)); }
function applyTheme() {
  const t = settings.theme || 'dark';
  const r = t === 'system' ? (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light') : t;
  document.body.classList.toggle('light-mode', r === 'light');
  document.querySelector('meta[name="theme-color"]').setAttribute('content', r === 'light' ? '#ffffff' : '#121315');
}
function openSettings() {
  document.getElementById('setting-theme').value = settings.theme || 'dark';
  document.getElementById('setting-fan-name').value = settings.fanNameOverride || '';
  updateToggleUI();
  document.getElementById('settings-modal').classList.add('open');
}
function closeSettings() { document.getElementById('settings-modal').classList.remove('open'); }
function setTheme(t) { settings.theme = t; saveSettings(); applyTheme(); }
function toggleSetting(key) {
  const map = {'show-fan':'showFan','nick-sub':'nickSub'};
  settings[map[key]] = !settings[map[key]]; saveSettings(); updateToggleUI();
  if (currentMessages.length) rerenderChat();
}
function setFanNameOverride(v) { settings.fanNameOverride = v; saveSettings(); if (currentMessages.length) rerenderChat(); }
function updateToggleUI() {
  const map = {'show-fan':'showFan','nick-sub':'nickSub'};
  for (const [el, sk] of Object.entries(map)) { const e = document.getElementById('setting-'+el); if (e) e.classList.toggle('on', settings[sk] !== false); }
}
applyTheme();
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => { if ((settings.theme||'dark')==='system') applyTheme(); });

// ===== Routing (hash-based, survives refresh) =====
function navigate(screen, slug) {
  if (screen === 'rooms') { location.hash = '#/rooms'; }
  else if (screen === 'chat' && slug) { location.hash = `#/rooms/${slug}`; }
  else if (screen === 'media' && slug) { location.hash = `#/rooms/${slug}/media`; }
}
function parseHash() {
  const h = location.hash.slice(1);
  const m = h.match(/^\/rooms\/([^/]+)(\/media)?$/);
  if (m) return { screen: m[2] ? 'media' : 'chat', slug: decodeURIComponent(m[1]) };
  return { screen: 'rooms', slug: null };
}
function showScreen(name) {
  document.querySelectorAll('.screen').forEach(s => s.classList.remove('active'));
  document.getElementById('screen-' + name).classList.add('active');
}

async function route() {
  const route = parseHash();
  if (route.screen === 'rooms') {
    showScreen('rooms');
    // Restore scroll
    const list = document.getElementById('room-list');
    if (scrollPositions.rooms) list.scrollTop = scrollPositions.rooms;
  } else if (route.screen === 'chat') {
    showScreen('chat');
    if (!currentRoom || currentRoom.slug !== route.slug) {
      await loadRoom(route.slug);
    }
    setupScrollPagination();
    const wasNewRoom = !scrollPositions['chat-' + route.slug];
    rerenderChat(false);
    // Scroll to bottom (newest) or restore saved position
    const target = wasNewRoom ? 'bottom' : scrollPositions['chat-' + route.slug];
    // Scroll to bottom in multiple passes because images/media load async
    // and change scrollHeight after the initial render.
    if (target === 'bottom' && !suppressScrollToBottom) {
      for (const delay of [50, 200, 600, 1500]) {
        setTimeout(() => {
          const el = document.getElementById('messages');
          if (el) el.scrollTop = el.scrollHeight;
        }, delay);
      }
    } else if (target === 'bottom' && suppressScrollToBottom) {
      // Date jump: scroll to TOP (oldest) instead
      for (const delay of [50, 200, 600]) {
        setTimeout(() => {
          const el = document.getElementById('messages');
          if (el) el.scrollTop = 0;
        }, delay);
      }
    } else {
      setTimeout(() => {
        const el = document.getElementById('messages');
        if (el) el.scrollTop = target;
      }, 200);
    }
  } else if (route.screen === 'media') {
    showScreen('media');
    if (!currentRoom || currentRoom.slug !== route.slug) {
      await loadRoom(route.slug);
    }
    await loadMedia(route.slug);
  }
}

// Save scroll when leaving a screen
function saveScroll() {
  const r = parseHash();
  if (r.screen === 'rooms') scrollPositions.rooms = document.getElementById('room-list').scrollTop;
  else if (r.screen === 'chat') scrollPositions['chat-' + r.slug] = document.getElementById('messages').scrollTop;
}
window.addEventListener('hashchange', () => { saveScroll(); route(); });
window.addEventListener('beforeunload', saveScroll);

// ===== Load rooms =====
async function loadRooms() {
  const res = await fetch('/api/rooms');
  const data = await res.json();
  rooms = data.rooms;
  document.querySelector('#screen-rooms .topbar-title').textContent = `fromm archive \u00b7 ${rooms.length} rooms`;
  const list = document.getElementById('room-list');
  list.innerHTML = '';
  for (const room of rooms) {
    const btn = document.createElement('button');
    btn.className = 'room-item';
    const profile = room.hostProfileUrl
      ? `<img class="avatar" src="${esc(room.hostProfileUrl)}" alt="" onerror="this.style.display='none';this.nextElementSibling.style.display='flex'"><span class="avatar-fallback" style="display:none">${initial(room.label)}</span>`
      : `<span class="avatar-fallback">${initial(room.label)}</span>`;
    btn.innerHTML = `${profile}<div class="info"><div class="name">${esc(room.label)}</div><div class="count">${room.messageCount.toLocaleString()} messages</div></div>`;
    btn.onclick = () => navigate('chat', room.slug);
    list.appendChild(btn);
  }
  // Route after rooms are loaded
  route();
}

// ===== Load room data =====
async function loadRoom(slug) {
  const room = rooms.find(r => r.slug === slug);
  if (!room) { navigate('rooms'); return; }
  currentRoom = room;
  document.getElementById('chat-title').textContent = room.label;
  // Load only the newest page
  const res = await fetch(`/api/rooms/${encodeURIComponent(slug)}/messages?limit=100`);
  const data = await res.json();
  currentMessages = data.messages || [];
  hasMoreMessages = data.hasMore || false;
  oldestTimestamp = data.oldestTimestamp || null;
  loadingMoreMessages = false;
  hasNewerMessages = false;  // normal entry starts at newest
  delete mediaCache[slug];
}

let searchResults = null; // null = no active server search, array = results
let searchDebounce = null;

async function rerenderChat(scrollToBottom = true) {
  const messagesEl = document.getElementById('messages');
  const q = searchActive ? (document.getElementById('search-input').value || '').toLowerCase().trim() : '';

  if (q && currentRoom) {
    // Server-side search across full history
    messagesEl.innerHTML = '<div class="empty">searching...</div>';
    clearTimeout(searchDebounce);
    const query = q;
    searchDebounce = setTimeout(async () => {
      const res = await fetch(`/api/rooms/${encodeURIComponent(currentRoom.slug)}/search?q=${encodeURIComponent(query)}`);
      const data = await res.json();
      if (data.totalMatches !== undefined) {
        searchResults = data.messages;
        const inner = document.createElement('div'); inner.className = 'messages-inner';
        const info = document.createElement('div');
        info.className = 'empty'; info.style.padding = '12px'; info.style.fontSize = '12px';
        info.textContent = `${data.totalMatches} match${data.totalMatches===1?'':'es'}${data.truncated ? ' (showing first 500)' : ''}`;
        inner.appendChild(info);
        let lastDay = null;
        for (const msg of searchResults) {
          if (!settings.showFan && msg.userType === 'fan') continue;
          const day = dayLabel(msg.createdAt);
          if (day && day !== lastDay) { const s=document.createElement('div'); s.className='day-sep'; s.innerHTML=`<span>${day}</span>`; inner.appendChild(s); lastDay=day; }
          inner.appendChild(renderRow(msg, currentRoom));
        }
        messagesEl.innerHTML = ''; messagesEl.appendChild(inner);
        setTimeout(() => { messagesEl.scrollTop = 0; }, 50); // newest first at top
      }
    }, 300);
  } else {
    // Normal view: use paginated currentMessages
    searchResults = null;
    let msgs = currentMessages;
    if (!settings.showFan) msgs = msgs.filter(m => m.userType !== 'fan');
    renderMessages(msgs, messagesEl, currentRoom);
    if (scrollToBottom && !suppressScrollToBottom) {
      const forceBottom = () => { messagesEl.scrollTop = messagesEl.scrollHeight; };
      forceBottom();
      for (const d of [50, 200, 600]) setTimeout(forceBottom, d);
    }
  }
}

async function loadMoreMessages() {
  if (loadingMoreMessages || !hasMoreMessages || !currentRoom) return;
  loadingMoreMessages = true;
  const messagesEl = document.getElementById('messages');
  const prevScrollHeight = messagesEl.scrollHeight;
  const prevScrollTop = messagesEl.scrollTop;

  const res = await fetch(`/api/rooms/${encodeURIComponent(currentRoom.slug)}/messages?limit=100&before=${encodeURIComponent(oldestTimestamp)}`);
  const data = await res.json();
  const older = data.messages || [];
  if (older.length) {
    currentMessages = [...older, ...currentMessages];
    hasMoreMessages = data.hasMore || false;
    oldestTimestamp = data.oldestTimestamp || null;
  } else {
    hasMoreMessages = false;
  }

  // Re-render but preserve scroll position (we added content above)
  rerenderChat(false);
  requestAnimationFrame(() => {
    const newScrollHeight = messagesEl.scrollHeight;
    messagesEl.scrollTop = prevScrollTop + (newScrollHeight - prevScrollHeight);
  });
  loadingMoreMessages = false;
}

async function loadNewerMessages() {
  if (loadingMoreMessages || !hasNewerMessages || !currentRoom || !newestTimestamp) return;
  loadingMoreMessages = true;
  const messagesEl = document.getElementById('messages');
  const prevScrollHeight = messagesEl.scrollHeight;
  const prevScrollTop = messagesEl.scrollTop;

  // Fetch messages newer than our newest, using 'before' from the end of the room
  // Actually we need messages AFTER newestTimestamp. The API doesn't have an 'after'
  // param, so we fetch with findStartAt and take the ones we don't have yet.
  const res = await fetch(`/api/rooms/${encodeURIComponent(currentRoom.slug)}/messages?limit=100&after=${encodeURIComponent(newestTimestamp)}`);
  const data = await res.json();
  const newer = (data.messages || []).filter(m => m.createdAt > newestTimestamp);
  if (newer.length) {
    currentMessages = [...currentMessages, ...newer];
    hasNewerMessages = data.hasMore || false;
    newestTimestamp = currentMessages[currentMessages.length - 1].createdAt;
  } else {
    hasNewerMessages = false;
  }

  rerenderChat(false);
  requestAnimationFrame(() => {
    const newScrollHeight = messagesEl.scrollHeight;
    messagesEl.scrollTop = prevScrollTop;
  });
  loadingMoreMessages = false;
}

function setupScrollPagination() {
  const messagesEl = document.getElementById('messages');
  messagesEl.onscroll = () => {
    if (searchActive || jumpInProgress) return;
    const el = messagesEl;
    // Load older messages when scrolled near top
    if (el.scrollTop < 100 && !loadingMoreMessages && hasMoreMessages) {
      loadMoreMessages();
    }
    // Load newer messages when scrolled near bottom (after a date jump)
    if (dateFilter && el.scrollTop + el.clientHeight >= el.scrollHeight - 100 && !loadingMoreMessages && hasNewerMessages) {
      loadNewerMessages();
    }
  };
}

// ===== Search =====
function toggleSearch() {
  searchActive = !searchActive;
  document.getElementById('search-bar').classList.toggle('open', searchActive);
  document.getElementById('search-input').value = '';
  if (searchActive) document.getElementById('search-input').focus();
  rerenderChat();
}
function doSearch(q) { rerenderChat(); }
function closeSearch() {
  searchActive = false;
  document.getElementById('search-bar').classList.remove('open');
  document.getElementById('search-input').value = '';
}

// ===== Media screen =====
async function loadMedia(slug) {
  const grid = document.getElementById('media-grid');
  const filter = document.getElementById('media-filter');
  if (!mediaCache[slug]) {
    grid.innerHTML = '<div class="empty">loading...</div>';
    filter.innerHTML = '';
    const res = await fetch(`/api/rooms/${encodeURIComponent(slug)}/media`);
    const data = await res.json();
    mediaCache[slug] = data.media || [];
  }
  renderMediaScreen(mediaCache[slug]);
}
function renderMediaScreen(items) {
  const filterEl = document.getElementById('media-filter');
  const gridEl = document.getElementById('media-grid');
  if (!items.length) { filterEl.innerHTML=''; gridEl.innerHTML='<div class="empty">No media in this room.</div>'; return; }
  const types = ['all','image','video','sound','emoticon'];
  const counts = {}; for (const it of items) counts[it.type] = (counts[it.type]||0)+1;
  const visible = types.filter(t => t==='all' || counts[t]);
  filterEl.innerHTML = '';
  for (const t of visible) {
    const btn = document.createElement('button');
    btn.className = 'tab-btn' + (t==='all'?' active':'');
    btn.textContent = t==='all' ? `All (${items.length})` : `${t} (${counts[t]||0})`;
    btn.onclick = () => { filterEl.querySelectorAll('.tab-btn').forEach(b=>b.classList.remove('active')); btn.classList.add('active'); renderItems(t==='all'?items:items.filter(i=>i.type===t)); };
    filterEl.appendChild(btn);
  }
  function renderItems(list) { gridEl.innerHTML=''; for (const it of list) gridEl.appendChild(renderMediaItem(it)); }
  renderItems(items);
}
function renderMediaItem(item) {
  const div = document.createElement('div');
  div.className = 'media-item' + (item.type==='sound'?' audio':'');
  if (item.type==='image' || item.type==='emoticon') {
    const img = document.createElement('img'); img.src=item.url; img.loading='lazy'; img.alt='';
    img.onclick = () => openLightbox(item.url,'image'); div.appendChild(img);
    const b=document.createElement('div'); b.className='media-badge'; b.textContent=dayLabel(item.createdAt)||''; div.appendChild(b);
  } else if (item.type==='video') {
    if (item.thumbnailUrl) { const img=document.createElement('img'); img.src=item.thumbnailUrl; img.loading='lazy'; img.alt=''; div.appendChild(img); }
    const p=document.createElement('div'); p.className='play-icon'; p.textContent='\u25B6'; div.appendChild(p);
    div.onclick=()=>openLightbox(item.url,'video');
    const b=document.createElement('div'); b.className='media-badge'; b.textContent=dayLabel(item.createdAt)||''; div.appendChild(b);
  } else if (item.type==='sound') {
    const icon=document.createElement('div'); icon.className='audio-icon'; icon.textContent='\u{1F3A4}'; div.appendChild(icon);
    const b=document.createElement('div'); b.className='media-badge'; b.textContent=dayLabel(item.createdAt)||''; div.appendChild(b);
    div.onclick=()=>openLightbox(item.url,'audio');
  }
  return div;
}

// ===== Render messages =====
function renderMessages(messages, container, room) {
  if (!messages.length) { container.innerHTML = `<div class="empty">No messages.</div>`; return; }
  const inner = document.createElement('div'); inner.className = 'messages-inner';
  let lastDay = null;
  for (const msg of messages) {
    const day = dayLabel(msg.createdAt);
    if (day && day !== lastDay) { const s=document.createElement('div'); s.className='day-sep'; s.innerHTML=`<span>${day}</span>`; inner.appendChild(s); lastDay=day; }
    inner.appendChild(renderRow(msg, room));
  }
  container.innerHTML = ''; container.appendChild(inner);
  if (hasMoreMessages) {
    const hint = document.createElement('div');
    hint.style.cssText = 'text-align:center;padding:12px;color:var(--text-5);font-size:12px';
    hint.textContent = loadingMoreMessages ? 'loading older messages...' : '↑ scroll up for older';
    container.insertBefore(hint, container.firstChild);
  }
}
function renderRow(msg, room) {
  const isStar = msg.userType==='star' || msg.userType==='star_welcome';
  const row = document.createElement('div'); row.className='row ' + (isStar?'star':'fan');
  if (isStar) {
    const slot=document.createElement('div'); slot.className='avatar-slot';
    if (room && room.hostProfileUrl) { const img=document.createElement('img'); img.src=room.hostProfileUrl; img.alt=''; img.onerror=()=>{slot.innerHTML='';}; slot.appendChild(img); }
    row.appendChild(slot);
  }
  const col=document.createElement('div'); col.className='col';
  if (isStar) { const n=document.createElement('div'); n.className='sender-name'; n.textContent=(room&&room.hostNick)||room&&room.label||'Arti'; col.appendChild(n); }
  const br=document.createElement('div'); br.className='bubble-row';
  const bubble=document.createElement('div'); bubble.className='bubble'; bubble.appendChild(renderBody(msg)); br.appendChild(bubble);
  const time=document.createElement('div'); time.className='time'; time.textContent=timeLabel(msg.createdAt); br.appendChild(time);
  col.appendChild(br); row.appendChild(col);
  return row;
}
function renderBody(msg) {
  const frag=document.createDocumentFragment();
  if (msg.mentionedMessage) { const q=document.createElement('div'); q.className='reply-quote'; if(msg.mentionedMessage.deletedAt){q.classList.add('deleted');q.textContent='Deleted message.';}else q.textContent=msg.mentionedMessage.content||''; frag.appendChild(q); }
  if (msg.deletedAt) { const s=document.createElement('span'); s.className='deleted'; s.textContent='This message was deleted.'; frag.appendChild(s); return frag; }
  if (msg.type==='image') { const img=document.createElement('img'); img.className='media'; img.src=msg.contentUrl||msg.content; img.alt='image'; img.loading='lazy'; img.onclick=()=>openLightbox(msg.contentUrl||msg.content,'image'); frag.appendChild(img); return frag; }
  if (msg.type==='video') { const v=document.createElement('video'); v.className='media'; v.src=msg.contentUrl||msg.content; if(msg.thumbnailUrl)v.poster=msg.thumbnailUrl; v.controls=true; v.preload='metadata'; v.playsInline=true; frag.appendChild(v); return frag; }
  if (msg.type==='sound') { const w=document.createElement('div'); const l=document.createElement('div'); l.className='voice-label'; l.textContent=`Voice \u00b7 ${formatDuration(msg.runningTime)}`; w.appendChild(l); const a=document.createElement('audio'); a.controls=true; a.preload='metadata'; a.src=msg.contentUrl||msg.content; w.appendChild(a); frag.appendChild(w); return frag; }
  if (msg.emoticon && msg.emoticon.imageUrl) { const img=document.createElement('img'); img.className='emoticon'; img.src=msg.emoticon.imageUrl; img.alt='emoticon'; img.loading='lazy'; frag.appendChild(img); }
  if (msg.content) {
    let text = msg.content;
    if (msg.hasNick && settings.nickSub !== false) { const nick=settings.fanNameOverride||currentRoom?.fanNick; if(nick) text=`<span class="nick-tag">${esc(nick)}</span> ${esc(text)}`; else text=esc(text); }
    else text=esc(text);
    const span=document.createElement('span'); span.innerHTML=linkify(text); frag.appendChild(span);
  }
  return frag;
}

// ===== Lightbox =====
function openLightbox(src, type) {
  const lb=document.getElementById('lightbox'); const c=document.getElementById('lightbox-content');
  if(type==='video') c.innerHTML=`<video src="${esc(src)}" controls autoplay playsinline style="max-width:90vw;max-height:85vh;border-radius:6px"></video>`;
  else if(type==='audio') c.innerHTML=`<div style="text-align:center"><div style="color:#fff;font-size:48px;margin-bottom:12px">\u{1F3A4}</div><audio src="${esc(src)}" controls autoplay style="width:300px;max-width:90vw"></audio></div>`;
  else c.innerHTML=`<img src="${esc(src)}" alt="" style="max-width:90vw;max-height:85vh;border-radius:6px">`;
  lb.classList.add('open');
}
document.getElementById('lightbox').onclick=()=>{document.getElementById('lightbox').classList.remove('open');document.getElementById('lightbox-content').innerHTML='';};

// ===== Helpers =====
function initial(s){return [...(s||'?').trim()][0]||'?';}
function dayLabel(iso){if(!iso)return null;const d=new Date(iso);return isNaN(d)?null:d.toLocaleDateString(undefined,{year:'numeric',month:'short',day:'numeric'});}
function timeLabel(iso){if(!iso)return'';const d=new Date(iso);return isNaN(d)?'':d.toLocaleTimeString(undefined,{hour:'2-digit',minute:'2-digit',hour12:false});}
function formatDuration(sec){if(!sec||sec<=0)return'0:00';sec=Math.floor(sec);const m=Math.floor(sec/60),s=sec%60;return `${m}:${String(s).padStart(2,'0')}`;}
function esc(s){return String(s||'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function linkify(h){return h.replace(/(https?:\/\/[^\s<]+)/g,'<a href="$1" target="_blank" style="color:var(--primary)">$1</a>');}

// Start
// ===== Date picker =====
let dateFilter = null;

function toggleDatePicker() {
  const bar = document.getElementById('date-bar');
  if (bar.classList.contains('open')) {
    clearDateFilter();
  } else {
    closeSearch();
    bar.classList.add('open');
  }
}

async function jumpToDate(dateStr) {
  if (!dateStr || !currentRoom) return;
  dateFilter = dateStr;
  suppressScrollToBottom = true;
  jumpInProgress = true;
  const messagesEl = document.getElementById('messages');
  messagesEl.innerHTML = '<div class="empty">jumping...</div>';

  // Find the closest available date at or after the picked date
  const jumpRes = await fetch(`/api/rooms/${encodeURIComponent(currentRoom.slug)}/jump-date?date=${encodeURIComponent(dateStr)}`);
  const jumpData = await jumpRes.json();
  if (!jumpData.date) {
    messagesEl.innerHTML = '<div class="empty">No messages from ' + dateStr + ' onward.</div>';
    return;
  }

  // Fetch the first page of messages from that date onward
  // Use the day before as 'after' cursor so we get messages >= target date
  const targetDate = new Date(jumpData.date + 'T00:00:00.000Z');
  targetDate.setDate(targetDate.getDate() - 1);
  const afterISO = targetDate.toISOString();
  const res = await fetch(`/api/rooms/${encodeURIComponent(currentRoom.slug)}/messages?limit=100&after=${encodeURIComponent(afterISO)}`);
  const data = await res.json();
  let msgs = data.messages || [];
  if (!settings.showFan) msgs = msgs.filter(m => m.userType !== 'fan');

  currentMessages = msgs;
  hasMoreMessages = data.hasOlder || false;

  hasNewerMessages = data.hasNewer || false;
  oldestTimestamp = msgs.length ? msgs[0].createdAt : null;
  newestTimestamp = msgs.length ? msgs[msgs.length - 1].createdAt : null;
  loadingMoreMessages = false;

  renderMessages(msgs, messagesEl, currentRoom);
  // Force scroll to top (oldest message) — override any pending scroll timers
  const forceScrollTop = () => { messagesEl.scrollTop = 0; };
  forceScrollTop();
  for (const d of [10, 50, 100, 300, 600]) setTimeout(forceScrollTop, d);
  // Re-enable scroll pagination after the jump settles
  setTimeout(() => {
    jumpInProgress = false;
    // If we're near the top, trigger an older-messages load
    const el = document.getElementById('messages');
    if (el && el.scrollTop < 100 && hasMoreMessages) loadMoreMessages();
  }, 700);
}

function clearDateFilter() {
  dateFilter = null;
  suppressScrollToBottom = false;
  document.getElementById('date-bar').classList.remove('open');
  document.getElementById('date-picker').value = '';
  // Reload the room from scratch (newest page, scroll to bottom)
  if (currentRoom) {
    loadRoom(currentRoom.slug).then(() => {
      rerenderChat(true);
      setupScrollPagination();
    });
  }
}

// ===== Pagination (both directions) =====
async function loadMoreMessages() {
  if (loadingMoreMessages || !hasMoreMessages || !currentRoom || !oldestTimestamp) return;
  loadingMoreMessages = true;
  const messagesEl = document.getElementById('messages');
  const prevScrollHeight = messagesEl.scrollHeight;
  const prevScrollTop = messagesEl.scrollTop;

  const res = await fetch(`/api/rooms/${encodeURIComponent(currentRoom.slug)}/messages?limit=100&before=${encodeURIComponent(oldestTimestamp)}`);
  const data = await res.json();
  const older = data.messages || [];
  if (older.length) {
    currentMessages = [...older, ...currentMessages];
    oldestTimestamp = currentMessages[0].createdAt;
    hasMoreMessages = data.hasOlder || false;

  } else {
    hasMoreMessages = false;
  }
  hasNewerMessages = true;

  renderMessagesFiltered(messagesEl);
  requestAnimationFrame(() => {
    messagesEl.scrollTop = prevScrollTop + (messagesEl.scrollHeight - prevScrollHeight);
  });
  loadingMoreMessages = false;
}

async function loadNewerMessages() {
  if (loadingMoreMessages || !hasNewerMessages || !currentRoom || !newestTimestamp) return;
  loadingMoreMessages = true;
  const messagesEl = document.getElementById('messages');
  const prevScrollHeight = messagesEl.scrollHeight;
  const prevScrollTop = messagesEl.scrollTop;

  const res = await fetch(`/api/rooms/${encodeURIComponent(currentRoom.slug)}/messages?limit=100&after=${encodeURIComponent(newestTimestamp)}`);
  const data = await res.json();
  const newer = data.messages || [];
  if (newer.length) {
    currentMessages = [...currentMessages, ...newer];
    newestTimestamp = currentMessages[currentMessages.length - 1].createdAt;
    hasNewerMessages = data.hasNewer || false;
  } else {
    hasNewerMessages = false;
  }
  hasMoreMessages = true;

  renderMessagesFiltered(messagesEl);
  requestAnimationFrame(() => {
    messagesEl.scrollTop = prevScrollTop;
  });
  loadingMoreMessages = false;
}

function renderMessagesFiltered(messagesEl) {
  let msgs = currentMessages;
  if (!settings.showFan) msgs = msgs.filter(m => m.userType !== 'fan');
  if (searchActive) {
    const q = (document.getElementById('search-input').value || '').toLowerCase().trim();
    if (q) msgs = msgs.filter(m => !m.deletedAt && (m.content||'').toLowerCase().includes(q));
  }
  renderMessages(msgs, messagesEl, currentRoom);
}

function setupScrollPagination() {
  const messagesEl = document.getElementById('messages');
  messagesEl.onscroll = () => {
    if (searchActive || jumpInProgress) return;
    const el = messagesEl;
    if (el.scrollTop < 100 && !loadingMoreMessages && hasMoreMessages) {
      loadMoreMessages();
    }
    if (el.scrollTop + el.clientHeight >= el.scrollHeight - 100 && !loadingMoreMessages && hasNewerMessages) {
      loadNewerMessages();
    }
  };
}

loadRooms();
</script>
</body>
</html>
"""
