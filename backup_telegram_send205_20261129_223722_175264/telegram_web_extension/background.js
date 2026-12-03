'use strict';
const HOST = 'com.jarvis.telegram_web_v2';
const TARGET = 'https://web.telegram.org/a/#-1003752682733';
const statuses = new Set(['ready','sent','login_or_ui','wrong_chat','wrong_chat_url','wrong_chat_title','header_missing','draft','active_tab','not_ready','unconfirmed','failed','partial']);
let port = null;
let running = false;
const handled = new Set();

function targetUrl(value) {
  try {const u=new URL(value);return u.origin==='https://web.telegram.org' && u.pathname==='/a/' && u.hash==='#-1003752682733';} catch (_) {return false;}
}
function emptyTelegramRoute(value) {
  try {const u=new URL(value);return u.origin==='https://web.telegram.org' && u.pathname==='/a/' && !u.hash;} catch (_) {return false;}
}
async function backgroundTab(preview) {
  const existing=await chrome.tabs.query({url:'https://web.telegram.org/a/*'});
  const candidates=existing.filter(t=>!t.incognito && targetUrl(t.url));
  // A check is read-only; prefer an existing verified-address tab, even active.
  const target=candidates.find(t=>!t.active)||(preview?candidates.find(t=>t.active):null);
  if(target) return {id:target.id,created:false};
  const wins=(await chrome.windows.getAll({windowTypes:['normal']})).filter(w=>!w.incognito);
  const w=wins.find(x=>x.focused)||wins[0];
  if(w) return {id:(await chrome.tabs.create({windowId:w.id,url:TARGET,active:false})).id,created:true};
  const created=await chrome.windows.create({url:TARGET,focused:false,state:'minimized',incognito:false});
  const tabs=await chrome.tabs.query({windowId:created.id});
  if(tabs.length!==1) throw new Error('No unique Telegram tab');
  return {id:tabs[0].id,created:true};
}

// Self-contained function executed in the extension's isolated world. No network,
// Telegram internals, session storage, clipboard, cookies or physical input.
async function operate(preview, expires, members) {
  const TARGET_HASH='#-1003752682733';
  if(!Array.isArray(members)||members.length>10||(!preview&&!members.length)||members.some(n=>typeof n!=='string'||!/^@[A-Za-z][A-Za-z0-9_]{3,31}$/.test(n))||new Set(members.map(n=>n.toLowerCase())).size!==members.length) return {status:'failed',sent_count:0};
  const deadline=expires*1000-1500;
  const sleep=ms=>new Promise(r=>setTimeout(r,ms));
  const norm=s=>String(s||'').replace(/[\u200b\u200e\u200f\u2066-\u2069]/g,'').replace(/\s+/g,' ').trim();
  const samePage=()=>location.origin==='https://web.telegram.org' && location.pathname==='/a/' && location.hash===TARGET_HASH;
  const visible=e=>!!(e && e.isConnected && e.getClientRects().length && getComputedStyle(e).visibility!=='hidden' && !e.closest('[aria-hidden="true"]'));
  const unique=(root,sel)=>{const a=[...root.querySelectorAll(sel)].filter(visible);return a.length===1?a[0]:null;};
  const header=()=>unique(document,'#MiddleColumn .MiddleHeader .ChatInfo .fullName, #MiddleColumn .MiddleHeader .chat-info-wrapper .fullName');
  const titleOK=()=>{const h=header();return h && norm(h.textContent).toLowerCase()==='внимание';};
  const editor=()=>unique(document,'#MiddleColumn .Composer #editable-message-text[contenteditable="true"]:not([aria-disabled="true"]):not([aria-readonly="true"])');
  const groupOK=()=>samePage() && titleOK();
  // A user's active tab is never used to compose or send.
  const interrupted=()=>document.visibilityState==='visible' && document.hasFocus();
  const unsafe=()=>[...document.querySelectorAll('.Modal, [role="dialog"], .ReplyPreview, .ComposerEmbeddedMessage, .EmbeddedMessage, .ForwardPreview, .EditMessage, .AttachModal, .composer-reply, .composer-forward, .composer-edit, .Composer.with-embedded, .Composer .is-voice-recording, .Composer .main-button.recording, .Composer .main-button.has-paid-stars, .Composer .main-button.paid')].some(e=>visible(e) && !e.closest('.MessageList, .MiddleHeader'));
  const plain=e=>norm(e?.textContent);
  const draft=e=>!!(plain(e)||e.querySelector('img,video,audio,canvas,iframe,[data-emoji-id],[data-custom-emoji-id]'));
  const button=()=>{
    const composer=editor()?.closest('.Composer');
    if(!composer) return null;
    const candidates=[...composer.querySelectorAll('button.main-button')].filter(b=>{
      if(!visible(b)||b.disabled||b.getAttribute('aria-disabled')==='true'||b.matches('.not-ready,.has-paid-stars,.paid,.recording,.edit,.forward,.schedule')) return false;
      const label=norm(b.getAttribute('aria-label')||b.getAttribute('title')).toLowerCase();
      return b.classList.contains('send') || /^(send|send message|отправить|отправить сообщение)$/.test(label) || !!b.querySelector('.icon-send');
    });
    return candidates.length===1?candidates[0]:null;
  };
  const list=()=>unique(document,'#MiddleColumn .MessageList');
  let e=null, stable=0;
  const readyUntil=Math.min(deadline-(preview?1200:10000),Date.now()+22000);
  while(Date.now()<readyUntil) {
    if(location.origin!=='https://web.telegram.org' || location.pathname!=='/a/') return {status:'wrong_chat_url'};
    if(location.hash && location.hash!==TARGET_HASH) return {status:'wrong_chat_url'};
    const candidate=editor();
    if(groupOK() && candidate && list()) {
      if(candidate===e) stable++;else {e=candidate;stable=1;}
      if(stable>=2) break;
    } else {e=null;stable=0;}
    await sleep(250);
  }
  if(!samePage()) return {status:'wrong_chat_url'};
  if(!header()) return {status:'header_missing'};
  if(!titleOK()) return {status:'wrong_chat_title'};
  if(stable<2 || !e || editor()!==e || !list()) return {status:'not_ready'};
  if(unsafe() || draft(e)) return {status:'draft'};
  if(preview) return {status:'ready'};
  if(interrupted()) return {status:'active_tab'};
  // Require stable chat and empty editor just before editing. All mutations remain
  // inside this background document; never send synthetic OS keystrokes.
  await sleep(350);
  if(!groupOK()) return {status:'wrong_chat'};
  if(interrupted()) return {status:'active_tab'};
  if(editor()!==e || unsafe() || draft(e)) return {status:'draft'};
  let count=0, clicked=false;
  const fail=(status,stage='unknown')=>({status:clicked?'unconfirmed':(count?'partial':status),sent_count:count,stage});
  const messageIds=()=>[...list().querySelectorAll('.Message[data-message-id]')].map(m=>Number(m.getAttribute('data-message-id'))).filter(n=>Number.isSafeInteger(n)&&n>0);
  for(const member of members) {
    clicked=false;
    const MESSAGE=member+' ВСЕ В ДОТУ';
    if(!groupOK() || !list()) return fail('wrong_chat');
    if(interrupted()) return fail('active_tab');
    e=editor();
    if(!e || unsafe() || draft(e)) return fail('draft');
    if(Date.now()>=deadline-8500) return fail('not_ready','deadline_before_insert');
    const before=Math.max(0,...messageIds());
    e.focus({preventScroll:true});
    const sel=window.getSelection();
    if(!sel || document.activeElement!==e) return fail('not_ready','editor_focus');
    const range=document.createRange(); range.selectNodeContents(e);range.collapse(false);sel.removeAllRanges();sel.addRange(range);
    if(!groupOK() || interrupted() || editor()!==e || draft(e) || unsafe()) return fail('not_ready','before_insert');
    // Some implementations return false even after the input event inserted text.
    // Never insert a second time; verify the current editor instead.
    try {document.execCommand('insertText',false,MESSAGE);} catch (_) {}
    let b=null, seenText=false;
    const until=Math.min(deadline-3000,Date.now()+7000);
    while(Date.now()<until) {
      if(!groupOK()) return fail('wrong_chat','after_insert_chat');
      if(interrupted()) return fail('active_tab','after_insert_active');
      if(unsafe()) return fail('not_ready','after_insert_unsafe');
      const live=editor();
      if(live) {
        const value=plain(live);
        if(value && value!==MESSAGE) return fail('draft','editor_text_changed');
        if(value===MESSAGE) {
          seenText=true; e=live;
          if((b=button())) break;
        }
      }
      await sleep(180);
    }
    if(!b) return fail('not_ready',seenText?'send_button_missing':'insert_not_confirmed');
    if(!groupOK() || interrupted() || editor()!==e || plain(e)!==MESSAGE || unsafe() || button()!==b || Date.now()>=deadline-3000) return fail('not_ready','before_click');
    // Exactly one attempt per recipient. Never retry uncertain delivery.
    clicked=true; b.click();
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
    let ok=false;
    const verifyUntil=Math.min(deadline,Date.now()+6000);
    while(Date.now()<verifyUntil) {
      if(confirmed()) {ok=true;break;}
      if(!samePage() || interrupted()) break;
      await sleep(250);
    }
    if(!ok) return fail('unconfirmed','delivery_unconfirmed');
    count++; clicked=false;
    if(count<members.length) await sleep(900);
  }
  return {status:'sent',sent_count:count};
}

async function perform(job) {
  const preview=job.type==='preview_members';
  const {id,created}=await backgroundTab(preview);
  // Telegram Web may clear its initial fragment while starting. Reopen the
  // fixed group at most once, only in our newly created, empty-route tab.
  let emptySince=0,reopened=false;
  const navUntil=Math.min(job.expires*1000-12500,Date.now()+17000);
  while(Date.now()<navUntil) {
    const tab=await chrome.tabs.get(id);
    if(targetUrl(tab.url) && tab.status==='complete') break;
    if(tab.url && tab.url!=='about:blank' && !targetUrl(tab.url) && !emptyTelegramRoute(tab.url)) return 'wrong_chat_url';
    if(created && !reopened && emptyTelegramRoute(tab.url) && tab.status==='complete' && !tab.active) {
      if(!emptySince) emptySince=Date.now();
      if(Date.now()-emptySince>=2500) {
        reopened=true;
        const check=await chrome.tabs.get(id);
        if(!check.active && !check.incognito && emptyTelegramRoute(check.url)) await chrome.tabs.update(id,{url:TARGET,active:false});
      }
    } else {emptySince=0;}
    await new Promise(r=>setTimeout(r,250));
  }
  const t=await chrome.tabs.get(id);
  if(!targetUrl(t.url)) return 'wrong_chat_url';
  if(t.incognito) return 'wrong_chat_url';
  if(t.active && !preview) {
    const w=await chrome.windows.get(t.windowId);
    if(w.state!=='minimized') return 'active_tab';
  }
  const results=await chrome.scripting.executeScript({target:{tabId:id},func:operate,args:[preview,job.expires,job.members]});
  const result=results?.[0]?.result;
  return result && statuses.has(result.status)?result:{status:'unconfirmed',sent_count:0};
}
function connect() {
  if(port) return;
  let p;
  try {p=chrome.runtime.connectNative(HOST);} catch (_) {return;}
  port=p;
  p.onDisconnect.addListener(()=>{void chrome.runtime.lastError;if(port===p) port=null;});
  p.onMessage.addListener(async job=>{
    if(!job || !['send_members','preview_members'].includes(job.type) || !/^[0-9a-f]{32}$/.test(job.id) || typeof job.expires!=='number' || job.expires<=Date.now()/1000 || job.expires>Date.now()/1000+60 || handled.has(job.id) || running) return;
    handled.add(job.id); if(handled.size>100) handled.delete(handled.values().next().value);
    running=true;
    let result={status:'failed',sent_count:0};
    try{const r=await perform(job);result=typeof r==='string'?{status:r,sent_count:0}:{status:r.status,sent_count:r.sent_count||0,stage:r.stage||''};}catch(_){result={status:job.type==='send_members'?'unconfirmed':'failed',sent_count:0};}finally{running=false;}
    try{p.postMessage({id:job.id,...result});}catch(_){}
  });
}
chrome.runtime.onStartup.addListener(connect);
chrome.runtime.onInstalled.addListener(connect);
chrome.action.onClicked.addListener(connect);
chrome.alarms.onAlarm.addListener(a=>{if(a.name==='jarvis-reconnect') connect();});
chrome.alarms.create('jarvis-reconnect',{periodInMinutes:0.5});
connect();
