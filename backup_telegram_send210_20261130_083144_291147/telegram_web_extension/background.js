'use strict';
const HOST = 'com.jarvis.telegram_web_v2';
const TARGET = 'https://web.telegram.org/a/#-1003752682733';
const statuses = new Set(['ready','sent','login_or_ui','wrong_chat','wrong_chat_url','wrong_chat_title','header_missing','draft','draft_conflict','composer_blocked','active_tab','not_ready','unconfirmed','failed','debugger_unavailable','button_obscured']);
let port = null;
let running = false;
const handled = new Set();
let activeJob = null;
const STAGES = new Set(["tab_search","tab_ready","waiting_chat","chat_ready","before_insert","inserted","button_ready","click_attempt","clicked","confirmed","delivery_unconfirmed","editor_focus","insert_not_confirmed","send_button_missing","before_click","script_timeout","script_error","draft_matches","draft_conflict","composer_blocked","bubble_seen","bubble_pending","bubble_failed","gesture_started","gesture_released","draft_remaining","draft_cleared","debugger_attach","debugger_unavailable","button_obscured","cdp_pressed","cdp_released"]);
function progress(stage) { if(activeJob && STAGES.has(stage)) { activeJob.stage=stage; try { activeJob.port.postMessage({id:activeJob.id,status:"progress",stage}); } catch(_) {} } }
chrome.runtime.onMessage.addListener((msg,sender)=>{ if(activeJob && msg && msg.kind==="jarvis_stage" && msg.id===activeJob.id && sender.id===chrome.runtime.id && sender.tab?.id===activeJob.tabId && sender.frameId===0) progress(msg.stage); });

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
  if(!preview) for(const t of candidates) {
    const w=await chrome.windows.get(t.windowId);
    if(!w.focused || w.state==='minimized') return {id:t.id,created:false};
  }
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
async function operate(preview, expires, jobId, message, mode="prepare", context=null) {
  const TARGET_HASH='#-1003752682733';
  const MESSAGE=message;
  if(typeof MESSAGE!=='string' || !/^(?:@[A-Za-z0-9_]{1,32} ){1,30}ВСЕ В ДОТУ$/.test(MESSAGE)) return {status:'failed',stage:'script_error'};
  const deadline=expires*1000-1500;
  // Wake on DOM updates as well as timers; background Chromium timers can be throttled.
  const sleep=ms=>new Promise(resolve=>{
    let done=false, timer;
    const finish=()=>{if(done)return;done=true;clearTimeout(timer);obs.disconnect();resolve();};
    const obs=new MutationObserver(finish);
    obs.observe(document.documentElement,{subtree:true,childList:true,attributes:true,characterData:true});
    timer=setTimeout(finish,ms);
  });
  const report=stage=>{try{if(jobId && typeof chrome!=='undefined' && chrome.runtime?.sendMessage) chrome.runtime.sendMessage({kind:'jarvis_stage',id:jobId,stage}).catch(()=>{});}catch(_) {}};
  let stage='waiting_chat', clicked=false;
  const result=status=>({status:clicked&&status!=='sent'?'unconfirmed':status,stage});
  const mark=value=>{stage=value;report(value);};
  mark(stage);
  const norm=s=>String(s||'').replace(/[\u200b\u200e\u200f\u2066-\u2069]/g,'').replace(/\s+/g,' ').trim();
  const samePage=()=>location.origin==='https://web.telegram.org' && location.pathname==='/a/' && location.hash===TARGET_HASH;
  const visible=e=>!!(e && e.isConnected && e.getClientRects().length && getComputedStyle(e).visibility!=='hidden' && !e.closest('[aria-hidden="true"]'));
  const unique=(root,sel)=>{const a=[...root.querySelectorAll(sel)].filter(visible);return a.length===1?a[0]:null;};
  const header=()=>unique(document,'#MiddleColumn .MiddleHeader .ChatInfo .fullName, #MiddleColumn .MiddleHeader .chat-info-wrapper .fullName');
  const titleOK=()=>{const h=header();return h && norm(h.textContent).toLowerCase()==='внимание';};
  const editor=()=>unique(document,'#MiddleColumn .Composer #editable-message-text[contenteditable="true"]:not([aria-disabled="true"]):not([aria-readonly="true"])');
  const groupOK=()=>samePage() && titleOK();
  // Never compose or send in a foreground focused tab.
  const interrupted=()=>document.visibilityState==='visible' && document.hasFocus();
  const unsafe=()=>{
    const c=editor()?.closest('.Composer');
    if(!c) return true;
    if([...document.querySelectorAll('.Modal, [role="dialog"], .AttachModal')].some(n=>visible(n) && !n.closest('.MessageList, .MiddleHeader'))) return true;
    const modes='.ReplyPreview, .ComposerEmbeddedMessage, .EmbeddedMessage, .ForwardPreview, .EditMessage, .composer-reply, .composer-forward, .composer-edit, .is-voice-recording, .main-button.recording, .main-button.has-paid-stars, .main-button.paid, .main-button.edit, .main-button.forward, .main-button.schedule';
    return c.matches('.with-embedded, .composer-reply, .composer-forward, .composer-edit') || [...c.querySelectorAll(modes)].some(visible);
  };
  const plain=e=>norm(e?.textContent);
  // Do not erase any draft. An explicit new callup may reuse exactly the
  // same plain message left in this verified group, with no extra entities.
  const draftKind=e=>{
    if(!e) return 'other';
    const rich=e.querySelector('a,img,video,audio,canvas,iframe,object,svg,[data-emoji-id],[data-custom-emoji-id],[data-entity-type],[contenteditable="false"]');
    if(rich) return 'other';
    const value=plain(e);
    if(!value) return 'empty';
    return value===MESSAGE?'same':'other';
  };
  const rejectDraft=()=>{mark('draft_conflict');return result('draft_conflict');};
  const rejectMode=()=>{mark('composer_blocked');return result('composer_blocked');};
  const button=()=>{
    const composer=editor()?.closest('.Composer');
    if(!composer) return null;
    const candidates=[...composer.querySelectorAll('button')].filter(b=>{
      if(!visible(b)||b.disabled||b.getAttribute('aria-disabled')==='true'||b.matches('.not-ready,.has-paid-stars,.paid,.recording,.edit,.forward,.schedule')) return false;
      const labels=[b.getAttribute('aria-label'),b.getAttribute('title')].map(v=>norm(v).toLowerCase());
      const named=labels.some(v=>/^(send|send message|отправить|отправить сообщение)$/.test(v));
      return (b.classList.contains('main-button') && (b.classList.contains('send') || !!b.querySelector('.icon-send'))) || named;
    });
    // Prefer the actual primary composer control over other labelled buttons.
    const primary=candidates.filter(b=>b.classList.contains('main-button') && (b.classList.contains('send') || b.querySelector('.icon-send')));
    return primary.length===1?primary[0]:primary.length===0&&candidates.length===1?candidates[0]:null;
  };
  const list=()=>unique(document,'#MiddleColumn .MessageList');
  const messageIds=()=>[...(list()?.querySelectorAll('.Message[data-message-id]')||[])].map(m=>Number(m.getAttribute('data-message-id'))).filter(n=>Number.isSafeInteger(n)&&n>0&&n<=2147483647);
  const pointFor=b=>{
    if(!b) return null;
    const r=b.getBoundingClientRect(), x=r.left+r.width/2,y=r.top+r.height/2;
    if(!Number.isFinite(x)||!Number.isFinite(y)||r.width<8||r.height<8||x<0||y<0||x>=innerWidth||y>=innerHeight) return null;
    const hit=document.elementFromPoint(x,y);
    if(!hit || !b.contains(hit)) return null;
    return {x,y};
  };
  if(mode==='verify') {
    clicked=true;
    if(!context || !Number.isSafeInteger(context.before) || context.before<0) return result('unconfirmed');
  function confirmed() {
    if(!groupOK() || !list()) return false;
    for(const m of list().querySelectorAll('.Message.own[data-message-id]')) {
      const id=Number(m.getAttribute('data-message-id'));
      if(!Number.isSafeInteger(id) || id<=context.before || id>2147483647) continue;
      const contents=[...m.querySelectorAll('.text-content')];
      if(!contents.some(text=>{
        const copy=text.cloneNode(true);
        copy.querySelectorAll('.MessageMeta,.message-meta,.message-time,.Reactions,.reactions,.MessageOutgoingStatus').forEach(n=>n.remove());
        copy.querySelectorAll('br').forEach(n=>n.replaceWith(' '));
        return norm(copy.textContent)===MESSAGE;
      })) continue;
      const status=m.querySelector('.MessageOutgoingStatus') || m.querySelector('.MessageMeta,.message-meta');
      if(!status) {if(stage!=='bubble_seen')mark('bubble_seen');continue;}
      const active=n=>visible(n) && !n.closest('[aria-hidden="true"],.Transition_slide-inactive,.Transition_slide-from,.Transition__slide--inactive');
      const has=sel=>[...status.querySelectorAll(sel)].some(active);
      if(has('.icon-message-failed,.MessageOutgoingStatus--failed')) {if(stage!=='bubble_failed')mark('bubble_failed');continue;}
      if(has('.icon-message-pending')) {if(stage!=='bubble_pending')mark('bubble_pending');continue;}
      if(has('.icon-check,.icon-message-read,.icon-message-succeeded')) return true;
      if(stage!=='bubble_seen')mark('bubble_seen');
    }
    return false;
  }
  const verifyUntil=Math.min(deadline,Date.now()+6500);
  while(Date.now()<verifyUntil) {
    if(confirmed()) {mark('confirmed');return result('sent');}
    if(!samePage() || interrupted()) break;
    await sleep(220);
  }
  if(!['bubble_seen','bubble_pending','bubble_failed'].includes(stage)) {
    const live=groupOK()?editor():null;
    if(live && draftKind(live)==='same') mark('draft_remaining');
    else if(live && draftKind(live)==='empty') mark('draft_cleared');
    else mark('delivery_unconfirmed');
  }
  return result('unconfirmed');
  }
  if(mode==='guard') {
    if(Date.now()>=deadline-2500 || !groupOK() || interrupted() || !list()) return result('not_ready');
    const live=editor();
    if(!live || unsafe()) return rejectMode();
    if(draftKind(live)!=='same') return rejectDraft();
    const point=pointFor(button());
    if(!point) {mark('button_obscured');return result('button_obscured');}
    // Recheck if any new identical outgoing message arrived since preparing.
    if(!context || !Number.isSafeInteger(context.before) || Math.max(0,...messageIds())!==context.before) return result('not_ready');
    return {status:'prepared',stage:'button_ready',point,before:context.before};
  }
  let e=null, stable=0;
  const readyUntil=Math.min(deadline-(preview?500:6500),Date.now()+9500);
  while(Date.now()<readyUntil) {
    if(location.origin!=='https://web.telegram.org' || location.pathname!=='/a/') return result('wrong_chat_url');
    if(location.hash && location.hash!==TARGET_HASH) return result('wrong_chat_url');
    const candidate=editor();
    if(groupOK() && candidate && list()) {
      if(candidate===e) stable++;else {e=candidate;stable=1;}
      if(stable>=2) break;
    } else {e=null;stable=0;}
    await sleep(250);
  }
  if(!samePage()) return result('wrong_chat_url');
  if(!header()) return result('header_missing');
  if(!titleOK()) return result('wrong_chat_title');
  if(stable<2 || !e || editor()!==e || !list()) return result('not_ready');
  mark('chat_ready');
  if(unsafe()) return rejectMode();
  if(draftKind(e)==='other') return rejectDraft();
  if(draftKind(e)==='same') mark('draft_matches');
  if(preview) return result('ready');
  if(interrupted()) return result('active_tab');
  // Require stable chat and empty editor just before editing. All mutations remain
  // inside this background document; never send synthetic OS keystrokes.
  await sleep(100);
  if(!groupOK()) return result('wrong_chat');
  if(interrupted()) return result('active_tab');
  if(editor()!==e) return result('not_ready');
  if(unsafe()) return rejectMode();
  if(draftKind(e)==='other') return rejectDraft();
  const before=Math.max(0,...messageIds());
  if(Date.now()>=deadline-4500) return result('not_ready');
  if(draftKind(e)==='same') {
    mark('draft_matches'); // already composed; no duplicate insertion
  } else {
    mark('before_insert');
    e.focus({preventScroll:true});
    const sel=window.getSelection();
    if(!sel || document.activeElement!==e) {mark('editor_focus');return result('not_ready');}
    const range=document.createRange(); range.selectNodeContents(e);range.collapse(false);sel.removeAllRanges();sel.addRange(range);
    if(!groupOK() || interrupted() || editor()!==e || Date.now()>=deadline-4500) return result('not_ready');
    if(unsafe()) return rejectMode();
    const current=draftKind(e);
    if(current==='other') return rejectDraft();
    if(current==='empty') {
      // One insertion, even if execCommand returns false; inspect live text instead.
      try {document.execCommand('insertText',false,MESSAGE);} catch (_) {}
    } else mark('draft_matches');
  }
  let b=null, seenText=false;
  const until=Math.min(deadline-3000,Date.now()+4000);
  while(Date.now()<until) {
    if(!groupOK()) return result('wrong_chat');
    if(interrupted()) return result('active_tab');
    if(unsafe()) return rejectMode();
    const live=editor();
    if(live) {
      const kind=draftKind(live);
      if(kind==='other') return rejectDraft();
      if(kind==='same') {
        if(!seenText) mark('inserted');
        seenText=true; e=live;
        if((b=button())) break;
      }
    }
    await sleep(160);
  }
  if(!b) {mark(seenText?'send_button_missing':'insert_not_confirmed');return result('not_ready');}
  mark('button_ready');
  if(!groupOK() || interrupted() || editor()!==e || draftKind(e)!=='same' || unsafe() || button()!==b || Date.now()>=deadline-3000) {mark('before_click');return result('not_ready');}
  const point=pointFor(b);
  if(!point) {mark('button_obscured');return result('button_obscured');}
  return {status:'prepared',stage:'button_ready',point,before};
}

async function perform(job) {
  const preview=job.type==='preview_mentions';
  progress("tab_search");
  const {id,created}=await backgroundTab(preview);
  if(activeJob?.id!==job.id || Date.now()>=job.expires*1000-6500) return "not_ready";
  activeJob.tabId=id;
  // Telegram Web may clear its initial fragment while starting. Reopen the
  // fixed group at most once, only in our newly created, empty-route tab.
  let emptySince=0,reopened=false;
  const navUntil=Math.min(job.expires*1000-10000,Date.now()+10000);
  while(Date.now()<navUntil) {
    const tab=await chrome.tabs.get(id);
    if(targetUrl(tab.url) && tab.status==='complete') break;
    if(tab.url && tab.url!=='about:blank' && !targetUrl(tab.url) && !emptyTelegramRoute(tab.url)) return 'wrong_chat_url';
    if(created && !reopened && emptyTelegramRoute(tab.url) && tab.status==='complete' && !tab.active) {
      if(!emptySince) emptySince=Date.now();
      if(Date.now()-emptySince>=2500) {
        reopened=true;
        const check=await chrome.tabs.get(id);
        if(activeJob?.id===job.id && Date.now()<navUntil && !check.active && !check.incognito && emptyTelegramRoute(check.url)) await chrome.tabs.update(id,{url:TARGET,active:false});
      }
    } else {emptySince=0;}
    await new Promise(r=>setTimeout(r,250));
  }
  const t=await chrome.tabs.get(id);
  if(!targetUrl(t.url)) return 'wrong_chat_url';
  if(t.incognito) return 'wrong_chat_url';
  if(t.active && !preview) {
    const w=await chrome.windows.get(t.windowId);
    if(w.focused && w.state!=='minimized') return 'active_tab';
  }
  if(activeJob?.id!==job.id || Date.now()>=job.expires*1000-6500) return 'not_ready';
  progress('tab_ready');
  return await dispatchJob(job,id,preview);

}
// Browser-level input for a single verified Telegram tab only. No OS input,
// no Telegram API, no reading credentials or other sites, no focus activation.
async function dispatchJob(job,id,preview) {
  const debuggee={tabId:id};
  let attached=false, pressed=false;
  const run=async(mode,ctx=null)=>{
    const out=await chrome.scripting.executeScript({target:{tabId:id},func:operate,args:[preview,job.expires,job.id,job.message,mode,ctx]});
    return out?.[0]?.result;
  };
  const safeResult=r=>({status:statuses.has(r?.status)?r.status:'unconfirmed',stage:STAGES.has(r?.stage)?r.stage:''});
  const current=async()=>{
    if(activeJob?.id!==job.id || Date.now()>=job.expires*1000-4500) return false;
    const t=await chrome.tabs.get(id);
    if(t.incognito || !targetUrl(t.url)) return false;
    if(t.active) {const w=await chrome.windows.get(t.windowId);if(w.focused && w.state!=='minimized') return false;}
    return activeJob?.id===job.id && Date.now()<job.expires*1000-4500;
  };
  try {
    if(preview) {
      const check=await run('prepare');
      if(check?.status!=='ready') return safeResult(check);
      const tab=await chrome.tabs.get(id);
      if(tab.incognito || !targetUrl(tab.url) || activeJob?.id!==job.id || Date.now()>=job.expires*1000-2000) return {status:'not_ready',stage:'before_click'};
      progress('debugger_attach');
      try {await chrome.debugger.attach(debuggee,'1.3');attached=true;}
      catch(_) {progress('debugger_unavailable');return {status:'debugger_unavailable',stage:'debugger_unavailable'};}
      return safeResult(check);
    }
    if(!await current()) return {status:'not_ready',stage:'before_click'};
    progress('debugger_attach');
    try {await chrome.debugger.attach(debuggee,'1.3');attached=true;}
    catch(_) {progress('debugger_unavailable');return {status:'debugger_unavailable',stage:'debugger_unavailable'};}
    if(!await current()) return {status:'not_ready',stage:'before_click'};
    const prep=await run('prepare');
    if(prep?.status!=='prepared') return safeResult(prep);
    if(!await current()) return {status:'not_ready',stage:'before_click'};
    const guard=await run('guard',{before:prep.before});
    if(guard?.status!=='prepared') return safeResult(guard);
    const point=guard.point;
    if(!point || !Number.isFinite(point.x) || !Number.isFinite(point.y) || point.x<0 || point.y<0 || point.x>20000 || point.y>20000) return {status:'button_obscured',stage:'button_obscured'};
    if(!await current()) return {status:'not_ready',stage:'before_click'};
    progress('click_attempt');
    // A real browser input gesture, delivered by CDP rather than DOM dispatchEvent.
    // Set pressed first: a transport failure may still mean it was delivered.
    pressed=true;
    await chrome.debugger.sendCommand(debuggee,'Input.dispatchMouseEvent',{type:'mousePressed',x:point.x,y:point.y,button:'left',buttons:1,clickCount:1});
    progress('cdp_pressed');
    await chrome.debugger.sendCommand(debuggee,'Input.dispatchMouseEvent',{type:'mouseReleased',x:point.x,y:point.y,button:'left',buttons:0,clickCount:1});
    progress('cdp_released');
    return safeResult(await run('verify',{before:prep.before}));
  }catch(_) {return {status:pressed?'unconfirmed':'not_ready',stage:pressed?'delivery_unconfirmed':'script_error'};}
  finally {if(attached) {try {await chrome.debugger.detach(debuggee);}catch(_) {}}}
}
function connect() {
  if(port) return;
  let p;
  try {p=chrome.runtime.connectNative(HOST);} catch (_) {return;}
  port=p;
  p.onDisconnect.addListener(()=>{void chrome.runtime.lastError;if(port===p) port=null;});
  p.onMessage.addListener(async job=>{
    if(!job || !['send_mentions','preview_mentions'].includes(job.type) || typeof job.message!=='string' || !/^(?:@[A-Za-z0-9_]{1,32} ){1,30}ВСЕ В ДОТУ$/.test(job.message) || !/^[0-9a-f]{32}$/.test(job.id) || typeof job.expires!=='number' || job.expires<=Date.now()/1000 || job.expires>Date.now()/1000+60 || handled.has(job.id)) return;
    if(running) {try{p.postMessage({id:job.id,status:'not_ready',stage:'script_timeout'});}catch(_){}return;}
    handled.add(job.id); if(handled.size>100) handled.delete(handled.values().next().value);
    running=true;
    activeJob={id:job.id,port:p,tabId:null};
    let r={status:'failed',stage:'script_error'}, timer;
    try {
      const timeout=new Promise(resolve=>{timer=setTimeout(()=>resolve({status:job.type==='send_mentions'?'unconfirmed':'failed',stage:'script_timeout'}),Math.max(0,job.expires*1000-Date.now()-400));});
      const val=await Promise.race([perform(job),timeout]);
      r=typeof val==='string'?{status:val,stage:''}:val;
    }catch(_) {r={status:job.type==='send_mentions'?'unconfirmed':'failed',stage:'script_error'};}
    finally{clearTimeout(timer); if(activeJob?.id===job.id && (!r.stage || r.stage==='script_timeout' || r.stage==='script_error')) r.stage=activeJob.stage||r.stage; running=false;activeJob=null;}
    try{p.postMessage({id:job.id,status:r.status,stage:r.stage});}catch(_){}
  });
}
chrome.runtime.onStartup.addListener(connect);
chrome.runtime.onInstalled.addListener(connect);
chrome.action.onClicked.addListener(connect);
chrome.alarms.onAlarm.addListener(a=>{if(a.name==='jarvis-reconnect') connect();});
chrome.alarms.create('jarvis-reconnect',{periodInMinutes:0.5});
connect();
