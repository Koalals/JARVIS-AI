'use strict';
const HOST='com.jarvis.vkusvill_snacks';
const PRODUCT='https://vkusvill.ru/goods/chizkeyk-mini-nyu-york-23091/';
const CART='https://vkusvill.ru/cart/';
const delay=ms=>new Promise(r=>setTimeout(r,ms));
let port=null,active=null;
// Self-contained function injected only into the fixed VkusVill product/cart paths.
// A click and all of its DOM checks occur in the same execution. No page code,
// credentials, card data, account information or arbitrary URL is passed to Jarvis.
function inspect(mode,expires,cap) {
  const product='/goods/chizkeyk-mini-nyu-york-23091';
  const cart='/cart';
  const path=location.pathname.replace(/\/$/,'');
  const title='чизкейк мини нью йорк';
  const norm=s=>String(s||'').toLowerCase().replace(/ё/g,'е').replace(/[^\p{L}\p{N}\s]/gu,' ').replace(/\s+/g,' ').trim();
  const text=e=>String(e?.innerText||'').replace(/\s+/g,' ').trim();
  const visible=e=>!!(e?.isConnected && e.getClientRects().length && getComputedStyle(e).visibility==='visible' && !e.closest('[aria-hidden="true"], [hidden]'));
  const all=(root,sel)=>[...root.querySelectorAll(sel)].filter(visible);
  const excluded=e=>{for(let n=e;n&&n!==document.body;n=n.parentElement){const name=(n.id+' '+String(n.className||'')).toLowerCase();if(/recommend|similar|upsell|cross.?sell|carousel|slider|recently|suggestion|also.?buy/.test(name))return true;}return false;};
  const valid=()=>Date.now()<expires*1000-400 && location.origin==='https://vkusvill.ru' && (path===product||path===cart);
  const actionable=e=>e && visible(e)&&!e.disabled&&e.getAttribute('aria-disabled')!=='true'&&!excluded(e);
  const overlays=()=>all(document,'[role="dialog"], dialog[open], [aria-modal="true"]').some(n=>text(n).length>0);
  const click=e=>{if(!valid()||!actionable(e)||overlays())return false;e.scrollIntoView({block:'center',inline:'nearest'});const r=e.getBoundingClientRect();const hit=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);if(!hit||!e.contains(hit))return false;e.click();return true;};
  const response=(status,extra={})=>({status,...extra});
  if(!valid())return response('cancelled');
  if(mode==='product'||mode==='add') {
    if(path!==product)return response('product_unknown');
    const h=all(document,'h1');
    if(h.length!==1||norm(text(h[0]))!==title||!/(?:^|\s)100\s*г(?:\s|$)/i.test(text(document.body)))return response('product_unknown');
    if(mode==='product')return response('product_ok');
    // Use the nearest actual button, link or exact labelled leaf (site uses div/span controls).
    const leaves=all(document,'button,a,[role="button"],span,div').filter(e=>norm(text(e))==='в корзину'&&!excluded(e)&&!Array.from(e.children).some(c=>visible(c)&&norm(text(c))==='в корзину'));
    const choices=[...new Set(leaves.map(e=>e.closest('button,a,[role="button"]')||e))].filter(actionable).filter(e=>{for(let n=e;n&&n!==document.body;n=n.parentElement){if(excluded(n))return false;if(n.contains(h[0]))return true;}return false;});
    if(choices.length!==1)return response('add_unknown');
    return response(click(choices[0])?'add_clicked':'add_unknown');
  }
  if(path!==cart)return response('cart_unknown');
  if(overlays())return response('cart_unknown');
  // Refuse to infer the contents from a recommendation, from a product name
  // alone, or from the displayed price. Confirm item identity, count and quantity.
  const root=document.body;
  const goods=all(root,'a[href*="/goods/"]').filter(e=>!excluded(e));
  const links=goods.map(e=>{try{return {el:e,path:new URL(e.href).pathname.replace(/\/$/,'')};}catch(_){return null;}}).filter(Boolean);
  const target=links.filter(x=>x.path===product&&norm(text(x.el))===title);
  const other=links.some(x=>x.path!==product);
  const body=text(root);
  const empty=/(?:^|\s)(?:корзина пуста|в корзине пока пусто|в корзине нет товаров|ваша корзина пуста)(?:[.!\s]|$)/i.test(body);
  if(!target.length) {
    // Only an explicit empty cart or observed other product links establishes
    // absence. If the site shows no cart rows, do not add another blindly.
    if(empty&&!links.length)return response('empty');
    if(other&&!links.some(x=>x.path===product))return response('cart_other');
    return response('cart_unknown');
  }
  if(other)return response('cart_other');
  if(mode==='cart')return response('present');
  if(mode!=='verify'&&mode!=='pay')return response('cart_unknown');
  // Count must be independently displayed by the cart, not guessed from a link.
  const countNodes=all(root,'h1,h2,h3,span,div,p,b,strong').filter(e=>!excluded(e)&&!Array.from(e.children).some(c=>visible(c)&&text(c)===text(e)));
  const counts=countNodes.map(e=>text(e).match(/^(?:в корзине\s+|товаров:\s*)?(\d+)\s+(?:товар|товара|товаров|позиция|позиции|позиций)$/i)).filter(Boolean).map(m=>Number(m[1]));
  if(!counts.length||counts.some(n=>n!==1))return response('quantity_unknown');
  // Find the narrowest containing item row with a clearly labelled quantity
  // or visible +/- stepper. Never use a price or weight as a quantity.
  function quantity(row) {
    const values=[];
    for(const e of all(row,'input')){
      const attrs=[e.name,e.id,e.className,e.getAttribute('aria-label'),e.getAttribute('data-testid')].join(' ').toLowerCase();
      if(e.type==='number'||/quantity|\bqty\b|count|количество/.test(attrs)){
        const v=String(e.value).trim();if(/^\d+$/.test(v))values.push(Number(v));else return null;
      }
    }
    for(const e of all(row,'span,div,output')){
      const attrs=[e.id,e.className,e.getAttribute('aria-label'),e.getAttribute('data-testid')].join(' ').toLowerCase();
      if(!/quantity|\bqty\b|count|количество|counter/.test(attrs)||!/^[0-9]+$/.test(text(e)))continue;
      if(!Array.from(e.children).some(c=>visible(c)&&text(c)===text(e)))values.push(Number(text(e)));
    }
    return values.length&&values.every(x=>x===values[0])?values[0]:null;
  }
  const rows=[];
  for(const x of target){let found=null;for(let n=x.el.parentElement;n&&n!==root;n=n.parentElement){if(excluded(n))break;const q=quantity(n);if(q!==null){found={row:n,q};break;}}if(found)rows.push(found);}
  if(!rows.length||rows.some(x=>x.q!==1)||new Set(rows.map(x=>x.row)).size!==1)return response('quantity_unknown');
  // Accept only an explicitly named final amount or the amount printed on the
  // payment button itself. A bare item price is not the final checkout total.
  const pricePattern=/^(?:(?:итого\s+)?к оплате|всего к оплате|итого к списанию|сумма заказа|оплатить)\s*[:\-]?\s*(\d[\d\s]*(?:[.,]\d{1,2})?)\s*(?:₽|руб(?:\.|лей|ля)?|р\.)$/i;
  const paymentPattern=/^(?:перейти к оплате|к оплате|оплата|оплатить)(?:\s*[:\-]?\s*\d[\d\s]*(?:[.,]\d{1,2})?\s*(?:₽|руб(?:\.|лей|ля)?|р\.))?$/i;
  const priceNodes=all(root,'button,a,[role="button"],span,div,p,b,strong,output').filter(e=>!excluded(e));
  const amounts=priceNodes.map(e=>text(e).match(pricePattern)).filter(Boolean).map(m=>Number(m[1].replace(/\s/g,'').replace(',','.')));
  const controls=[...new Set(priceNodes.filter(e=>paymentPattern.test(text(e))&&!Array.from(e.children).some(c=>visible(c)&&text(c)===text(e))).map(e=>e.closest('button,a,[role="button"]')||null).filter(actionable))];
  if(!amounts.length||amounts.some(x=>!Number.isFinite(x)||x<=0||x!==amounts[0]))return response('total_unknown');
  if(!Number.isInteger(cap)||cap<1||amounts[0]>cap)return response('over_limit');
  if(controls.length!==1)return response('payment_missing');
  if(mode==='verify')return response('verified');
  // Do not follow a second button or any bank authorization screen.
  return response(click(controls[0])?'payment_clicked':'payment_missing');
}
function alive(j){return active===j&&!j.cancelled&&port===j.port&&Date.now()<j.expires*1000-500;}
function report(j,status,stage){if(!alive(j))return;try{j.port.postMessage({id:j.id,status,stage});}catch(_) {j.cancelled=true;}}
async function permit(j,stage){
  if(!alive(j))return false;
  j.permit=null;report(j,'permit',stage);
  const end=Date.now()+2500;
  while(alive(j)&&Date.now()<end){if(j.permit===stage){j.permit=null;return true;}await delay(60);}
  return false;
}
async function call(j,tab,mode){
  if(!alive(j))return {status:'cancelled'};
  try {const r=await chrome.scripting.executeScript({target:{tabId:tab},func:inspect,args:[mode,j.expires,j.max_rub]});return r[0]?.result||{status:'failed'};}
  catch(_){return {status:'failed'};}
}
async function wait(j,tab,mode,accept,seconds=12){
  const end=Date.now()+seconds*1000;let r={status:'failed'};
  while(alive(j)&&Date.now()<end){r=await call(j,tab,mode);if(accept.includes(r.status))return r;await delay(250);}
  return alive(j)?r:{status:'cancelled'};
}
async function navigate(j,tab,url){if(!alive(j))return false;await chrome.tabs.update(tab,{url,active:true});return true;}
async function execute(j){
  let stage='start',mutating=false;
  const mark=s=>{stage=s;report(j,'progress',s);};
  const finish=s=>report(j,s,stage);
  try {
    if(!alive(j))return;
    const existing=(await chrome.tabs.query({url:PRODUCT+'*'})).find(t=>!t.incognito&&t.url?.split(/[?#]/)[0]===PRODUCT);
    const tab=existing?existing.id:(await chrome.tabs.create({url:PRODUCT,active:true})).id;
    if(!alive(j)||!Number.isInteger(tab))return;
    if(existing)await chrome.tabs.update(tab,{active:true});
    mark(j.type==='preview'?'preview':'product');
    let r=await wait(j,tab,'product',['product_ok']);
    if(r.status!=='product_ok'){finish('product_unknown');return;}
    if(j.type==='preview'){finish('preview');return;}
    mark('cart');if(!await navigate(j,tab,CART))return;
    r=await wait(j,tab,'cart',['present','empty','cart_other']);
    if(r.status==='cart_other'){finish('cart_other');return;}
    if(r.status==='empty'){
      mark('product');if(!await navigate(j,tab,PRODUCT))return;
      r=await wait(j,tab,'product',['product_ok']);if(r.status!=='product_ok'){finish('product_unknown');return;}
      if(!await permit(j,'add_click')){finish('cancelled');return;}
      stage='add_click';mutating=true;
      r=await call(j,tab,'add');if(r.status!=='add_clicked'){finish('add_unknown');return;}
      await delay(1500);
      mark('cart_verify');if(!await navigate(j,tab,CART))return;
      r=await wait(j,tab,'cart',['present','cart_other']);
      if(r.status!=='present'){finish(r.status==='cart_other'?'cart_other':'add_unknown');return;}
    }else if(r.status!=='present'){finish('cart_unknown');return;}
    mark('cart_verify');r=await wait(j,tab,'verify',['verified','cart_other','over_limit'],8);
    if(r.status!=='verified'){finish(['cart_other','quantity_unknown','total_unknown','over_limit','payment_missing','cart_unknown'].includes(r.status)?r.status:'cart_unknown');return;}
    if(!await permit(j,'payment_click')){finish('cancelled');return;}
    stage='payment_click';mutating=true;
    r=await call(j,tab,'pay');
    finish(r.status==='payment_clicked'?'payment_clicked':r.status==='failed'||r.status==='cancelled'?'unknown_payment':r.status);
  }catch(_){finish(stage==='payment_click'?'unknown_payment':mutating?'add_unknown':'failed');}
}
function connect(){
  if(port)return;
  try{
    const p=chrome.runtime.connectNative(HOST);port=p;
    p.onDisconnect.addListener(()=>{if(port===p){port=null;if(active){active.cancelled=true;active=null;}}});
    p.onMessage.addListener(m=>{
      if(port!==p||!m||typeof m.id!=='string')return;
      if(m.kind==='cancel'){if(active?.id===m.id)active.cancelled=true;return;}
      if(m.kind==='permit'){if(active?.id===m.id)active.permit=m.stage;return;}
      if(m.kind!=='job'||active||!(/^[a-f0-9]{32}$/.test(m.id))||!['preview','purchase'].includes(m.type)||!Number.isFinite(m.expires)||m.expires*1000<Date.now()||m.expires*1000>Date.now()+90000||!(m.type==='preview'?m.max_rub===0:Number.isInteger(m.max_rub)&&m.max_rub>0&&m.max_rub<=100000))return;
      const j={...m,port:p,cancelled:false,permit:null};active=j;
      execute(j).finally(()=>{if(active===j)active=null;});
    });
  }catch(_){port=null;}
}
chrome.runtime.onStartup.addListener(connect);chrome.runtime.onInstalled.addListener(connect);chrome.action.onClicked.addListener(connect);
chrome.alarms.onAlarm.addListener(a=>{if(a.name==='snacks-reconnect')connect();});
chrome.alarms.create('snacks-reconnect',{periodInMinutes:0.5});connect();
