'use strict';
const HOST = 'com.jarvis.telegram_web_v2';
const TARGET = 'https://web.telegram.org/a/#-1003752682733';
const statuses = new Set(['ready','sent','login_or_ui','wrong_chat','draft','active_tab','not_ready','unconfirmed','failed']);
let port = null;
let running = false;
const handled = new Set();

async function backgroundTab() {
  // Never navigate another conversation or take over the user's current tab.
  const existing = await chrome.tabs.query({url:'https://web.telegram.org/a/*'});
  const target = existing.find(t=>!t.incognito && !t.active && t.url===TARGET);
  if(target) return target.id;
  const wins=(await chrome.windows.getAll({windowTypes:['normal']})).filter(w=>!w.incognito);
  const w=wins.find(x=>x.focused)||wins[0];
  if(w) return (await chrome.tabs.create({windowId:w.id,url:TARGET,active:false})).id;
  const created=await chrome.windows.create({url:TARGET,focused:false,state:'minimized',incognito:false});
  const tabs=await chrome.tabs.query({windowId:created.id});
  if(tabs.length!==1) throw new Error('No unique Telegram tab');
  return tabs[0].id;
}

// Self-contained function executed in the extension's isolated world. No network,
// Telegram internals, session storage, clipboard, cookies or physical input.
async function operate(preview, expires) {
  const TARGET_HASH='#-1003752682733';
  const MESSAGE='ВСЕ В ДОТУ';
  const deadline=expires*1000-1500;
  const sleep=ms=>new Promise(r=>setTimeout(r,ms));
  const norm=s=>String(s||'').replace(/[\u200b\u200e\u200f\u2066-\u2069]/g,'').replace(/\s+/g,' ').trim();
  const samePage=()=>location.origin==='https://web.telegram.org' && location.pathname==='/a/' && location.hash===TARGET_HASH;
  const visible=e=>!!(e && e.isConnected && e.getClientRects().length && getComputedStyle(e).visibility!=='hidden' && !e.closest('[aria-hidden="true"]'));
  const unique=(root,sel)=>{const a=[...root.querySelectorAll(sel)].filter(visible);return a.length===1?a[0]:null;};
  const header=()=>unique(document,'#MiddleColumn .MiddleHeader .ChatInfo .fullName');
  const titleOK=()=>{const h=header();return h && norm(h.textContent).toLowerCase()==='внимание';};
  const editor=()=>unique(document,'#MiddleColumn .Composer #editable-message-text[contenteditable="true"]:not([aria-disabled="true"]):not([aria-readonly="true"])');
  const groupOK=()=>samePage() && titleOK();
  // A user's active tab is never used to compose or send.
  const interrupted=()=>document.visibilityState==='visible' && document.hasFocus();
  const unsafe=()=>[...document.querySelectorAll('.Modal, [role="dialog"], .ReplyPreview, .ComposerEmbeddedMessage, .EmbeddedMessage, .ForwardPreview, .EditMessage, .AttachModal, .composer-reply, .composer-forward, .composer-edit, .Composer.with-embedded, .Composer .is-voice-recording, .Composer .main-button.recording, .Composer .main-button.has-paid-stars, .Composer .main-button.paid')].some(e=>visible(e) && !e.closest('.MessageList, .MiddleHeader'));
  const plain=e=>norm(e?.textContent);
  const draft=e=>!!(plain(e)||e.querySelector('img,video,audio,canvas,iframe,[data-emoji-id],[data-custom-emoji-id]'));
  const button=()=>unique(document,'#MiddleColumn .Composer button.main-button.send:not([disabled]):not([aria-disabled="true"]):not(.not-ready):not(.has-paid-stars):not(.paid)');
  const list=()=>unique(document,'#MiddleColumn .MessageList');
  let e=null;
  while(Date.now()<deadline-10000) {
    if(!samePage()) return {status:'wrong_chat'};
    if(titleOK() && (e=editor()) && list()) break;
    await sleep(300);
  }
  if(!groupOK()) return {status:header()?'wrong_chat':'login_or_ui'};
  if(!e || !list()) return {status:'login_or_ui'};
  if(unsafe() || draft(e)) return {status:'draft'};
  if(preview) return {status:'ready'};
  if(interrupted()) return {status:'active_tab'};
  // Require stable chat and empty editor just before editing. All mutations remain
  // inside this background document; never send synthetic OS keystrokes.
  await sleep(350);
  if(!groupOK()) return {status:'wrong_chat'};
  if(interrupted()) return {status:'active_tab'};
  if(editor()!==e || unsafe() || draft(e)) return {status:'draft'};
  const messageIds=()=>[...list().querySelectorAll('.Message[data-message-id]')].map(m=>Number(m.getAttribute('data-message-id'))).filter(n=>Number.isSafeInteger(n)&&n>0);
  const before=Math.max(0,...messageIds());
  if(Date.now()>=deadline-5000) return {status:'not_ready'};
  // execCommand is deliberately limited to inserting the fixed text into the
  // verified empty editor. It generates the normal input event for rich editors.
  e.focus({preventScroll:true});
  const sel=window.getSelection();
  if(!sel || document.activeElement!==e) return {status:'not_ready'};
  const range=document.createRange(); range.selectNodeContents(e);range.collapse(false);sel.removeAllRanges();sel.addRange(range);
  if(!groupOK() || interrupted() || editor()!==e || draft(e) || unsafe()) return {status:'not_ready'};
  let inserted=false;
  try {inserted=document.execCommand('insertText',false,MESSAGE);} catch (_) {}
  if(!inserted || plain(e)!==MESSAGE) return {status:'not_ready'};
  let b=null;
  const until=Math.min(deadline-5000,Date.now()+4500);
  while(Date.now()<until) {
    if(!groupOK()) return {status:'wrong_chat'};
    if(interrupted()) return {status:'active_tab'};
    if(editor()!==e || plain(e)!==MESSAGE || unsafe()) return {status:'not_ready'};
    if((b=button())) break;
    await sleep(150);
  }
  if(!b || !groupOK() || interrupted() || editor()!==e || plain(e)!==MESSAGE || unsafe() || button()!==b || Date.now()>=deadline-3000) return {status:'not_ready'};
  // One click only, no retry if delivery is uncertain.
  b.click();
  function confirmed() {
    if(!groupOK() || !list()) return false;
    for(const m of list().querySelectorAll('.Message.own[data-message-id]')) {
      const id=Number(m.getAttribute('data-message-id'));
      if(!Number.isSafeInteger(id) || id<=before) continue;
      const text=m.querySelector('.text-content');
      if(!text) continue;
      const copy=text.cloneNode(true);
      copy.querySelectorAll('.MessageMeta,.message-meta,.Reactions,.reactions').forEach(n=>n.remove());
      if(norm(copy.textContent)!==MESSAGE) continue;
      const status=m.querySelector('.MessageOutgoingStatus');
      if(status && !status.querySelector('.icon-message-pending,.icon-message-failed,.MessageOutgoingStatus--failed') && status.querySelector('.icon-check,.icon-message-read')) return true;
    }
    return false;
  }
  while(Date.now()<deadline) {
    if(confirmed()) return {status:'sent'};
    if(!samePage()) break;
    await sleep(250);
  }
  return {status:'unconfirmed'};
}

async function perform(job) {
  const id=await backgroundTab();
  // Wait until the new page is committed, then run exactly once in that document.
  while(Date.now()/1000<job.expires-12) {
    const tab=await chrome.tabs.get(id);
    if(tab.url===TARGET && tab.status==='complete') break;
    if(tab.url && !tab.url.startsWith('https://web.telegram.org/') && tab.url!=='about:blank') return 'wrong_chat';
    await new Promise(r=>setTimeout(r,300));
  }
  const t=await chrome.tabs.get(id);
  if(t.url!==TARGET) return 'login_or_ui';
  if(t.active && job.type==='send') {
    const w=await chrome.windows.get(t.windowId);
    if(w.state!=='minimized') return 'active_tab';
  }
  const results=await chrome.scripting.executeScript({target:{tabId:id},func:operate,args:[job.type==='preview',job.expires]});
  const s=results?.[0]?.result?.status;
  return statuses.has(s)?s:'unconfirmed';
}
function connect() {
  if(port) return;
  let p;
  try {p=chrome.runtime.connectNative(HOST);} catch (_) {return;}
  port=p;
  p.onDisconnect.addListener(()=>{void chrome.runtime.lastError;if(port===p) port=null;});
  p.onMessage.addListener(async job=>{
    if(!job || !['send','preview'].includes(job.type) || !/^[0-9a-f]{32}$/.test(job.id) || typeof job.expires!=='number' || job.expires<=Date.now()/1000 || job.expires>Date.now()/1000+60 || handled.has(job.id) || running) return;
    handled.add(job.id); if(handled.size>100) handled.delete(handled.values().next().value);
    running=true;
    let status='failed';
    try{status=await perform(job);}catch(_){status=job.type==='send'?'unconfirmed':'failed';}finally{running=false;}
    try{p.postMessage({id:job.id,status});}catch(_){}
  });
}
chrome.runtime.onStartup.addListener(connect);
chrome.runtime.onInstalled.addListener(connect);
chrome.action.onClicked.addListener(connect);
chrome.alarms.onAlarm.addListener(a=>{if(a.name==='jarvis-reconnect') connect();});
chrome.alarms.create('jarvis-reconnect',{periodInMinutes:0.5});
connect();
