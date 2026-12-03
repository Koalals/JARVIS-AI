'use strict';
const HOST = 'com.jarvis.telegram_web';
const URL = 'https://web.telegram.org/a/#-1003752682733';
let port = null;
let opening = false;
const handled = new Set();
async function ensureTelegram() {
  // Do not inspect page contents or switch existing tabs.
  const existing = await chrome.tabs.query({url: 'https://web.telegram.org/*'});
  if (existing.some(t => !t.incognito)) return 'already_open';
  const windows = (await chrome.windows.getAll({windowTypes:['normal']})).filter(w=>!w.incognito);
  const window = windows.find(w=>w.focused) || windows[0];
  if (window) {
    await chrome.tabs.create({windowId:window.id,url:URL,active:false});
  } else {
    await chrome.windows.create({url:URL,focused:false,state:'minimized',incognito:false});
  }
  return 'opened';
}
function connect() {
  if (port) return;
  let p;
  try { p = chrome.runtime.connectNative(HOST); } catch (_) {return;}
  port = p;
  p.onDisconnect.addListener(()=>{void chrome.runtime.lastError; if(port===p) port=null;});
  p.onMessage.addListener(async job=>{
    if (!job || job.type!=='open' || !/^[0-9a-f]{32}$/.test(job.id) ||
        typeof job.expires!=='number' || job.expires <= Date.now()/1000 || handled.has(job.id) || opening) return;
    handled.add(job.id);
    if (handled.size>100) handled.delete(handled.values().next().value);
    opening=true;
    let status='failed';
    try {status=await ensureTelegram();} catch (_) {} finally {opening=false;}
    try {p.postMessage({id:job.id,status});} catch (_) {}
  });
}
chrome.runtime.onStartup.addListener(connect);
chrome.runtime.onInstalled.addListener(connect);
chrome.action.onClicked.addListener(connect);
chrome.alarms.onAlarm.addListener(a=>{if(a.name==='jarvis-reconnect') connect();});
chrome.alarms.create('jarvis-reconnect',{periodInMinutes:0.5});
connect();
