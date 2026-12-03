#!/usr/bin/env python3
"""Jarvis Music V9.6: native shuffle, exact artist fallback and local playlist vocabulary."""
from __future__ import annotations
import argparse
import ast
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from datetime import datetime
from urllib.parse import urlsplit
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler

ROOT = Path.home() / 'Downloads' / 'JarviZX' / 'JarviZX' / 'Jarvis_clean'
BASE = 'http://127.0.0.1:9333'
MARKER = '# JARVIS_MUSIC_CDP_V9'
BASELINE_HASH = 'ad0c854a83d74d8457d7b72f263e374e184eabf60eb41d3846b10fda064b77b1'
V91_HASH = 'a98bde9f32d622af68cea8b1184b8946e7ed3001ccd44f272c38e4e7690dea46'
V92_HASH = 'a6a2e6d32f6d7b37a5d81fb60b7716af0965ded703baf5c612eb69f133b44735'
VERSION = '9.6'
V95_HASH = '68de8ac2e0a6cbe96cfa987ff1c2b14caea8afb3de05ba569604926de69a4b8a'
V94_HASH = 'd97f58a06ca653bd3e2b64f12ec3b6887c5c6164f2d79f43481dfee74bfb2653'
V93_HASH = 'c0e8e1062ad8da61caafa11910a627afc1a8abb1d9bc209ffbe199415ee0dcba'
PREVIOUS_MARKER = '# JARVIS_MUSIC_CDP_V82'
V82_HASH = '18290c2e39dba5d2b5878b5cd3495c23bc7c617c1f71bbc9f4a6db411112e0ba'
# Only the locally supplied V7 module is eligible for modification.
V7_HASH = '3e670e195d6dc8bfb47d47fe91573e983639c5c26d4bed5acc3abe9f70af02e2'

class MusicError(RuntimeError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def local_json(path):
    if path not in ('/json/version', '/json/list'):
        raise MusicError('Unexpected endpoint')
    with build_opener(ProxyHandler({}), NoRedirect()).open(BASE + path, timeout=3) as response:
        return json.loads(response.read(2_000_000))


def select_target(version, targets):
    if 'YandexMusic/' not in version.get('User-Agent', ''):
        raise MusicError('Port 9333 is not identified as Yandex Music')
    pages = []
    for t in targets:
        u = urlsplit(t.get('url', ''))
        w = urlsplit(t.get('webSocketDebuggerUrl', ''))
        if (t.get('type') == 'page' and u.scheme == 'music-application' and u.netloc == 'desktop'
                and w.scheme == 'ws' and w.hostname == '127.0.0.1' and w.port == 9333
                and re.fullmatch(r'/devtools/page/[A-Za-z0-9_-]+', w.path)
                and not w.username and not w.password and not w.query and not w.fragment):
            pages.append(t['webSocketDebuggerUrl'])
    if len(pages) != 1:
        raise MusicError('Exactly one Yandex Music desktop page must be available')
    return pages[0]


# The JS below only accesses the main music UI, not storage, cookies, account,
# IPC, network interception, other browser tabs, or system input.
# CommonTrack/Meta selectors are candidates, not verified against the live app.
JS = r'''(function(op, arg) {
  const desktop = v => {try {const u=new URL(v);return u.protocol==='music-application:'&&u.host==='desktop'&&!u.username&&!u.password;}catch{return false;}};
  if ((location.protocol !== 'music-application:' || location.host !== 'desktop') && !(desktop(location.href)&&desktop(document.URL))) return {error:'Desktop renderer unavailable. Relaunch Yandex Music with CDP.'};
  const txt = e => (e?.textContent || '').trim().replace(/\s+/g,' ');
  const norm = s => String(s || '').trim().toLowerCase().replace(/ё/g,'е').replace(/\s+/g,' ');
  const all = (s, root=document) => Array.from(root.querySelectorAll(s));
  const label = e => norm(e.getAttribute('aria-label') || e.getAttribute('title') || txt(e));
  const rendered = e => !!e && e.getClientRects().length > 0 && getComputedStyle(e).display !== 'none' && !e.closest('[hidden],[aria-hidden="true"]');
  const enabled = e => !e.disabled && e.getAttribute('aria-disabled') !== 'true';
  const player = '[class*="PlayerBar"],[class*="PlaybackBar"],[class*="NowPlaying"],[class*="PlayerQueue"],[data-testid="player-bar"],[data-testid="queue"]';
  const control = 'button,a[href],[role="button"],[role="tab"]';
  const scope = e => rendered(e) && !e.closest(player);
  const unique = a => a.length === 1 ? a[0] : null;
  const tid = e => e?.getAttribute('data-testid') || e?.getAttribute('data-test-id') || '';
  const byId = name => `[data-testid="${name}"],[data-test-id="${name}"]`;
  const isId = (e, name) => tid(e) === name;
  const exact = (names,root=document) => all(control,root).filter(e=>scope(e)&&enabled(e)&&names.includes(label(e)));
  const routeSearch = /\/search(?:\/|$)/i.test(location.pathname);
  const params = new URLSearchParams(location.search);
  const queryInUrl = ['text','query','q','searchText'].map(k=>params.get(k)).find(v=>v!==null) || '';
  const knownField = all(byId('SEARCH_PAGE_SEARCH_INPUT')).filter(e=>routeSearch&&e.tagName==='INPUT'&&scope(e)&&!e.readOnly&&enabled(e));
  const field = knownField.length ? unique(knownField) : unique(all('input').filter(e=>routeSearch&&scope(e)&&!e.readOnly&&enabled(e)&&
    (/search|поиск|найти/i.test([e.type,e.placeholder,e.getAttribute('aria-label'),e.getAttribute('data-testid'),String(e.className)].join(' ')) ||
      (routeSearch && (e.type==='text'||e.type==='search')))));
  const searchLinks=all('a[href]').filter(e=>{if(!scope(e)||!enabled(e))return false;try{const u=new URL(e.getAttribute('href'),location.href);return u.protocol==='music-application:'&&u.host==='desktop'&&/^\/search\/?$/i.test(u.pathname);}catch{return false;}});
  const exactNav=unique(all(byId('NAVBAR_NAVIGATION_ITEM_SEARCH')).filter(e=>scope(e)&&enabled(e)&&e.tagName==='A'));
  const nav = exactNav || unique(searchLinks.filter(e=>e.closest('nav,aside,[class*="Navbar"],[class*="Sidebar"],[class*="Navigation"]'))) || unique(searchLinks)
    || unique(exact(['поиск','search']).filter(e=>e.tagName==='A' || e.closest('nav,aside,[class*="Navbar"],[class*="Sidebar"],[class*="Navigation"]')))
    || unique(exact(['поиск','search']).filter(e=>!field || !e.contains(field)));
  const tabs = exact(['треки','tracks']);
  if(!tabs.length)tabs.push(...all('button,[role=tab]').filter(e=>scope(e)&&enabled(e)&&/SearchPage_tab__/.test(String(e.className))&&/^(?:треки|tracks)(?:\s*\(?[\d\s]+\+?\)?)?$/i.test(txt(e))));
  const tab = unique(tabs);
  const tabSelected = !!tab && (tab.getAttribute('aria-selected')==='true' || tab.getAttribute('aria-pressed')==='true' ||
     tab.getAttribute('aria-current')==='page' || /(?:^|[\s_-])(?:selected|active)(?:[\s_-]|$)/i.test(String(tab.className)) ||
     ['type','filter','tab'].some(k=>['track','tracks'].includes(norm(params.get(k)))) || /\/tracks(?:\/|$)/i.test(location.pathname));
  // Limit discovery to the search page and exclude the global player, queue,
  // search suggestions and dialogs. Infer rows from track-specific landmarks.
  const extraExcluded = '[class*="SearchSuggest"],[class*="Autocomplete"],[role="listbox"],[role="dialog"],[class*="PlayerBar"],[class*="PlayerControls"],[class*="QueuePanel"],footer';
  const inResults = e => scope(e) && !e.closest(extraExcluded);
  const regions = all('[class*="SearchPage_root"],[class*="SearchResults_root"],[data-testid="search-results"],main,[role="main"]').filter(e=>inResults(e)&&tab&&e.contains(tab));
  const knownPages = all(byId('SEARCH_PAGE')).filter(e=>inResults(e)&&tab&&e.contains(tab));
  const region = knownPages.length ? unique(knownPages) : (regions.find(e=>!regions.some(other=>other!==e&&e.contains(other))) || null);
  const knownLists = region ? all(byId('SEARCH_PAGE_RESULTS_TRACK'),region).filter(inResults) : [];
  const trackRegion = unique(knownLists);
  const exactMode = knownPages.length>0 || knownLists.length>0;
  const linkSel = 'a[href*="/track/"],a[href^="/track/"],a[href*="/tracks/"]';
  const titleSel = '[class*="Meta_title"],[class*="TrackTitle"],[class*="Track_title"],[class*="TrackItem_title"],[class*="TrackRow_title"],[data-testid="track-title"],[data-test-id="track-title"]';
  const artistSel = '[class*="Meta_artistCaption"],[class*="Meta_artist"],[class*="Track_artist"],[class*="TrackItem_artist"],[data-testid="track-artist"],[data-test-id="track-artist"],a[href*="/artist/"]';
  const rowSel = '[class*="CommonTrack_root"],[class*="VirtualizedTrack_root"],[class*="TrackRow_root"],[class*="TrackItem_root"],[class*="Track_root__"],[class*="TrackListItem_root"],[class*="CommonTrackWithContextMenu_root"],[data-testid="track-row"],[data-testid="track-item"],[data-test-id="track-row"],[role="row"],[role="listitem"]';
  const buttonSel = 'button,[role="button"]';
  const playName = e => norm([e.getAttribute('aria-label'),e.getAttribute('title'),e.getAttribute('data-testid'),e.getAttribute('data-test-id')].filter(Boolean).join(' '));
  const cls = e => String(e?.getAttribute('class')||'');
  const forbiddenButton = e => /playlist|плейлист|radio|радио|волна|волну|очеред|queue|preview|превью|фрагмент|next|previous|следующ|предыдущ|play[-_ ]all|все треки|всё|все результаты/i.test(playName(e));
  const pauseBtn = e => !forbiddenButton(e) && (isId(e,'PAUSE_BUTTON') || /^(?:пауза|pause|приостановить)(?:[\s:—-]|$)/i.test(label(e)));
  const exactCoverPlay = e => e.tagName==='BUTTON' && isId(e,'PLAY_BUTTON') && !!e.closest(byId('PLAY_BUTTON_WITH_COVER'));
  const playBtn = e => enabled(e)&&!forbiddenButton(e)&&!pauseBtn(e)&&(
      /^(?:воспроизвести|слушать|играть|включить|play)(?:[\s:—-]|$)/i.test(label(e)) ||
      exactCoverPlay(e) ||
      /^(?:play[-_]button|play[-_]track|track[-_]play|play)$/i.test(tid(e)) ||
      /(?:^|\s)(?:CommonTrack_playButton|TrackButton_playButton|TrackItem_playButton|TrackRow_playButton|PlayButton_root)/.test(cls(e)));
  const title = e => e ? (exactMode ? txt(unique(all(byId('TRACK_TITLE'),e))) : txt(e.querySelector(byId('TRACK_TITLE')) || all(titleSel,e).filter(n=>inResults(n)&&txt(n))[0] || all(linkSel,e).find(n=>inResults(n)&&txt(n)))) : '';
  const artistKey = v => String(v||'').normalize('NFKC').toLowerCase().replace(/ё/g,'е').replace(/[^\p{L}\p{N}]/gu,'');
  const artistNames = e => {
    if(!e)return [];
    const nodes=all('[class*="Meta_artistCaption"],[class*="Meta_artists"] a,[class*="Meta_artists"] [role="link"],a[href*="/artist/"],[data-testid="TRACK_ARTIST"],[data-testid="ARTIST_NAME"],[data-testid="ARTIST_TITLE"],a[href*="/artists/"],'+artistSel,e);
    const names=[];
    for(const n of nodes){const t=txt(n);if(t)names.push(t);for(const k of ['aria-label','title']){const v=n.getAttribute(k);if(v)names.push(v);}}
    for(const n of all('[class*="Meta_artists"]',e)){
      const t=txt(n);if(t){names.push(t);if(!n.querySelector('a,[role="link"],[class*="Meta_artistCaption"]'))names.push(...t.split(/[;,·•]/).map(x=>x.trim()));}
    }
    return [...new Set(names.filter(Boolean))];
  };
  const artist = e => {if(!e)return '';const captions=all('[class*="Meta_artistCaption"]',e).map(txt).filter(Boolean);return [...new Set(captions.length?captions:artistNames(e))].join(', ');};
  const key = e => { if(!e)return ''; const a=e.querySelector(byId('TRACK_TITLE')) || all(linkSel,e).find(n=>inResults(n)&&txt(n)); return (a?.getAttribute('href')||'')+'|'+title(e)+'|'+artist(e); };
  const titleNodes = e => {const nodes=all(titleSel+','+linkSel,e).filter(n=>inResults(n)&&txt(n));return nodes.filter(n=>!nodes.some(m=>m!==n&&m.contains(n)));};
  const trackTitles = e => titleNodes(e).map(n=>norm(txt(n)));
  const listContainer = '[role="list"],[role="grid"],[class*="SearchResults_root"],[class*="TrackList_root"],[class*="VirtualList_root"]';
  // A row must contain just one distinct track title and an individual track
  // anchor or artist/duration/known track-row landmark. Never use bare play buttons.
  const rowLike = e => !!e&&e!==region&&inResults(e)&&!e.matches(listContainer)&&!e.contains(tab)&&(!field||!e.contains(field))&&
     trackTitles(e).length===1&&!!title(e)&&(
       !!e.querySelector(linkSel)||!!artist(e)||e.matches(rowSel))&&
     !!(e.querySelector(buttonSel)||e.matches(rowSel));
  const candidates = new Set();
  if(region && !exactMode) {
    all(rowSel,region).filter(rowLike).forEach(e=>candidates.add(e));
    for(const t of all(titleSel+','+linkSel,region).filter(e=>inResults(e)&&txt(e))) {
      // Find the smallest complete row around the title, then expand only
      // until the next track title or the list/filter container is reached.
      let best=null;
      for(let p=t.parentElement;p&&p!==region;p=p.parentElement) {
        if(trackTitles(p).length>1||p.matches(listContainer)||p.contains(tab)||(field&&p.contains(field)))break;
        if(rowLike(p)) {
          const controls=all(buttonSel,p).filter(e=>playBtn(e)||pauseBtn(e));
          if(!best)best=p;
          if(controls.length===1){best=p;break;}
        }
      }
      if(best)candidates.add(best);
    }
  }
  // Collapse wrapper/row duplicates. If two wrappers represent the same DOM
  // track, use the one with its own unambiguous play control.
  const rawRows=[...candidates];
  // Real 5.129.0 structure: do not skip the first card if its button is absent.
  // If the dedicated list exists, never fall back to a generic region/player.
  const rows=exactMode ? (trackRegion ? all(byId('SEARCH_TRACK_CARD'),trackRegion).filter(inResults) : []) : rawRows.filter(e=>!rawRows.some(o=>o!==e&&o.contains(e)&&trackTitles(o).length===1&&title(o)===title(e)&&all(buttonSel,o).filter(n=>playBtn(n)||pauseBtn(n)).length===1));
  rows.sort((a,b)=>a===b?0:a.compareDocumentPosition(b)&Node.DOCUMENT_POSITION_FOLLOWING?-1:1);
  const wanted=artistKey(arg?.artist||'');
  const wantedTitle=artistKey(arg?.title||'');
  const artistMatches=e=>(!wanted || artistNames(e).some(n=>artistKey(n)===wanted))&&(!wantedTitle||artistKey(title(e))===wantedTitle);
  const listKey=rows.slice(0,4).map(key).join('\n');
  const first=rows.find(artistMatches)||null;
  const scrollParents=[];
  if(rows[0])for(let e=rows[0].parentElement;e;e=e.parentElement) {
    if(e.scrollHeight>e.clientHeight+2&&/auto|scroll/.test(getComputedStyle(e).overflowY))scrollParents.push(e);
    if(e===document.body)break;
  }
  const index=rows[0]?.getAttribute('data-index');
  const pos=rows[0]?.getAttribute('aria-posinset');
  const atTop=scrollParents.every(e=>e.scrollTop<3)&&(index==null||Number(index)===0)&&(pos==null||Number(pos)===1);
  const firstKey=key(first);
  // Additional guard: no earlier visible track-title landmark may be skipped.
  const landmarks=exactMode?(trackRegion?all(byId('TRACK_TITLE'),trackRegion).filter(e=>inResults(e)&&txt(e)):[]):(region?all(titleSel+','+linkSel,region).filter(e=>inResults(e)&&txt(e)):[]);
  const preceding=!wanted&&!wantedTitle&&!!first&&landmarks.some(e=>!first.contains(e)&&!!(e.compareDocumentPosition(first)&Node.DOCUMENT_POSITION_FOLLOWING));
  const cover = first ? unique(all(byId('PLAY_BUTTON_WITH_COVER'),first)) : null;
  const coverButtons = cover ? all('button',cover) : [];
  // A hover-only cover button can have opacity 0; DOM click does not need a cursor.
  // An explicit Pause control inside this exact cover is a playback indicator.
  const coverPausedControl = coverButtons.length===1 && pauseBtn(coverButtons[0]) && enabled(coverButtons[0]);
  const active = e => !!e && all(buttonSel,e).some(n=>pauseBtn(n)&&rendered(n)&&getComputedStyle(n).visibility!=='hidden'&&Number(getComputedStyle(n).opacity)>0&&!n.disabled);
  const plays=exactMode ? coverButtons.filter(n=>exactCoverPlay(n)&&playBtn(n)) : (first?all(buttonSel,first).filter(playBtn):[]);
  const play=unique(plays);
  const loadingRoot=trackRegion||region;
  const busy=!!loadingRoot&&(loadingRoot.getAttribute('aria-busy')==='true'||all('[aria-busy="true"],[role="progressbar"],[class*="Skeleton_root"]',loadingRoot).some(n=>rendered(n)&&(!first||first.contains(n)||!!(n.compareDocumentPosition(first)&Node.DOCUMENT_POSITION_FOLLOWING))));
  const state = navigator.mediaSession?.playbackState || '';
  const metaTitle = navigator.mediaSession?.metadata?.title || '';
  const confirmed = !!first && !!title(first) && ((exactMode?coverPausedControl:active(first)) ||
     (state==='playing' && norm(metaTitle)===norm(title(first)) && (!artist(first)||norm(navigator.mediaSession?.metadata?.artist)===norm(artist(first)))));
  const matchQuery = q => !!field && norm(field.value)===norm(q) && routeSearch && (exactMode?!!queryInUrl&&norm(queryInUrl)===norm(q):(!queryInUrl || norm(queryInUrl)===norm(q)));
  const snap = () => ({document_epoch:performance.timeOrigin,search_route:routeSearch, search_navigation:!!nav, search_field:!!field,
    tracks_tab:!!tab, tracks_selected:tabSelected, results_region:!!region, rows:rows.length,
    first_title:first?title(first):'', first_key:firstKey, list_key:listKey, first_play:!!play, artist_match:!!first&&artistMatches(first),
    busy, confirmed, media_state: ['none','paused','playing'].includes(state)?state:'unavailable', exact_track_list:!!trackRegion, exact_cover:!!cover, cover_current:!!cover&&/PlayButtonWithCover_root_current__/.test(cls(cover)), cover_pause:coverPausedControl, at_top:atTop&&!preceding, query_matches:arg?.query ? matchQuery(arg.query):false,
    url_query_matches:arg?.query ? norm(queryInUrl)===norm(arg.query):false,
    has_url_query:!!queryInUrl});
  if(op==='status')return snap();
  if(op==='diagnose') {
    // Include only structural attributes, not account values, page HTML, full
    // URLs, cookies, search history or personal labels. Include only current
    // public result artist labels (up to ten cards) to diagnose name matching.
    const safeClass=e=>cls(e).split(/\s+/).filter(x=>/^[A-Za-z][A-Za-z0-9_-]{0,99}$/.test(x)&&/track|search|meta|list|row|play|cover|card|button|scroll|result|skeleton|virtual/i.test(x)).slice(0,5).join(' ');
    const safeAttr=v=>typeof v==='string'&&/^[a-zA-Z][a-zA-Z0-9_-]{0,79}$/.test(v)&&/track|search|meta|list|row|play|cover|card|button|scroll|result|skeleton|virtual/i.test(v)?v:null;
    const brief=e=>e?{tag:e.tagName,role:safeAttr(e.getAttribute('role')),testid:safeAttr(e.getAttribute('data-testid')||e.getAttribute('data-test-id')),class:safeClass(e),is_track_link:e.matches(linkSel),is_play:playBtn(e),is_pause:pauseBtn(e),children:e.children.length}:null;
    const path=e=>{const out=[];for(let p=e;p&&p!==region&&out.length<6;p=p.parentElement)out.push(brief(p));return out;};
    const relevant=region?all('a,button,[role="button"],[role="row"],[role="listitem"],[class*="Track"],[class*="Meta"],[class*="Cover"],[class*="PlayButton"],[class*="SearchResults"],[class*="Virtual"],[data-testid],[data-test-id]',region).filter(e=>inResults(e)&&(safeClass(e)||safeAttr(e.getAttribute('data-testid')||e.getAttribute('data-test-id'))||e.matches(linkSel)||e.matches(buttonSel))):[];
    const uniqueStruct=[];const seen=new Set();
    for(const e of relevant){const x=brief(e);const k=JSON.stringify(x);if(!seen.has(k)){seen.add(k);uniqueStruct.push(x);}if(uniqueStruct.length>=70)break;}
    const likely=region?all('a,button,[role="button"],[class*="Track"],[class*="Meta"]',region).filter(e=>inResults(e)&&(e.matches(linkSel)||playBtn(e)||pauseBtn(e)||e.matches(titleSel))).slice(0,12):[];
    const coverControls=coverButtons.map(e=>({element:brief(e),label_kind:pauseBtn(e)?'pause':/^(?:воспроизвести|слушать|играть|включить|play)(?:[\s:—-]|$)/i.test(label(e))?'play':'unknown',disabled:!enabled(e),icons:all('svg,[data-testid],[data-test-id]',e).slice(0,8).map(brief)}));
    const report=snap();for(const k of ['document_epoch','first_title','first_key','list_key'])delete report[k];
    return {...report,artist_candidates:rows.slice(0,10).map(e=>artistNames(e).slice(0,5).map(x=>x.slice(0,120))),cover_controls:coverControls,nav:brief(nav),input:brief(field),tab:brief(tab),region:brief(region),row:brief(first),row_buttons:first?all(buttonSel,first).slice(0,16).map(brief):[],play:brief(play),input_count:all('input').length,track_landmarks:landmarks.length,earlier_landmark:preceding,structural_elements:uniqueStruct,landmark_ancestors:likely.map(path)};
  }
  if(op==='navigate') { if(routeSearch&&field)return {ok:true}; if(!nav)return {error:'Search navigation not unique'}; nav.click();return {ok:true}; }
  if(op==='query') {
    if(!field)return {error:'Search input not unique'};
    const setter=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;
    setter.call(field,arg.query);
    field.dispatchEvent(new Event('input',{bubbles:true}));
    field.dispatchEvent(new Event('change',{bubbles:true}));
    // DOM events on the music input only, not OS keyboard input.
    field.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',code:'Enter',bubbles:true,cancelable:true}));
    field.dispatchEvent(new KeyboardEvent('keyup',{key:'Enter',code:'Enter',bubbles:true,cancelable:true}));
    return {ok:true};
  }
  if(op==='tracks') {
    if(!matchQuery(arg.query))return {error:'Search query not confirmed'};
    if(tabSelected)return {ok:true};if(!tab)return {error:'Tracks tab not unique'};
    tab.click();return {ok:true};
  }
  if(op==='scroll_results') {
    if(!matchQuery(arg.query)||!tabSelected||!region)return {error:'Search list not confirmed'};
    scrollParents.forEach(e=>{e.scrollTop=0;});return {ok:true};
  }
  if(op==='play_first') {
    if(!atTop||preceding||!matchQuery(arg.query)||!tabSelected||busy||!first||!title(first)||firstKey!==arg.key)return {error:'First search result changed'};
    if(confirmed)return {ok:true,already:true};
    if(!play)return {error:'First row play control not unique'};
    play.click();return {ok:true};
  }
  return {error:'Unknown operation'};
})'''


LIKES_JS = r'''(function(op,arg){
  const desktop = v => {try {const u=new URL(v);return u.protocol==='music-application:'&&u.host==='desktop'&&!u.username&&!u.password;}catch{return false;}};
  if((location.protocol!=='music-application:'||location.host!=='desktop')&&!(desktop(location.href)&&desktop(document.URL)))return {error:'Desktop renderer unavailable. Relaunch Yandex Music with CDP.'};
  const all=(s,r=document)=>Array.from(r.querySelectorAll(s));
  const norm=s=>String(s||'').trim().toLowerCase().replace(/ё/g,'е').replace(/\s+/g,' ');
  const txt=e=>String(e?.textContent||'').trim().replace(/\s+/g,' ');
  const cls=e=>String(e?.getAttribute('class')||'');
  const tid=e=>e?.getAttribute('data-testid')||e?.getAttribute('data-test-id')||'';
  const id=s=>`[data-testid="${s}"],[data-test-id="${s}"]`;
  const label=e=>norm(e?.getAttribute('aria-label')||e?.getAttribute('title')||txt(e));
  const rendered=e=>!!e&&e.getClientRects().length>0&&getComputedStyle(e).display!=='none'&&!e.closest('[hidden],[aria-hidden="true"]');
  const enabled=e=>!!e&&!e.disabled&&e.getAttribute('aria-disabled')!=='true';
  const unique=a=>a.length===1?a[0]:null;
  const controls='button,a[href],[role="button"],[role="tab"]';
  const isName=e=>label(e)==='мне нравится';
  const player='[class*="PlayerBar"],[class*="PlayerControls"],[class*="PlaybackBar"],[class*="PlayerDesktop"],[class*="PlayerQueue"],[class*="NowPlaying"],footer,[data-testid="PLAYER"]';
  const excluded=player+', [role="dialog"], [role="listbox"], [class*="SearchSuggest"], [class*="ContextMenu"]';
  const outside=e=>rendered(e)&&!e.closest(excluded);
  const route=location.pathname;
  const collectionRoute=/\/collection(?:\/|$)/i.test(route);
  const playlistRoute=/\/playlists?(?:\/|$)|\/collection\/(?:tracks|likes|liked)(?:\/|$)/i.test(route);
  const heading=unique(all('h1,[role="heading"][aria-level="1"],'+id('PLAYLIST_TITLE')).filter(e=>outside(e)&&isName(e)).filter((e,i,a)=>!a.some(x=>x!==e&&x.contains(e))));
  const roots=heading?all('[class*="PlaylistPage_root"],[class*="PlaylistPage_content"],'+id('PLAYLIST_PAGE')+',main,[role="main"]').filter(e=>outside(e)&&e.contains(heading)):[];
  const pageRoots=roots.filter(e=>e.matches('[class*="PlaylistPage_root"],'+id('PLAYLIST_PAGE')));
  const root=(pageRoots.length?pageRoots:roots).find(e=>!(pageRoots.length?pageRoots:roots).some(x=>x!==e&&x.contains(e)))||null;
  const full=!!heading&&!!root&&(playlistRoute||!!root.matches('[class*="PlaylistPage_root"],'+id('PLAYLIST_PAGE')));
  const validLocalLink=e=>{if(e.tagName!=='A')return true;try{const u=new URL(e.getAttribute('href'),location.href);return u.protocol==='music-application:'&&u.host==='desktop';}catch{return false;}};
  const collection=unique(all(id('NAVBAR_NAVIGATION_ITEM_COLLECTION')).filter(e=>outside(e)&&enabled(e)&&validLocalLink(e)))||unique(all(controls).filter(e=>outside(e)&&enabled(e)&&label(e)==='коллекция'&&validLocalLink(e)));
  const likeLabel=e=>isName(e)||(/^мне нравится\s+[\d\s]+\s+трек(?:а|ов)?$/.test(label(e)))||all('h2,h3,[role="heading"]',e).some(isName);
  const likesLink=collectionRoute&&!full?unique(all(controls).filter(e=>outside(e)&&enabled(e)&&validLocalLink(e)&&likeLabel(e)).filter((e,i,a)=>!a.some(x=>x!==e&&e.contains(x)))):null;
  const inside=e=>full&&root.contains(e)&&outside(e);
  const selected=e=>e.getAttribute('aria-selected')==='true'||e.getAttribute('aria-pressed')==='true'||/(?:^|[\s_-])(?:selected|active|checked)(?:[\s_-]|$)/i.test(cls(e));
  const filters=full?all('button,[role="tab"]',root).filter(e=>inside(e)&&enabled(e)):[];
  const allFilter=unique(filters.filter(e=>['все','все треки','выделено все','всё','all','all tracks'].includes(label(e))));
  const filterTabs=filters.filter(e=>e.getAttribute('role')==='tab'||/filter|mood|genre/i.test(cls(e)));
  const filterOk=(!allFilter&&!filterTabs.some(selected))||(!!allFilter&&selected(allFilter));
  const searchFields=full?all('input',root).filter(e=>inside(e)&&!e.readOnly&&enabled(e)&&(/search|поиск|найти/i.test([e.type,e.placeholder,e.getAttribute('aria-label'),tid(e),cls(e)].join(' ')))):[];
  const filled=searchFields.filter(e=>e.value.trim());
  const titleSel=id('TRACK_TITLE')+','+id('TRACK_NAME')+',[class*="Meta_title__"],[class*="TrackTitle_title__"],[class*="CommonTrack_title__"],[class*="Track_title__"],a[href*="/track/"]';
  const coverSel=id('PLAY_BUTTON_WITH_COVER')+',[class*="PlayButtonWithCover_root__"]';
  const titleElements=e=>all(titleSel,e).filter(n=>inside(n)&&txt(n)).filter((n,i,a)=>!a.some(x=>x!==n&&x.contains(n)));
  const titleNodes=full?titleElements(root):[];
  const rows=[];
  for(const t of titleNodes){
    let p=t.parentElement;
    while(p&&p!==root){
      if(titleElements(p).length!==1)break;
      if(all(coverSel,p).length===1){if(!rows.includes(p))rows.push(p);break;}
      p=p.parentElement;
    }
  }
  // Exact playlist row IDs are present in the user's desktop 5.129.0.
  // Retain an incomplete first row instead of skipping to the second.
  const exactRows=full?all(id('TRACK_PLAYLIST'),root).filter(inside):[];
  if(exactRows.length)rows.splice(0,rows.length,...exactRows);
  const first=rows[0]||null;
  const title=e=>e?txt(titleElements(e)[0]):'';
  const artists=e=>e?all('[class*="Meta_artistCaption"]',e).map(txt).filter(Boolean).join(', '):'';
  const key=e=>e?(titleElements(e)[0]?.getAttribute('href')||'')+'|'+title(e)+'|'+artists(e):'';
  const cover=e=>e?unique(all(coverSel,e)):null;
  const pause=e=>tid(e)==='PAUSE_BUTTON'||/^(пауза|pause|приостановить)(?:$|[\s:—-])/.test(label(e));
  const play=e=>enabled(e)&&!pause(e)&&(tid(e)==='PLAY_BUTTON'||/^(воспроизвести|слушать|play|включить)(?:$|[\s:—-])/.test(label(e)));
  const coverButton=e=>{const c=cover(e);return c?unique(all('button',c).filter(n=>play(n)||pause(n))):null;};
  const firstButton=coverButton(first);
  const mediaState=navigator.mediaSession?.playbackState||'';
  const mediaTitle=navigator.mediaSession?.metadata?.title||'';
  const mediaArtist=navigator.mediaSession?.metadata?.artist||'';
  // A current cover plus the actual player bar's pause control is evidence
  // of playback even if the row button is still labeled PLAY_BUTTON.
  const playerBar=unique(all(id('PLAYERBAR_DESKTOP')).filter(rendered));
  const barPaused=playerBar?unique(all(id('PAUSE_BUTTON'),playerBar).filter(e=>rendered(e)&&enabled(e))):null;
  const playing=e=>!!e&&((!!coverButton(e)&&pause(coverButton(e)))||
    (!!cover(e)&&/PlayButtonWithCover_root_current__/.test(cls(cover(e)))&&!!barPaused)||
    (mediaState==='playing'&&norm(mediaTitle)===norm(title(e))&&!!mediaTitle&&(!artists(e)||norm(mediaArtist)===norm(artists(e)))));
  const activeRows=rows.filter(playing);
  const activeKey=activeRows.length===1?key(activeRows[0]):'';
  const scrolls=[];
  if(first)for(let e=first.parentElement;e;e=e.parentElement){if(e.scrollHeight>e.clientHeight+2&&/auto|scroll/.test(getComputedStyle(e).overflowY))scrolls.push(e);if(e===root)break;}
  if(full&&!first)for(const e of [root,...all('[class*="VirtualList"],[class*="Scroll"],[role="list"],[class*="PlaylistPage"]',root)]){if(e.scrollHeight>e.clientHeight+2&&/auto|scroll/.test(getComputedStyle(e).overflowY))scrolls.push(e);}
  const preceding=!!first&&titleNodes.some(t=>!first.contains(t)&&!!(t.compareDocumentPosition(first)&Node.DOCUMENT_POSITION_FOLLOWING));
  const position=first?.closest('[data-index],[aria-posinset]');
  const index=position?.getAttribute('data-index'),pos=position?.getAttribute('aria-posinset');
  const atTop=!!first&&!preceding&&scrolls.every(e=>e.scrollTop<3)&&(index==null||Number(index)===0)&&(pos==null||Number(pos)===1);
  const loadingSel='[aria-busy="true"],[class*="Skeleton_root"],[role="progressbar"],[class*="PlaylistTrackShimmer_root"],[class*="PlaylistPageItem_shimmerItem"]';
  // Virtualized playlists keep loading placeholders after the loaded rows.
  // Report page-wide loading, but only block on the first row or an earlier
  // track placeholder. A stable, enabled first row is enough to start.
  const pageLoading=full?all(loadingSel,root).filter(rendered):[];
  const busy=full&&(root.getAttribute('aria-busy')==='true'||pageLoading.length>0);
  const firstLoading=!!first&&(first.matches(loadingSel)||pageLoading.some(e=>first.contains(e)));
  const trackPlaceholder=e=>/PlaylistTrackShimmer_root|PlaylistPageItem_shimmerItem/.test(cls(e)) || (!!e.closest('[class*="PlaylistPage_content"],[class*="VirtualList"]')&&e.matches('[class*="Skeleton_root"]'));
  const earlierLoading=!!first&&pageLoading.some(e=>trackPlaceholder(e)&&!e.contains(first)&&!first.contains(e)&&!!(e.compareDocumentPosition(first)&Node.DOCUMENT_POSITION_FOLLOWING));
  const firstReady=!!first&&!firstLoading&&!earlierLoading&&titleElements(first).length===1&&!!title(first)&&!!key(first)&&!!firstButton&&enabled(firstButton)&&(play(firstButton)||pause(firstButton));
  const ready=full&&filterOk&&!filled.length&&atTop&&firstReady;
  // Native player shuffle only, not a playlist radio, queue, or unrelated button.
  const buttonPool=all('button,[role="button"]').filter(e=>rendered(e)&&!e.closest('[role="dialog"],[class*="ContextMenu"],[class*="PlayerQueue"]'));
  const inPlayer=e=>!!e.closest(player);
  const shuffleLabel=e=>/^(?:перемешать(?: треки| плейлист)?|случайный порядок|shuffle(?: tracks)?|(?:включить|выключить|отключить) (?:перемешивание|случайный порядок)|(?:enable|disable|turn (?:on|off)) shuffle)(?:$|[\s:—.!-])/.test(label(e));
  const shuffleIds=['SHUFFLE_BUTTON','SHUFFLE_BUTTON_ON','SHUFFLE_BUTTON_OFF','PLAYER_SHUFFLE_BUTTON','PLAYERBAR_SHUFFLE_BUTTON'];
  const shuffle=unique(playerBar?all('button',playerBar).filter(e=>rendered(e)&&shuffleIds.includes(tid(e))):[])||unique(buttonPool.filter(e=>shuffleIds.includes(tid(e))&&inPlayer(e)&&(!root||!root.contains(e))))||unique(buttonPool.filter(e=>inPlayer(e)&&shuffleLabel(e)));
  function shuffleState(e){
    if(!e)return null;
    const byName=tid(e)==='SHUFFLE_BUTTON_ON'?true:tid(e)==='SHUFFLE_BUTTON_OFF'?false:null;
    for(const k of ['aria-pressed','aria-checked','data-active','data-checked']){const v=e.getAttribute(k);if(v==='true'||v==='false'){const b=v==='true';return byName!==null&&byName!==b?null:b;}}
    if(byName!==null)return byName;
    const state=e.getAttribute('data-state');if(['checked','on','active'].includes(state))return true;if(['unchecked','off','inactive'].includes(state))return false;
    const l=label(e);if(/^(выключить|отключить|disable|turn off) (перемешивание|случайный порядок|shuffle)/.test(l))return true;if(/^(включить|enable|turn on) (перемешивание|случайный порядок|shuffle)/.test(l))return false;
    if(/(?:^|[\s_-])(?:active|selected|checked|enabled)(?:[\s_-]|$)/i.test(cls(e)))return true;
    if(/(?:^|[\s_-])(?:inactive|unselected|unchecked|off)(?:[\s_-]|$)/i.test(cls(e)))return false;
    return null;
  }
  const shuffleOn=shuffleState(shuffle);
  const next=unique(playerBar?all(id('NEXT_TRACK_BUTTON'),playerBar).filter(e=>rendered(e)):[])||unique(buttonPool.filter(e=>['NEXT_TRACK_BUTTON','NEXT_BUTTON','PLAYER_NEXT_BUTTON'].includes(tid(e))&&inPlayer(e)&&(!root||!root.contains(e))))||unique(buttonPool.filter(e=>inPlayer(e)&&/^(следующий трек|следующая композиция|next track|next)(?:$|[\s:—.!-])/.test(label(e))));
  const snapshot=()=>({collection_route:collectionRoute,collection_link:!!collection,likes_link:!!likesLink,full_playlist:full,title_landmarks:titleNodes.length,rows:rows.length,filters_ok:filterOk,all_filter:!!allFilter,filled_searches:filled.length,at_top:atTop,busy,page_loading_count:pageLoading.length,first_loading:firstLoading,earlier_loading:earlierLoading,first_ready:firstReady,ready,first_key:key(first),first_title:title(first),first_play:!!firstButton&&play(firstButton),first_playing:playing(first),active_key:activeKey,media_state:mediaState,media_title:mediaTitle,media_artist:mediaArtist,shuffle_control:!!shuffle,shuffle_enabled:enabled(shuffle),shuffle_on:shuffleOn,next_control:!!next&&enabled(next)});
  if(op==='likes_status')return snapshot();
  if(op==='likes_diagnose'){
    const safe=s=>String(s||'').split(/\s+/).filter(x=>/^[A-Za-z][A-Za-z0-9_-]{0,99}$/.test(x)&&/playlist|collection|track|play|shuffle|next|cover|filter|search|button|queue|page/i.test(x)).slice(0,5).join(' ');
    const brief=e=>e?{tag:e.tagName,testid:safe(tid(e)),class:safe(cls(e)),pressed:e.getAttribute('aria-pressed'),checked:e.getAttribute('aria-checked'),state:shuffleState(e),enabled:enabled(e)}:null;
    const s=snapshot();delete s.first_key;delete s.first_title;delete s.active_key;delete s.media_title;delete s.media_artist;
    return {...s,heading:brief(heading),root:brief(root),first:brief(first),first_button:brief(firstButton),shuffle:brief(shuffle),next:brief(next),title_landmarks:titleNodes.length,root_candidates:roots.map(brief),filter_controls:filterTabs.slice(0,20).map(brief),scroll_containers:scrolls.map(e=>({...brief(e),at_top:e.scrollTop<3})),structure:all('[data-testid],[data-test-id],button,h1,h2,[class*="Playlist"],[class*="Track"],[class*="VirtualList"],[class*="Meta_"]').filter(e=>rendered(e)&&(safe(tid(e))||safe(cls(e)))).reduce((a,e)=>{const b=brief(e);if(a.length<160&&!a.some(x=>JSON.stringify(x)===JSON.stringify(b)))a.push(b);return a;},[])};
  }
  if(op==='likes_collection'){if(full||collectionRoute)return {ok:true};if(!collection)return {error:'Collection navigation unavailable'};collection.click();return {ok:true};}
  if(op==='likes_open'){if(full)return {ok:true};if(!likesLink)return {error:'Unique liked playlist link unavailable'};likesLink.click();return {ok:true};}
  if(!full)return {error:'Full liked playlist not confirmed'};
  if(op==='likes_reset'){
    if(filled.length>1)return {error:'Ambiguous playlist search'};
    if(filled.length===1){const e=filled[0];Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(e,'');e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));}
    if(allFilter&&!selected(allFilter))allFilter.click();
    scrolls.forEach(e=>{e.scrollTop=0;});return {ok:true};
  }
  if(op==='likes_play_first'){
    if(!ready||key(first)!==arg.key)return {error:'First liked track not confirmed'};
    if(playing(first))return {ok:true,already:true};
    if(!firstButton||!play(firstButton))return {error:'First liked track play control unavailable'};
    firstButton.click();return {ok:true};
  }
  if(op==='likes_shuffle'){
    if(!ready||!playing(first)||key(first)!==arg.key)return {error:'Liked playlist playback not confirmed'};
    if(!shuffle||!enabled(shuffle)||shuffleOn===null)return {error:'Native shuffle state unavailable'};
    if(shuffleOn!==arg.enabled)shuffle.click();return {ok:true};
  }
  if(op==='likes_next'){
    if(!ready||!playing(first)||key(first)!==arg.key||shuffleOn!==true||!next||!enabled(next))return {error:'Shuffled playlist next control unavailable'};
    next.click();return {ok:true};
  }
  return {error:'Unknown playlist operation'};
})'''


TRANSPORT_JS = r'''(function(op,arg){
  const desktop = v => {try {const u=new URL(v);return u.protocol==='music-application:'&&u.host==='desktop'&&!u.username&&!u.password;}catch{return false;}};
  if((location.protocol!=='music-application:'||location.host!=='desktop')&&!(desktop(location.href)&&desktop(document.URL)))return {error:'Desktop renderer unavailable. Relaunch Yandex Music with CDP.'};
  const all=(s,r=document)=>Array.from(r.querySelectorAll(s));
  const norm=s=>String(s||'').trim().toLowerCase().replace(/ё/g,'е').replace(/\s+/g,' ');
  const tid=e=>e?.getAttribute('data-testid')||e?.getAttribute('data-test-id')||'';
  const label=e=>norm(e?.getAttribute('aria-label')||e?.getAttribute('title')||e?.textContent);
  const rendered=e=>!!e&&e.getClientRects().length>0&&getComputedStyle(e).display!=='none'&&!e.closest('[hidden],[aria-hidden="true"]');
  const enabled=e=>!!e&&!e.disabled&&e.getAttribute('aria-disabled')!=='true';
  const player='[class*="PlayerBar"],[class*="PlayerControls"],[class*="PlaybackBar"],[class*="PlayerDesktop"],[data-testid="PLAYER"],[data-testid="PLAYER_BAR"],footer';
  const excluded='[data-testid="PLAY_BUTTON_WITH_COVER"],[data-test-id="PLAY_BUTTON_WITH_COVER"],[class*="PlayerQueue"],[class*="ContextMenu"],[role="dialog"],[role="listbox"],[class*="SearchSuggest"]';
  const pause=e=>tid(e)==='PAUSE_BUTTON'||tid(e)==='PLAYER_PAUSE_BUTTON'||/^(?:пауза|pause|приостановить)(?:$|[\s:—-])/.test(label(e));
  const play=e=>!pause(e)&&(tid(e)==='PLAY_BUTTON'||tid(e)==='PLAYER_PLAY_BUTTON'||/^(?:play|воспроизвести|продолжить|слушать)(?:$|[\s:—-])/.test(label(e)));
  const controls=all('button,[role="button"]').filter(e=>rendered(e)&&enabled(e)&&!e.closest(excluded)&&e.closest(player)&&(pause(e)||play(e)));
  const activeCovers=all('[data-testid="PLAY_BUTTON_WITH_COVER"],[data-test-id="PLAY_BUTTON_WITH_COVER"]').filter(e=>rendered(e)&&/PlayButtonWithCover_root_current__/.test(String(e.className))&&!e.closest('[role="dialog"],[class*="PlayerQueue"]'));
  const coverControls=activeCovers.length===1?all('button',activeCovers[0]).filter(e=>enabled(e)&&(pause(e)||play(e))):[];
  const bar=all('[data-testid="PLAYERBAR_DESKTOP"],[data-test-id="PLAYERBAR_DESKTOP"]').filter(rendered);
  const native=bar.length===1?all('button',bar[0]).filter(e=>enabled(e)&&['PLAY_BUTTON','PAUSE_BUTTON','PLAYER_PLAY_BUTTON','PLAYER_PAUSE_BUTTON'].includes(tid(e))):[];
  const chosen=native.length===1?native[0]:controls.length===1?controls[0]:controls.length===0&&coverControls.length===1?coverControls[0]:null;
  const state=navigator.mediaSession?.playbackState||'';
  const controlState=chosen?(pause(chosen)?'playing':'paused'):'unknown';
  // A known player control is stronger evidence than mediaSession='none',
  // which some Electron apps leave unset. Contradictory explicit states fail.
  const conflict=(state==='playing'&&controlState==='paused')||(state==='paused'&&controlState==='playing');
  const effective=native.length===1?controlState:conflict?'unknown':controlState!=='unknown'?controlState:['paused','playing'].includes(state)?state:'unknown';
  const snapshot=()=>({state:effective,media_state:['paused','playing','none'].includes(state)?state:'unknown',control_state:controlState,control:!!chosen,global_candidates:controls.length,current_covers:activeCovers.length,conflict});
  const volumeScope=bar.length===1?bar[0]:null;
  const volumeButton=volumeScope?all('button',volumeScope).find(e=>tid(e)==='CHANGE_VOLUME_BUTTON'):null;
  const volumeName=e=>[tid(e),e.getAttribute('aria-label'),e.getAttribute('title'),e.getAttribute('class')].filter(Boolean).join(' ');
  const volumeRoots=volumeScope?all('[class*="Volume"],[class*="volume"],[data-testid*="VOLUME"],[data-test-id*="VOLUME"]',volumeScope):[];
  // The volume popup may be rendered in a portal. Only accept a specifically named
  // slider or one inside a volume wrapper; never the playback progress control.
  const rangePool=all('input[type="range"],[role="slider"]');
  const volumeRanges=rangePool.filter(e=>enabled(e)&&rendered(e)&&(
    /volume|громк/i.test(volumeName(e)) || volumeRoots.some(r=>r.contains(e)) ||
    !!e.closest('[class*="VolumeSlider"],[class*="VolumeControl"],[class*="ChangeVolume"],[data-testid="VOLUME_SLIDER"],[data-test-id="VOLUME_SLIDER"]'))&&
    !/progress|timecode|seek|позици/i.test(volumeName(e)));
  const range=volumeRanges.length===1?volumeRanges[0]:null;
  function volumeValue(){
    if(!range)return null;
    const min=Number(range.getAttribute('min')??range.getAttribute('aria-valuemin')??0),max=Number(range.getAttribute('max')??range.getAttribute('aria-valuemax')??100);
    const raw=range.tagName==='INPUT'?range.value:range.getAttribute('aria-valuenow');
    const value=Number(raw);return raw!==null&&Number.isFinite(value)&&max>min?Math.round(100*(value-min)/(max-min)):null;
  }
  if(op==='transport_volume_status')return {control:!!volumeButton,slider:!!range,percent:volumeValue(),candidates:volumeRanges.length,input:range?.tagName==='INPUT'};
  if(op==='transport_volume_reveal'){
    if(!volumeButton)return {error:'Native volume button unavailable'};
    // DOM hover only. Clicking the speaker icon may mute instead of opening a slider.
    for(const e of [volumeButton.parentElement,volumeButton])if(e){for(const name of ['pointerover','mouseover','mouseenter'])e.dispatchEvent(new MouseEvent(name,{bubbles:name!=='mouseenter',cancelable:true}));}
    return {ok:true};
  }
  if(op==='transport_volume_set'){
    if(!range||range.tagName!=='INPUT')return {error:'Native volume range unavailable'};
    const p=Number(arg.percent);if(!Number.isInteger(p)||p<0||p>100)return {error:'Invalid volume'};
    const min=Number(range.getAttribute('min')??0),max=Number(range.getAttribute('max')??100);
    if(!Number.isFinite(min)||!Number.isFinite(max)||max<=min)return {error:'Invalid volume range'};
    const setter=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;
    setter.call(range,String(min+(max-min)*p/100));
    range.dispatchEvent(new Event('input',{bubbles:true}));range.dispatchEvent(new Event('change',{bubbles:true}));
    return {ok:true};
  }
  if(op==='transport_status')return snapshot();
  if(op==='transport_pause'){
    if(effective==='paused')return {ok:true,already:true};
    if(effective!=='playing'||!chosen||!pause(chosen))return {error:'Unique active music pause control unavailable'};
    chosen.click();return {ok:true};
  }
  if(op==='transport_play'){
    if(effective==='playing')return {ok:true,already:true};
    if(!chosen||!play(chosen))return {error:'Unique music play control unavailable'};
    chosen.click();return {ok:true};
  }
  const meta=navigator.mediaSession?.metadata;
  const identity=()=>{const title=meta?.title||'';const artist=meta?.artist||'';const barTitle=bar.length===1?Array.from(bar[0].querySelectorAll('[data-testid="TRACK_TITLE"],[class*="Meta_title__"]')).map(e=>String(e.textContent||'').trim()).filter(Boolean)[0]||'':'';return title||barTitle?{title:title||barTitle,artist}:{};};
  if(op==='transport_identity')return {...snapshot(),...identity()};
  if(op==='transport_next'||op==='transport_previous'){
    const wanted=op==='transport_next'?'NEXT_TRACK_BUTTON':'PREVIOUS_TRACK_BUTTON';
    const buttons=bar.length===1?all('button',bar[0]).filter(e=>tid(e)===wanted&&enabled(e)):[];
    if(buttons.length!==1)return {error:'Native next/previous control unavailable'};
    buttons[0].click();return {ok:true};
  }
  return {error:'Unknown transport operation'};
})'''


ARTIST_JS = r'''(function(op,arg){
  const desktop = v => {try {const u=new URL(v);return u.protocol==='music-application:'&&u.host==='desktop'&&!u.username&&!u.password;}catch{return false;}};
  if((location.protocol!=='music-application:'||location.host!=='desktop')&&!(desktop(location.href)&&desktop(document.URL)))return {error:'Desktop renderer unavailable. Relaunch Yandex Music with CDP.'};
  const all=(s,r=document)=>Array.from(r.querySelectorAll(s));
  const id=s=>`[data-testid="${s}"],[data-test-id="${s}"]`;
  const txt=e=>String(e?.textContent||'').trim().replace(/\s+/g,' ');
  const norm=v=>String(v||'').normalize('NFKC').toLowerCase().replace(/ё/g,'е').replace(/[^\p{L}\p{N}]/gu,'');
  const wanted=norm(arg.artist);
  const rendered=e=>!!e&&e.getClientRects().length>0&&getComputedStyle(e).display!=='none'&&!e.closest('[hidden],[aria-hidden="true"]');
  const enabled=e=>!!e&&!e.disabled&&e.getAttribute('aria-disabled')!=='true';
  const excluded='[data-testid="PLAYERBAR_DESKTOP"],[class*="PlayerBar"],[class*="PlayerQueue"],[role="dialog"],[role="listbox"],[class*="SearchSuggest"],footer';
  const safe=e=>rendered(e)&&!e.closest(excluded);
  const unique=a=>a.length===1?a[0]:null;
  const nameMatch=e=>!!wanted&&[txt(e),e.getAttribute('aria-label'),e.getAttribute('title')].some(x=>norm(x)===wanted);
  const search=/\/search(?:\/|$)/i.test(location.pathname);
  const sr=search?unique(all(id('SEARCH_PAGE')).filter(safe)):null;
  const tab=sr?unique(all('button,[role="tab"]',sr).filter(e=>safe(e)&&enabled(e)&&/^(?:исполнители|artists)(?:\s*\(?\d+\)?\s*)?$/i.test(txt(e)))):null;
  const tabSelected=!!tab&&(tab.getAttribute('aria-selected')==='true'||tab.getAttribute('aria-pressed')==='true'||/(?:^|[\s_-])selected(?:[\s_-]|$)/i.test(String(tab.className)));
  const artistRegion=sr?unique(all(id('SEARCH_PAGE_RESULTS_ARTIST')+','+id('SEARCH_PAGE_RESULTS_ARTISTS'),sr).filter(safe)):null;
  // Only use artist anchors from an actual artist results region or selected artist tab.
  const searchRoot=artistRegion||(tabSelected?sr:null);
  function localArtist(e){try{const u=new URL(e.getAttribute('href'),'music-application://desktop/');return u.protocol==='music-application:'&&u.host==='desktop'&&/^\/artists?\/[^/]+\/?$/i.test(u.pathname)?u.pathname.replace(/\/$/,''):'';}catch{return '';}}
  const links=searchRoot?all('a[href]',searchRoot).filter(e=>safe(e)&&enabled(e)&&nameMatch(e)&&localArtist(e)):[];
  const paths=[...new Set(links.map(localArtist))];
  const link=paths.length===1?links[0]:null;
  const artistRoute=/^\/artists?\/[^/]+(?:\/|$)/i.test(location.pathname);
  const heading=artistRoute?unique(all('h1,[role="heading"][aria-level="1"]').filter(e=>safe(e)&&nameMatch(e))):null;
  const root=heading?(all(id('ARTIST_PAGE')+',main,[role="main"]').filter(e=>safe(e)&&e.contains(heading)).sort((a,b)=>a.contains(b)?1:b.contains(a)?-1:0)[0]||null):null;
  const page=!!root&&!!heading&&(!arg.path||location.pathname.replace(/\/$/,'')===arg.path);
  const rows=page?all([id('TRACK_ARTIST'),id('ARTIST_TRACK_CARD'),id('SEARCH_TRACK_CARD'),id('TRACK_CARD'),id('TRACK_PLAYLIST'),'[class*="CommonTrack_root"]','[class*="EntityCard_root"]'].join(','),root).filter(e=>safe(e)&&all(id('TRACK_TITLE'),e).length===1&&all(id('PLAY_BUTTON_WITH_COVER'),e).length===1):[];
  const matched=rows.filter(e=>{const names=all('[class*="Meta_artistCaption"],[class*="Meta_artists"] a,a[href*="/artist/"],a[href*="/artists/"],[data-testid="ARTIST_NAME"]',e);return names.some(nameMatch)||(!names.length&&page&&heading&&e.closest('[class*="PopularTracks"],[data-testid="ARTIST_TRACKS"],[data-testid="ARTIST_POPULAR_TRACKS"]'));});
  const row=matched[0]||null;
  const title=row?txt(row.querySelector(id('TRACK_TITLE'))):'';
  const key=row?(row.querySelector(id('TRACK_TITLE')).getAttribute('href')||'')+'|'+title:'';
  const cover=row?unique(all(id('PLAY_BUTTON_WITH_COVER'),row)):null;
  const play=cover?unique(all(id('PLAY_BUTTON'),cover).filter(enabled)):null;
  const pause=cover?unique(all(id('PAUSE_BUTTON'),cover).filter(enabled)):null;
  const status={tab:!!tab,tab_selected:tabSelected,link:!!link,path:link?localArtist(link):'',page,rows:rows.length,matched:matched.length,title,key,play:!!play,confirmed:!!pause};
  if(op==='artist_status')return status;
  if(op==='artist_tab'){if(!search||!tab)return {error:'Artists tab unavailable'};if(!tabSelected)tab.click();return {ok:true};}
  if(op==='artist_open'){if(!link||localArtist(link)!==arg.path)return {error:'Exact artist link not confirmed'};link.click();return {ok:true};}
  if(op==='artist_play'){if(!page||!row||key!==arg.key||!title)return {error:'Artist track changed'};if(pause)return {ok:true,already:true};if(!play)return {error:'Artist track play unavailable'};play.click();return {ok:true};}
  return {error:'Unknown artist operation'};
})'''


# Local playlist vocabulary. Only titles and artist names are kept on disk.
# No account tokens, cookies, private API, or network interception are used.
PLAYLIST_ID = 'lk.0b7a619f-6959-4c27-9fa5-4fee409e5832'
INDEX_FILE = 'music_playlist_index.json'
INDEX_ROOT = Path(__file__).resolve().parent

INDEX_JS = r'''(function(op,arg){
  const desktop = v => {try {const u=new URL(v);return u.protocol==='music-application:'&&u.host==='desktop'&&!u.username&&!u.password;}catch{return false;}};
  if((location.protocol!=='music-application:'||location.host!=='desktop')&&!(desktop(location.href)&&desktop(document.URL)))return {error:'Desktop renderer unavailable. Relaunch Yandex Music with CDP.'};
  const all=(s,r=document)=>Array.from(r.querySelectorAll(s));
  const id=s=>`[data-testid="${s}"],[data-test-id="${s}"]`;
  const txt=e=>String(e?.textContent||'').trim().replace(/\s+/g,' ');
  const cls=e=>String(e?.getAttribute('class')||'');
  const rendered=e=>!!e&&e.getClientRects().length>0&&getComputedStyle(e).display!=='none'&&!e.closest('[hidden],[aria-hidden="true"]');
  const unique=a=>a.length===1?a[0]:null;
  const norm=s=>String(s||'').toLowerCase().replace(/ё/g,'е').trim();
  const route=location.pathname.replace(/\/$/,'');
  const wanted='/playlists/'+arg.playlist;
  const target=route===wanted;
  const root=unique(all(id('PLAYLIST_PAGE')).filter(rendered));
  const heading=root?unique(all('h1,[role="heading"][aria-level="1"]',root).filter(rendered)):null;
  const page=!!root&&!!heading&&/\/playlists?(?:\/|$)|\/collection\/(?:tracks|likes|liked)(?:\/|$)/i.test(route);
  // Explicit manual selection is authoritative; reject another identifiable shared playlist.
  const otherShared=/\/playlists\/lk\.[0-9a-f-]+$/i.test(route)&&!target;
  if(!page||otherShared||(!arg.manual&&!target))return {page:false,target,other_shared:otherShared};
  const rows=all(id('TRACK_PLAYLIST'),root).filter(rendered);
  const filter=all('button',root).filter(e=>rendered(e)&&/PlaylistFilter_root__/.test(cls(e)));
  const allFilter=unique(filter.filter(e=>['все','все треки','всё','all','all tracks'].includes(norm(e.getAttribute('aria-label')||txt(e)))));
  const selected=e=>!!e&&(e.getAttribute('aria-selected')==='true'||e.getAttribute('aria-pressed')==='true'||/PlaylistFilter_root_selected__/.test(cls(e)));
  const filterOK=filter.length===0||!!allFilter&&selected(allFilter);
  const fields=all(id('SEARCH_PLAYLIST_INPUT'),root).filter(rendered);
  const filled=fields.filter(e=>e.value.trim());
  const scrolls=[];
  const add=e=>{if(e&&e.clientHeight>20&&e.scrollHeight>e.clientHeight+3&&/auto|scroll|overlay/.test(getComputedStyle(e).overflowY)&&!scrolls.includes(e))scrolls.push(e);};
  if(rows.length)for(let e=rows[0].parentElement;e;e=e.parentElement)add(e);
  if(!scrolls.length)for(const e of all('[class*="VirtualList"],[class*="PlaylistPage_content"],[class*="Scroll"]',root))add(e);
  const scroll=scrolls[0]||null;
  const busy=!!root.querySelector('[class*="PlaylistTrackShimmer_root"],[class*="PlaylistPageItem_shimmerItem"],[aria-busy="true"],[role="progressbar"]');
  const items=[];
  for(const row of rows){
    const title=unique(all(id('TRACK_TITLE'),row));
    if(!title||!txt(title))continue;
    const aa=all('[class*="Meta_artistCaption"],a[href*="/artist/"],a[href*="/artists/"],'+id('ARTIST_NAME')+','+id('TRACK_ARTIST'),row);
    // Some playlist views use a different artist component than search cards.
    if(!aa.length)aa.push(...all('[class*="artist"] a,[class*="Artist"] a,[class*="artists"],[class*="Artists"],'+id('TRACK_ARTISTS'),row));
    const names=[...new Set(aa.map(txt).filter(Boolean))];
    const rowIndex=row.closest('[data-index],[aria-posinset]');
    const ix=rowIndex?.getAttribute('data-index')??rowIndex?.getAttribute('aria-posinset')??'';
    // The track link is used only for deduplicating overlapping scroll windows;
    // its value is never written into the local vocabulary file.
    const href=String(title.getAttribute('href')||'');
    const stableKey=ix!==''?'position:'+ix:'track:'+href+'|'+txt(title)+'|'+names.join('|');
    items.push({title:txt(title),artists:names.slice(0,12),key:stableKey,index:ix});
  }
  const header=root.querySelector('[class*="PageHeaderPlaylist_root"],[class*="PlaylistPageHeader"]')||heading.parentElement;
  const m=txt(header).match(/([\d\s\u00a0\u202f]+)\s*(?:трек(?:ов|а)?|tracks?)(?=\s|$|[.,])/i);
  const expected=m?Number(m[1].replace(/\D/g,'')):0;
  const s={page,target,route,heading:txt(heading),expected:Number.isFinite(expected)&&expected>0?expected:0,items,filter_ok:filterOK,filled:filled.length,scrollable:!!scroll,
    pos:scroll?scroll.scrollTop:0,view:scroll?scroll.clientHeight:0,height:scroll?scroll.scrollHeight:0,
    bottom:!scroll||scroll.scrollTop+scroll.clientHeight>=scroll.scrollHeight-3,busy};
  if(op==='index_status')return s;
  if(op==='index_reset'){
    if(filled.length>1)return {error:'Ambiguous playlist search field'};
    if(filled.length){const b=unique(all(id('SEARCH_PLAYLIST_INPUT_RESET_BUTTON'),root).filter(rendered));if(b){b.click();}else{const e=filled[0];Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(e,'');e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));}}
    if(!filterOK){if(!allFilter)return {error:'Cannot select all playlist tracks'};allFilter.click();}
    scrolls.forEach(e=>{e.scrollTop=0;});return {ok:true};
  }
  if(op==='index_scroll'){
    if(!filterOK||filled.length||!scroll)return {error:'Playlist scroll is not ready'};
    const p=Number(arg.position);if(!Number.isFinite(p)||p<0)return {error:'Invalid scroll position'};
    scroll.scrollTop=Math.min(p,scroll.scrollHeight-scroll.clientHeight);return {ok:true};
  }
  return {error:'Unknown playlist index operation'};
})'''


# Pronunciation matching supplements, but does not replace, the bilingual ASR.
# CMUdict is optional; a spelling-based fallback is available for unseen names.
from difflib import SequenceMatcher
from functools import lru_cache
import unicodedata

_ARPA = dict(zip('AA AE AH AO AW AY B CH D DH EH ER EY F G HH IH IY JH K L M N NG OW OY P R S SH T TH UH UW V W Y Z ZH'.split(),
                 'а э а о ау ай б ч д з э эр эй ф г х и и дж к л м н нг оу ой п р с ш т с у у в у й з ж'.split()))
_LATIN = {'sh':'ш','ch':'ч','zh':'ж','ph':'ф','th':'с','ck':'к','qu':'кв','ee':'и','oo':'у','ai':'эй','ay':'эй','ea':'и','ou':'ау','ow':'оу','tion':'шн','x':'кс','a':'а','b':'б','c':'к','d':'д','e':'е','f':'ф','g':'г','h':'х','i':'и','j':'дж','k':'к','l':'л','m':'м','n':'н','o':'о','p':'п','q':'к','r':'р','s':'с','t':'т','u':'у','v':'в','w':'в','y':'й','z':'з'}

@lru_cache(maxsize=1)
def _dictionary():
    try:
        import cmudict
        return cmudict.dict()
    except (ImportError,OSError):
        return {}

@lru_cache(maxsize=24000)
def _word_sound(word):
    if not re.fullmatch('[a-z]+',word):return word
    p=_dictionary().get(word)
    if p:
        return ''.join(_ARPA.get(re.sub(r'\d','',v),'') for v in p[0])
    return re.sub(r'tion|sh|ch|zh|ph|th|ck|qu|ee|oo|ai|ay|ea|ou|ow|[a-z]',lambda m:_LATIN[m.group()],word)

def number_words(word):
    if not word.isascii() or not word.isdigit() or len(word)>4 or (len(word)>1 and word.startswith('0')):return word
    n=int(word)
    if n==0:return 'ноль'
    ones='ноль один два три четыре пять шесть семь восемь девять десять одиннадцать двенадцать тринадцать четырнадцать пятнадцать шестнадцать семнадцать восемнадцать девятнадцать'.split()
    tens='ноль десять двадцать тридцать сорок пятьдесят шестьдесят семьдесят восемьдесят девяносто'.split()
    hundreds='ноль сто двести триста четыреста пятьсот шестьсот семьсот восемьсот девятьсот'.split()
    thousands=('','тысяча','две тысячи','три тысячи','четыре тысячи','пять тысяч','шесть тысяч','семь тысяч','восемь тысяч','девять тысяч')
    out=[]
    if n>=1000:out.append(thousands[n//1000]);n%=1000
    if n>=100:out.append(hundreds[n//100]);n%=100
    if n>=20:out.append(tens[n//10]);n%=10
    if n:out.append(ones[n])
    return ' '.join(out)


@lru_cache(maxsize=35000)
def phonetic(value):
    value=unicodedata.normalize('NFKC',value.casefold())
    value=' '.join(_word_sound(number_words(w)) for w in re.findall(r'[^\W_]+',value))
    value=value.translate(str.maketrans({'ё':'о','э':'е','ю':'у','я':'а','ы':'и','й':'','ь':'','ъ':'','щ':'ш','з':'с','д':'т','б':'п','г':'к','в':'ф'}))
    return re.sub(r'(.)\1+',r'\1',re.sub(r'[^\w]','',value))


def consonants(p):
    return re.sub(r'[аеёиоуыэюя]','',p)


def _exact_key(s):
    return re.sub(r'[^\w]','',unicodedata.normalize('NFKC',s).casefold().replace('ё','е')).replace('_','')


class PlaylistVocabulary:
    def __init__(self, tracks):
        self.exact={};self.sounds={};self.consonants={};self.forms=[]
        artists=set()
        for item in tracks:
            title=item['title']; names=tuple(item['artists'])
            record=('track',title,names)
            forms=[title]
            for a in names:
                forms.extend((title+' '+a,a+' '+title));artists.add(a)
            for f in set(forms):self.add(f,record)
        for a in sorted(artists):self.add(a,('artist',a,()))

    def add(self,text,record):
        k=_exact_key(text);p=phonetic(text)
        if k:self.exact.setdefault(k,set()).add(record)
        if p:self.sounds.setdefault(p,set()).add(record)
        c=consonants(p)
        if len(c)>=5:self.consonants.setdefault(c,[]).append((p,record))
        self.forms.append((k,p,record))

    @staticmethod
    def choose(values):
        if not values:return None
        tracks={v for v in values if v[0]=='track'}
        if tracks:values=tracks
        # Different versions by the same performer are equivalent only if
        # title and all known artist names agree. Ambiguous names fail closed.
        return next(iter(values)) if len(values)==1 else False

    def lookup(self,text,fuzzy=True):
        k=_exact_key(text);p=phonetic(text)
        if not k:return None
        exact=self.choose(self.exact.get(k,set()))
        if exact is not None:return exact
        if len(p)>=5:
            exact=self.choose(self.sounds.get(p,set()))
            if exact is not None:return exact
        if not fuzzy or len(p)<7:return None
        # Vowel shifts in borrowed names are common (Lovers Rock / ловерс рок).
        # A consonant-only match is permitted only for a unique candidate with
        # a substantial shared skeleton and a close total pronunciation length.
        skeleton=consonants(p)
        if len(skeleton)>=5:
            matching={r for v,r in self.consonants.get(skeleton,[]) if min(len(p),len(v))/max(len(p),len(v))>=.82 and SequenceMatcher(None,p,v,autojunk=False).ratio()>=.74}
            exact=self.choose(matching)
            if exact is not None:return exact
        scores={}
        for a,b,r in self.forms:
            best=0.
            for q,v in ((k,a),(p,b)):
                if not v or min(len(q),len(v))/max(len(q),len(v))<.78:continue
                sm=SequenceMatcher(None,q,v,autojunk=False)
                if sm.quick_ratio()<.84:continue
                best=max(best,sm.ratio())
            if best>=.86:scores[r]=max(scores.get(r,0),best)
        ranked=sorted(scores.items(),key=lambda x:x[1],reverse=True)
        if not ranked:return None
        if ranked[0][1]<(.92 if len(p)<10 else .87):return None
        if len(ranked)>1 and ranked[0][1]-ranked[1][1]<.075:return False
        return ranked[0][0]


@lru_cache(maxsize=2)
def _load_vocabulary(path,stamp):
    try:
        obj=json.loads(Path(path).read_text(encoding='utf-8'))
        if obj.get('playlist')!=PLAYLIST_ID or not isinstance(obj.get('tracks'),list) or len(obj['tracks'])>50000:return None
        tracks=[]
        for t in obj['tracks']:
            if not isinstance(t,dict) or not isinstance(t.get('title'),str) or not isinstance(t.get('artists'),list):continue
            if not 0<len(t['title'])<=500:continue
            tracks.append({'title':t['title'],'artists':[a for a in t['artists'] if isinstance(a,str) and 0<len(a)<=200][:12]})
        return PlaylistVocabulary(tracks) if tracks else None
    except (OSError,ValueError,TypeError):return None


def playlist_lookup(text,fuzzy=True):
    path=INDEX_ROOT/INDEX_FILE
    try:v=_load_vocabulary(str(path),path.stat().st_mtime_ns)
    except OSError:return None
    return v.lookup(text,fuzzy) if v else None


def sync_playlist(client,root,manual=False,expected_count=0):
    # The user explicitly runs this once, not in response to an ordinary play command.
    manual=True  # user opens the intended playlist in the desktop app
    arg={'playlist':PLAYLIST_ID,'manual':manual}
    client.deadline=time.monotonic()+900
    def status():return client.call('index_status',**arg)
    def wait_ready(timeout=10):
        end=time.monotonic()+limit(client,timeout)
        while time.monotonic()<end:
            try:s=status()
            except MusicError as e:
                if str(e) not in ('CDP evaluation failed','Unexpected response from music interface'):raise
                time.sleep(.2);continue
            if s.get('other_shared'):raise MusicError('Open the requested playlist, not another shared playlist')
            if s.get('page') and s.get('items'):return s
            time.sleep(.2)
        raise MusicError('Open the specified full playlist in desktop Yandex Music, then use --sync-current-playlist')
    records={};complete=False;reason='';heading='';expected=expected_count
    try:
        s=status()
        if s.get('other_shared'):raise MusicError('Open the requested playlist, not another shared playlist')
        s=wait_ready(12);heading=s['heading'];initial_route=s.get('route')
        displayed=s.get('expected',0)
        if expected and displayed and expected!=displayed:raise MusicError('Entered count differs from playlist header')
        if not expected:expected=displayed
        print('Playlist:',heading,'; expected tracks:',expected or 'unknown',flush=True)
        client.call('index_reset',**arg)
        end=time.monotonic()+limit(client,10)
        while time.monotonic()<end:
            s=status()
            if s.get('page') and s.get('items') and s.get('filter_ok') and not s.get('filled') and s.get('pos',0)<3:break
            time.sleep(.2)
        else:raise MusicError('Playlist filters or first rows not ready')
        last_count=0;last_keys=set();unchanged=0;bottom_stable=0;last_print=0;last_pos=0;step_size=0
        for step in range(10000):
            if limit(client,1)<=0:raise MusicError('Playlist scan time limit reached')
            if not s.get('page') or not s.get('filter_ok') or s.get('filled'):raise MusicError('Playlist changed during scan')
            if s.get('heading')!=heading or s.get('route')!=initial_route:raise MusicError('Playlist changed during scan')
            items=s.get('items',[])
            if not items:
                time.sleep(.18);s=status();continue
            keys={x['key'] for x in items}
            if last_keys and keys and not keys.intersection(last_keys):
                # Retry a smaller step from the previous confirmed viewport.
                if step_size<=12:raise MusicError('Playlist scan lost overlap between batches')
                step_size=max(12,step_size/2)
                client.call('index_scroll',position=last_pos+step_size,**arg)
                time.sleep(.3);s=status();continue
            for item in items:
                title=item.get('title','');artists=item.get('artists',[])
                if title and len(title)<=500:
                    k=item['key']
                    records[k]={'title':title,'artists':[a for a in artists if isinstance(a,str) and a and len(a)<=200][:12]}
            if len(records)-last_print>=100:
                print('Indexed:',len(records),'/',expected or '?',flush=True);last_print=len(records)
            if expected and len(records)==expected:
                complete=True;break
            if expected and len(records)>expected:raise MusicError('Track count inconsistent with playlist total')
            if s.get('bottom'):
                if len(records)==last_count and not s.get('busy'):bottom_stable+=1
                else:bottom_stable=0
                if bottom_stable>=8:
                    if expected and len(records)!=expected:raise MusicError('Reached playlist end, but track count is incomplete')
                    # Without an authoritative count, reaching the end is evidence,
                    # but we intentionally do not mark the vocabulary verified complete.
                    reason='Reached the end; total count could not be verified';break
                time.sleep(.25)
            else:
                bottom_stable=0
                last_pos=float(s['pos']);delta=max(12,float(s.get('view',0))*.55)
                step_size=delta if not step_size else min(delta,step_size*1.2)
                client.call('index_scroll',position=last_pos+step_size,**arg)
                time.sleep(.17)
            unchanged=unchanged+1 if len(records)==last_count else 0
            if unchanged>65:raise MusicError('Playlist stopped loading new tracks')
            last_count=len(records)
            if keys:last_keys=keys
            s=status()
        else:raise MusicError('Playlist scan iteration limit reached')
    except (MusicError,OSError) as exc:
        reason=str(exc) if isinstance(exc,MusicError) else type(exc).__name__
    finally:client.deadline=None
    if not records:raise MusicError(reason or 'No playlist tracks indexed')
    # Collapse duplicates for the recognition vocabulary, not for the count check.
    tracks=list({(x['title'],tuple(x['artists'])):x for x in records.values()}.values())
    data={'playlist':PLAYLIST_ID,'source':'manually opened playlist' if manual else 'exact shared playlist route','heading':heading,'expected':expected or None,'scanned':len(records),'complete':complete,'tracks':tracks}
    dest=root/INDEX_FILE
    if not complete:
        # Keep a previous complete vocabulary; otherwise use the partial one.
        try:old_complete=json.loads(dest.read_text(encoding='utf-8')).get('complete',False)
        except (OSError,ValueError):old_complete=False
        if old_complete:dest=root/'music_playlist_index_partial.json'
    tmp=dest.with_suffix('.tmp');tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(tmp,dest)
    print('Indexed:',len(records),'unique vocabulary entries:',len(tracks),'expected:',expected or '?',flush=True)
    print('PLAYLIST INDEX OK' if complete else 'PLAYLIST INDEX PARTIAL:',dest.name,flush=True)
    if reason:print(reason,flush=True)
    return data



PROBE_JS = r'''(function(op,arg){
 const parse=v=>{try{return new URL(v);}catch{return null;}};
 const kind=u=>!u?'unknown':u.protocol==='music-application:'&&u.host==='desktop'?'desktop':u.protocol==='chrome-error:'?'chrome-error':u.protocol==='about:'?'about':u.protocol==='https:'?'https':u.protocol==='http:'?'http':'other';
 const loc=kind(parse(location.href)),doc=kind(parse(document.URL));
 const root=loc==='desktop'&&doc==='desktop'?document.querySelector('[data-testid="PLAYLIST_PAGE"],[data-test-id="PLAYLIST_PAGE"]'):null;
 return {desktop_page:loc==='desktop'&&doc==='desktop',location_kind:loc,document_kind:doc,ready_state:document.readyState,playlist_open:!!root,visible_rows:root?root.querySelectorAll('[data-testid="TRACK_PLAYLIST"],[data-test-id="TRACK_PLAYLIST"]').length:0};
})'''

class CDP:
    expected_title = ''
    expected_artist = ''
    deadline = None

    def __enter__(self):
        import websocket
        url = select_target(local_json('/json/version'), local_json('/json/list'))
        self.ws = websocket.create_connection(url, timeout=3, suppress_origin=True, http_no_proxy=['127.0.0.1'])
        self.seq = 0
        return self

    def __exit__(self, *args):
        self.ws.close()

    def call(self, op, **arg):
        # op is a fixed internal operation; the song name is encoded as data.
        self.seq += 1
        i = self.seq
        if self.expected_artist and not op.startswith(('likes_','transport_','index_')):
            arg['artist'] = self.expected_artist
        if self.expected_title and not op.startswith(('likes_','transport_','index_','artist_')):
            arg['title'] = self.expected_title
        js = PROBE_JS if op=='probe' else INDEX_JS if op.startswith('index_') else TRANSPORT_JS if op.startswith('transport_') else LIKES_JS if op.startswith('likes_') else ARTIST_JS if op.startswith('artist_') else JS
        expr = js + '(' + json.dumps(op) + ',' + json.dumps(arg, ensure_ascii=True) + ')'
        remaining = min(3., self.deadline-time.monotonic()) if self.deadline is not None else 3.
        if remaining <= 0:raise MusicError('Music command deadline reached')
        self.ws.settimeout(max(.01,remaining))
        self.ws.send(json.dumps({'id':i, 'method':'Runtime.evaluate', 'params':{
            'expression':expr,'returnByValue':True,'awaitPromise':False}}))
        end = time.monotonic() + remaining
        while time.monotonic() < end:
            self.ws.settimeout(max(.01,end-time.monotonic()))
            response = json.loads(self.ws.recv())
            if response.get('id') != i:
                continue
            r = response.get('result',{})
            if 'error' in response or 'exceptionDetails' in r:
                raise MusicError('CDP evaluation failed')
            result = r.get('result',{}).get('value')
            if not isinstance(result,dict):
                raise MusicError('Unexpected response from music interface')
            if result.get('error'):
                raise MusicError(result['error'])
            return result
        raise MusicError('CDP timeout')


def wait_status(client, query, condition, timeout, reason):
    end = time.monotonic() + limit(client,timeout)
    while time.monotonic() < end:
        try:
            s = client.call('status',query=query)
        except MusicError as exc:
            if str(exc) not in ('CDP evaluation failed','Unexpected response from music interface'):raise
            time.sleep(.15);continue
        if condition(s):
            return s
        time.sleep(.15)
    raise MusicError(reason)


def stable_result(client,query,condition,timeout=10):
    end=time.monotonic()+timeout
    key=None; since=0.0
    while time.monotonic()<end:
        state=client.call('status',query=query)
        now=time.monotonic()
        if condition(state):
            k=state['first_key']
            if k!=key:key=k;since=now
            elif now-since>=.35:return state
        else:key=None
        time.sleep(.12)
    raise MusicError('Fresh first track / artist or play button not confirmed')


def limit(client,seconds):
    deadline=getattr(client,'deadline',None)
    return max(0.,min(seconds,deadline-time.monotonic())) if deadline is not None else seconds


def wait_artist(client,condition,timeout,reason,**kwargs):
    end=time.monotonic()+limit(client,timeout)
    while time.monotonic()<end:
        try:s=client.call('artist_status',**kwargs)
        except MusicError as exc:
            if str(exc) not in ('CDP evaluation failed','Unexpected response from music interface'):raise
            time.sleep(.1);continue
        if condition(s):return s
        time.sleep(.1)
    raise MusicError(reason)


def artist_fallback(client,play):
    s=client.call('artist_status')
    if not s.get('tab'):raise MusicError('No matching artist in tracks and artists tab unavailable')
    client.call('artist_tab')
    s=wait_artist(client,lambda z:z.get('tab_selected') and z.get('link'),3.5,'Exact artist not found in artist results')
    path=s['path'];client.call('artist_open',path=path)
    first=wait_artist(client,lambda z:z.get('page') and z.get('key') and (z.get('play') or z.get('confirmed')),4,'Artist page tracks not available',path=path)
    if not play:return first['title']
    client.call('artist_play',path=path,key=first['key'])
    wait_artist(client,lambda z:z.get('page') and z.get('key')==first['key'] and z.get('confirmed'),3,'Artist track playback not confirmed',path=path)
    return first['title']


def search_and_play(client, query, play=True, artist=''):
    query=canonical_title(query) if isinstance(query,str) else query
    indexed=None
    client.expected_title=''
    if isinstance(query,str) and not artist and query not in ARTIST_ALIASES:
        indexed=playlist_lookup(query)
        if indexed is False:raise MusicError('Ambiguous playlist name; include the artist')
        if indexed:
            kind,title,names=indexed
            if kind=='artist':query=title;artist=title
            else:
                client.expected_title=title
                if names:artist=names[0]
                query=title+' '+artist if artist else title
                if len(query)>160:query=title
    if not isinstance(query,str) or not query.strip() or len(query)>160 or any(ord(c)<32 for c in query):
        raise MusicError('Invalid search query')
    query=query.strip()
    client.expected_artist=canonical_title(artist) if artist else (query if query in ARTIST_ALIASES else '')
    client.deadline=time.monotonic()+11
    try:
        old=client.call('status',query=query)
        same=bool(old.get('query_matches')) and old.get('search_route',True)
        old_list=old.get('list_key','')
        if not old.get('search_route') or not old.get('search_field'):
            client.call('navigate')
            wait_status(client,query,lambda z:z.get('search_route') and z.get('search_field'),3,'Search page not opened')
        if not same:
            client.call('query',query=query)
            # Some renderer versions update the query on an input debounce.
            # No duplicate Enter, reload, global keyboard or focus stealing.
        wait_status(client,query,lambda z:z.get('query_matches') and z.get('tracks_tab'),4,'Search query not confirmed')
        client.call('tracks',query=query)
        wait_status(client,query,lambda z:z.get('query_matches') and z.get('tracks_selected'),2.5,'Tracks tab not selected')
        client.call('scroll_results',query=query)
        end=time.monotonic()+limit(client,3.5)
        stable_key=None;stable_at=0.;first=None
        while time.monotonic()<end:
            z=client.call('status',query=query);now=time.monotonic()
            fresh=(z.get('query_matches') and z.get('tracks_selected') and z.get('results_region') and not z.get('busy') and z.get('at_top') and z.get('rows') and z.get('list_key') and (same or not old_list or z['list_key']!=old_list))
            if fresh:
                k=z['list_key']+'|'+z.get('first_key','')
                if k!=stable_key:stable_key=k;stable_at=now
                elif now-stable_at>=.2:
                    if z.get('first_title') and z.get('first_key') and (not play or z.get('first_play') or z.get('confirmed')):
                        first=z;break
                    if client.expected_artist and not client.expected_title and not z.get('artist_match') and now-stable_at>=.45:
                        return artist_fallback(client,play)
            else:stable_key=None
            time.sleep(.1)
        if first is None:
            # If results never stabilize, do not use a stale card or unrelated player.
            raise MusicError('Fresh matching track or play button not confirmed')
        if not play:return first['first_title']
        key=first['first_key']
        client.call('play_first',query=query,key=key)
        wait_status(client,query,lambda z:z.get('query_matches') and z.get('first_key')==key and z.get('confirmed'),3,'First track playback not confirmed')
        return first['first_title']
    finally:client.deadline=None;client.expected_title=''


# Exact aliases only. Never translate arbitrary Russian titles into invented
# English ones. Existing English second-pass recognition remains intact.
ARTIST_ALIASES = {
    'TV Girl': ('тиви герл','ти ви герл','ти ви гёрл','тиви гёрл','тиви гел','ти ви гел','тви герл','тв герл','тв гёрл','ти ви girl','tv герл','tv гёрл','tv girl','t v girl','tee vee girl'),
    '50 Cent': ('фифти сент','фифти цент','фифти сэнт','пятьдесят сент','50 cent','fifty cent'),
    'Radiohead': ('радиохед','радиохэд','рейдиохед','radiohead'),
    'Linkin Park': ('линкин парк','линкин парка','linkin park'),
    'Rammstein': ('рамштайн','раммштайн','рамштеин','rammstein'),
    'The Weeknd': ('зе викенд','зэ викенд','викенд','the weeknd'),
    'Nirvana': ('нирвана','nirvana'),
    'Eminem': ('эминем','еминем','eminem'),
    'Arctic Monkeys': ('арктик манкис','арктик манкиз','arctic monkeys'),
    'Deftones': ('дефтонс','дефтоунс','дефтонз','deftones'),
    'Lana Del Rey': ('лана дель рей','лана дел рей','lana del rey'),
    'Kanye West': ('канье вест','канье уэст','kanye west'),
    'Tyler, The Creator': ('тайлер зе креатор','тайлер зе криейтор','tyler the creator'),
    'The Neighbourhood': ('зе нейборхуд','зе нейбэрхуд','the neighbourhood'),
    'Cigarettes After Sex': ('сигаретс афтер секс','сигаретс афтер сэкс','сигаретс афтер секc','сигаретс афтер сех','cigarettes after sex','сигарет афтер секс','сигаретс афтер секс','сигаретс афтер сэкс','сикретс афтер секс','секретс афтер секс','secrets after sex'),
    'AC/DC': ('ac dc','acdc','эй си ди си','эй си диси','эйси диси','эйсидиси','эси диси','эси ди си','э сиди си','аси диси','а си ди си','асидиси','эсидиси','эй сиди си','эй сиди си'),
}


def alias_key(value):
    return ' '.join(re.findall(r'[^\W_]+', value.casefold().replace('ё','е')))


ARTIST_LOOKUP = {alias_key(v): name for name, variants in ARTIST_ALIASES.items() for v in (name,*variants)}


def canonical_title(value):
    fixed=ARTIST_LOOKUP.get(alias_key(value))
    if fixed:return fixed
    try:
        from jarvis_track_language import canonical_title as old
        return old(value)
    except ImportError:
        return value


def music_route(raw, old, action):
    if not isinstance(raw,str):return old(raw)
    text=re.sub(r'^(?:эй[ ,]+)?(?:дж[ае]р\s*в[ие][сз]|jarvis)[\s,.!?:;–—-]*','',raw.strip(),flags=re.I)
    text=re.sub(r'^(?:пожалуйста|будь добр)[\s,]+','',text,flags=re.I)
    text=re.sub(r'[\s,]+пожалуйста[.!?]*$','',text,flags=re.I)
    text=' '.join(text.rstrip(' !?.,').split())
    low=alias_key(text)
    low=re.sub(r'\s+(?:в|из|на)\s+яндекс\s+музык(?:е|и|у|а)$','',low)
    if re.fullmatch(r'(?:выключи|выруби|останови|приостанови|отключи|прекрати|остановить|выключить|пауза)\s+(?:мне\s+)?(?:текущую\s+|текущий\s+)?(?:музыку|музыка|трек|песню|воспроизведение)|(?:поставь|сделай)\s+(?:музыку\s+)?(?:на\s+)?паузу|пауза',low):
        return '',(action,('pause',''))
    verb=r'(?:включи|запусти|поставь|сыграй|играй|воспроизведи)'
    # Match exact liked-playlist commands, never unrelated playlist names.
    m=re.fullmatch(verb+r'\s+(?:мне\s+)?(?:плейлист\s+)?(?:мне нравится|любимые треки|понравившиеся треки|избранные треки)(?:\s+(.*))?',low)
    if m:
        suffix=m.group(1) or ''
        ordered={'','с начала','с самого начала','по порядку','без перемешивания','без перемешки','с первого трека'}
        shuffled={'вперемешку','в перемешку','в перемешке','вперемешке','в случайном порядке','случайно','с перемешиванием','перемешай','вразнобой','в разнобой'}
        if suffix in ordered:return '',(action,('likes','ordered'))
        if suffix in shuffled:return '',(action,('likes','shuffle'))
    m=re.fullmatch(verb+r'\s+(?:мне\s+)?(?:вперемешку|в перемешку|в перемешке|в случайном порядке)\s+(?:плейлист\s+)?(?:мне нравится|любимые треки|понравившиеся треки)',low)
    if m:return '',(action,('likes','shuffle'))
    if re.fullmatch(r'перемешай\s+(?:плейлист\s+)?(?:мне нравится|любимые треки|понравившиеся треки)',low):
        return '',(action,('likes','shuffle'))
    # Explicit performer mode also works for names outside the curated dictionary.
    m=re.fullmatch(verb+r'\s+(?:мне\s+)?(?:исполнителя|группу|артиста)\s+(.+)',text,re.I)
    if m:
        q=m.group(1).strip(' «»"')
        if q and len(q)<=160:
            q=canonical_title(q)
            found=playlist_lookup(q)
            if found and found[0]=='artist':q=found[1]
            return '',(action,('artist',q))
    # Bare play commands are routed only for a known artist, to avoid stealing
    # commands like "open Discord" or "turn on the microphone".
    m=re.fullmatch(verb+r'\s+(?:мне\s+)?(.+)',text,re.I)
    if m and alias_key(m.group(1)) in ARTIST_LOOKUP:
        return '',(action,('artist',ARTIST_LOOKUP[alias_key(m.group(1))]))
    # Accept an explicit English track command even when it is typed rather
    # than processed by the bilingual speech-recognition path.
    text=re.sub(r'^(включи|поставь|сыграй|найди|запусти)\s+(мне\s+)?английск(?:ий|ую)\s+(трек|песню|композицию)\s+',r'\1 \2\3 ',text,flags=re.I)
    r=old(text)
    if r and r[1] and r[1][0]==action:
        op,q=r[1][1]
        if op in ('track','search'):
            return r[0],(action,(op,canonical_title(q)))
    if r is None and m:
        candidate=m.group(1)
        blocked={'микрофон','камеру','звук','компьютер','экран','свет','блютуз','bluetooth','wifi','wi fi','дискорд','discord','браузер','опера','opera','стим','steam','телеграм','telegram','доту','dota','калькулятор','вентилятор'}
        if alias_key(candidate) not in blocked:
            found=playlist_lookup(candidate,fuzzy=False)
            if found is not None:return '',(action,('track',candidate))
    return r


def wait_likes(client,condition,timeout,reason):
    end=time.monotonic()+limit(client,timeout)
    while time.monotonic()<end:
        s=client.call('likes_status')
        if condition(s):return s
        time.sleep(.15)
    raise MusicError(reason)


def play_likes(client,mode):
    client.deadline=time.monotonic()+10
    try:return _play_likes(client,mode)
    finally:client.deadline=None


def _play_likes(client, mode):
    if mode not in ('ordered','shuffle'):raise MusicError('Unknown playlist mode')
    state=client.call('likes_status')
    if not state.get('full_playlist'):
        client.call('likes_collection')
        wait_likes(client,lambda s:s.get('full_playlist') or s.get('likes_link'),3,'Liked playlist link not identified')
        client.call('likes_open')
        wait_likes(client,lambda s:s.get('full_playlist'),4,'Full liked playlist not opened')
    client.call('likes_reset')
    end=time.monotonic()+limit(client,4)
    first=None;reset_at=0.0;stable_key=None;stable_at=0.0
    while time.monotonic()<end:
        state=client.call('likes_status');now=time.monotonic()
        if state.get('ready') and (state.get('first_play') or state.get('first_playing')):
            if state.get('first_key')!=stable_key:stable_key=state.get('first_key');stable_at=now
            elif now-stable_at>=.25:first=state;break
        else:
            stable_key=None
            if state.get('full_playlist') and (not state.get('at_top') or not state.get('filters_ok') or state.get('filled_searches')) and now-reset_at>=.8:
                client.call('likes_reset');reset_at=now
        time.sleep(.15)
    if first is None:raise MusicError('First liked track not ready (see playlist diagnostic)')
    key=first['first_key']
    # Do not select a single random row out of a virtualized list. Start the
    # actual full playlist, then let the native player shuffle its queue.
    client.call('likes_play_first',key=key)
    playing=wait_likes(client,lambda s:s.get('ready') and s.get('first_key')==key and s.get('first_playing'),3,'First liked track playback not confirmed')
    wait_likes(client,lambda s:s.get('first_playing') and s.get('shuffle_enabled') and isinstance(s.get('shuffle_on'),bool),2,'Native shuffle state not available')
    shuffled=mode=='shuffle'
    client.call('likes_shuffle',key=key,enabled=shuffled)
    state=wait_likes(client,lambda s:s.get('first_playing') and s.get('first_key')==key and s.get('shuffle_on') is shuffled,2,'Native shuffle mode not confirmed')
    if shuffled and state.get('next_control'):
        # If the native control was enabled after the first track started,
        # advance once via the player's shuffled queue, not a sampled DOM row.
        before=(state.get('media_title'),state.get('media_artist'))
        client.call('likes_next',key=key)
        def advanced(s):
            after=(s.get('media_title'),s.get('media_artist'))
            return s.get('full_playlist') and s.get('shuffle_on') is True and not s.get('first_playing') and (
                bool(s.get('active_key') and s['active_key']!=key) or (s.get('media_state')=='playing' and bool(after[0]) and after!=before))
        wait_likes(client,advanced,2.5,'Shuffled next track not confirmed')
    return first.get('first_title','') if not shuffled else 'Native playlist shuffle enabled'


def pause_music(client):
    before=client.call('transport_status')
    if before.get('state')=='paused':return
    client.call('transport_pause')
    end=time.monotonic()+4
    while time.monotonic()<end:
        if client.call('transport_status').get('state')=='paused':return
        time.sleep(.15)
    raise MusicError('Pause not confirmed')


def transport_music(client,op):
    client.deadline=time.monotonic()+4
    try:
        before=client.call('transport_identity')
        if op=='play' and before.get('state')=='playing':return
        client.call('transport_'+op)
        end=time.monotonic()+limit(client,3)
        while time.monotonic()<end:
            after=client.call('transport_identity')
            if op=='play' and after.get('state')=='playing':return
            if op in ('next','previous') and after.get('title') and before.get('title') and (after.get('title'),after.get('artist'))!=(before.get('title'),before.get('artist')):return
            time.sleep(.12)
        raise MusicError('Music transport action not confirmed')
    finally:client.deadline=None


def failure_report(op,query,root=None):
    root=Path(root) if root is not None else Path(__file__).resolve().parent
    try:
        with CDP() as c:
            if op=='likes':info=c.call('likes_diagnose');name='likes'
            elif op=='volume':info=c.call('transport_volume_status');name=op
            elif op in ('pause','play','next','previous'):info=c.call('transport_status');name=op
            else:
                q=canonical_title(query)
                c.expected_artist=q if op=='artist' or q in ARTIST_ALIASES else ''
                info=c.call('diagnose',query=q);name='search'
                if c.expected_artist:
                    try:
                        a=c.call('artist_status');info['artist_fallback']={k:v for k,v in a.items() if k not in ('path','key','title')}
                    except Exception:pass
        report=root/('music_cdp_v96_'+name+'_diagnostic.json')
        report.write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf-8')
        logging.info('Music V9.6 diagnostic: %s',report.name)
    except Exception as exc:logging.warning('Music V9.6 diagnostic unavailable: %s',type(exc).__name__)


def volume_music(client,percent):
    if type(percent) is not int or not 0<=percent<=100:raise MusicError('Volume outside 0..100')
    client.deadline=time.monotonic()+3.5
    client.volume_set_attempted=False
    try:
        state=client.call('transport_volume_status')
        if not state.get('slider'):
            client.call('transport_volume_reveal')
            end=time.monotonic()+limit(client,1.2)
            while time.monotonic()<end:
                state=client.call('transport_volume_status')
                if state.get('slider'):break
                time.sleep(.12)
        if not state.get('input'):raise MusicError('Native volume input unavailable')
        if state.get('percent')==percent:return
        client.volume_set_attempted=True
        client.call('transport_volume_set',percent=percent)
        end=time.monotonic()+limit(client,1.6);stable=0
        while time.monotonic()<end:
            z=client.call('transport_volume_status')
            stable=stable+1 if z.get('percent')==percent else 0
            if stable>=3:return
            time.sleep(.15)
        raise MusicError('Native volume not confirmed')
    finally:client.deadline=None


def windows_volume(percent):
    # Restrict fallback to a unique running Yandex Music executable path.
    # No master volume, media keys, foreground window or unrelated session.
    from jarvis_yandex_music import _com_scope, matching_audio_sessions, apply_volume
    from pycaw.pycaw import AudioUtilities
    with _com_scope():
        sessions=matching_audio_sessions(AudioUtilities.GetAllSessions(),'')
        if not sessions:raise MusicError('No unique Yandex Music Windows audio session; start playback first')
        if apply_volume(sessions,percent)!=len(sessions):raise MusicError('Yandex Music Windows volume not confirmed')


def write_last_result(op,ok,reason='',connected=False,root=None):
    try:
        root=Path(root) if root else Path(__file__).resolve().parent
        path=root/'music_v96_last_result.json'
        data={'version':VERSION,'operation':op,'success':bool(ok),'connected':bool(connected),'reason':str(reason)[:500],'time':datetime.now().isoformat(timespec='seconds')}
        tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(tmp,path)
    except OSError:pass


def run_music(op,query):
    connected=False;c=None
    if op=='volume' and (type(query) is not int or not 0<=query<=100):return 'BG: invalid music volume'
    try:
        if op not in ('track','search','artist','likes','pause','play','next','previous','volume'):
            return 'BG: unsupported CDP command'
        with CDP() as c:
            connected=True
            if op=='volume':volume_music(c,query)
            elif op=='likes':play_likes(c,query)
            elif op=='pause':pause_music(c)
            elif op in ('play','next','previous'):transport_music(c,op)
            else:search_and_play(c,query,play=op!='search',artist=canonical_title(query) if op=='artist' else '')
        write_last_result(op,True,connected=connected)
        return f'Громкость Яндекс Музыки: {query} процентов.' if op=='volume' else 'Готово.'
    except Exception as exc:
        reason=str(exc) if isinstance(exc,MusicError) else type(exc).__name__
        if op=='volume' and not getattr(c,'volume_set_attempted',False):
            try:
                windows_volume(query);write_last_result(op,True,'Windows app audio session',connected);return f'Громкость Яндекс Музыки: {query} процентов.'
            except Exception as fallback:
                reason+='; Windows volume: '+(str(fallback) if isinstance(fallback,MusicError) else type(fallback).__name__)
        logging.warning('Yandex Music V9.6 %s: %s',op,reason)
        write_last_result(op,False,reason,connected)
        if connected:failure_report(op,query)
        return 'BG: CDP playback failed'


def check_module(root):
    router=root/'jarvis_yandex_music.py';helper=root/'jarvis_music_v9.py'
    if not router.is_file() or not helper.is_file() or not (root/'Start_AI_Local.bat').is_file():
        raise MusicError('Existing V9 installation required')
    if MARKER.encode() not in router.read_bytes():raise MusicError('V9 not installed; no files changed')
    return helper


def script_hash():return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def save_proof(root,test):
    # Local test status, not used to claim that other commands were tested.
    path=root/'music_cdp_v96_verified.json'
    try:p=json.loads(path.read_text(encoding='utf-8'))
    except (OSError,ValueError):p={}
    if p.get('script')!=script_hash():p={'script':script_hash(),'tests':{}}
    p['tests'][test]=time.time();path.write_text(json.dumps(p),encoding='utf-8')


def patch_music_router(source):
    # Only change the final V9 dispatch wrapper, preserving the older catalog,
    # volume, speech, and explicit app-open/close behavior.
    old="""def _bg_execute_detail(command,catalog):
    if command[0]=='pause':
        from jarvis_music_v9 import run_music
        return run_music('pause','')
    return _v82_execute_detail(command,catalog)
"""
    previous="""def _bg_execute_detail(command,catalog):
    if command[0] in ('pause','play','next','previous'):
        from jarvis_music_v9 import run_music
        return run_music(command[0],'')
    return _v82_execute_detail(command,catalog)
"""
    new="""def _bg_execute_detail(command,catalog):
    if command[0] in ('pause','play','next','previous','volume'):
        from jarvis_music_v9 import run_music
        return run_music(command[0],command[1])
    return _v82_execute_detail(command,catalog)
"""
    tree=ast.parse(source)
    candidates=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='_bg_execute_detail']
    if not candidates:raise MusicError('Music command router not recognized; no files changed')
    n=candidates[-1]
    dump=lambda v:ast.dump(v,include_attributes=False)
    if dump(n)==dump(ast.parse(new).body[0]):return source
    if dump(n) not in (dump(ast.parse(old).body[0]),dump(ast.parse(previous).body[0])):raise MusicError('Music command router was customized; no files changed')
    lines=source.splitlines(keepends=True)
    lines[n.lineno-1:n.end_lineno]=[new]
    result=''.join(lines)
    compile(result,'jarvis_yandex_music.py','exec')
    return result


LANGUAGE_ADDON = r"""

# JARVIS_MUSIC_V96_PLAYLIST_SPEECH
_v96_previous_correction = correction
def correction(command,raw,details,tail):
    match=PATTERN.fullmatch(command)
    if match:
        from jarvis_music_v9 import playlist_lookup, ARTIST_LOOKUP, alias_key
        title=match.group('title')
        try:
            fixed=ARTIST_LOOKUP.get(alias_key(title))
            if fixed:return match.group('verb')+match.group('kind')+' '+fixed
            found=playlist_lookup(title)
            if found and found[0]=='track':
                return match.group('verb')+match.group('kind')+' '+found[1]+(' '+found[2][0] if found[2] else '')
            if found and found[0]=='artist':return match.group('verb')+match.group('kind')+' '+found[1]
        except Exception:
            LOG.debug('Playlist pronunciation matching failed',exc_info=True)
    return _v96_previous_correction(command,raw,details,tail)
"""


def patch_language(source):
    if '# JARVIS_MUSIC_V96_PLAYLIST_SPEECH' in source:
        if source.endswith(LANGUAGE_ADDON):return source
        raise MusicError('Customized playlist speech wrapper; no files changed')
    tree=ast.parse(source)
    if not any(isinstance(n,ast.FunctionDef) and n.name=='correction' for n in tree.body) or '# JARVIS_MUSIC_CDP_V9' not in source:
        raise MusicError('Unknown track speech module; no files changed')
    result=source+LANGUAGE_ADDON
    compile(result,'jarvis_track_language.py','exec');return result


def install(root):
    helper=check_module(root);original=helper.read_bytes();data=Path(__file__).read_bytes()
    router=root/'jarvis_yandex_music.py';router_before=router.read_bytes()
    if original.replace(b'\r\n',b'\n')!=data.replace(b'\r\n',b'\n') and hashlib.sha256(original.replace(b'\r\n',b'\n')).hexdigest() not in (BASELINE_HASH,V91_HASH,V92_HASH,V93_HASH,V94_HASH,V95_HASH):
        raise MusicError('Unexpected helper version; no files changed')
    router_text=router_before.decode('utf-8-sig')
    patched=patch_music_router(router_text)
    updates={}
    if original!=data:updates[helper]=data
    if patched!=router_text:updates[router]=patched.encode('utf-8')
    language=root/'jarvis_track_language.py'
    language_before=language.read_bytes() if language.is_file() else None
    if language_before is not None:
        old_language=language_before.decode('utf-8-sig');new_language=patch_language(old_language)
        if new_language!=old_language:updates[language]=new_language.encode('utf-8')
    if not updates:print('JARVIS MUSIC V9.6 FIX OK - already installed');return
    for path,content in updates.items():compile(content,str(path),'exec')
    backup=root/('backup_music_cdp_v96_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'));backup.mkdir()
    originals={helper:original,router:router_before}
    if language_before is not None:originals[language]=language_before
    for path in updates:(backup/path.name).write_bytes(originals[path])
    def atomic(path,content):
        tmp=path.with_suffix('.v96.tmp')
        try:tmp.write_bytes(content);os.replace(tmp,path)
        finally:tmp.unlink(missing_ok=True)
    try:
        for path,content in updates.items():atomic(path,content)
    except BaseException:
        for path in updates:atomic(path,originals[path])
        raise
    print('Backup:',backup)
    print('JARVIS MUSIC V9.6 FIX OK')
    print('Only music helper, its dispatcher and playlist speech integration changed. Live playback not yet verified.')


def launch(root):
    # Explicit one-time launch; ordinary track commands never start or focus windows.
    import psutil
    path=root/'music_accessible_exe.json'
    exe=Path(json.loads(path.read_text(encoding='utf-8')))
    if not exe.is_file() or re.sub(r'[^\w]','',exe.stem.casefold()).replace('_','') not in ('яндексмузыка','yandexmusic','yandexmusicdesktop'):
        raise MusicError('Saved executable path is not Yandex Music')
    expected=os.path.normcase(str(exe.resolve()))
    for p in psutil.process_iter(['exe']):
        try:
            if p.info['exe'] and os.path.normcase(str(Path(p.info['exe']).resolve()))==expected:
                raise MusicError('Exit Yandex Music fully from the tray first')
        except (psutil.NoSuchProcess,psutil.AccessDenied):
            pass
    subprocess.Popen([str(exe),'--remote-debugging-address=127.0.0.1','--remote-debugging-port=9333'],cwd=str(exe.parent))
    print('Yandex Music launched; wait for its interface to load before testing.')


def save_report(root,info):
    report=root/'music_cdp_v96_diagnostic.json'
    report.write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf-8')
    summary={k:v for k,v in info.items() if k not in ('structural_elements','landmark_ancestors','row_buttons','structure')}
    print(json.dumps(summary,ensure_ascii=False,indent=2))
    print('Diagnostic report:',report)


def health(root):
    helper=root/'jarvis_music_v9.py'
    actual=hashlib.sha256(helper.read_bytes().replace(b'\r\n',b'\n')).hexdigest()
    mine=hashlib.sha256(Path(__file__).read_bytes().replace(b'\r\n',b'\n')).hexdigest()
    data={'version':VERSION,'installed_matches':actual==mine,'playlist':{'exists':False}}
    try:
        index=json.loads((root/INDEX_FILE).read_text(encoding='utf-8'))
        data['playlist']={'exists':True,'scanned':index.get('scanned'),'expected':index.get('expected'),'complete':index.get('complete'),'entries':len(index.get('tracks',[]))}
    except (OSError,ValueError,TypeError):pass
    try:
        with CDP() as c:data['cdp']=c.call('probe')
    except Exception as e:data['cdp']={'desktop_page':False,'error':str(e) if isinstance(e,MusicError) else type(e).__name__}
    try:data['last_result']=json.loads((root/'music_v96_last_result.json').read_text(encoding='utf-8'))
    except (OSError,ValueError):pass
    report=root/'music_v96_health.json'
    report.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(data,ensure_ascii=False,indent=2));print('Report:',report);return data


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--project',type=Path,default=ROOT)
    mode=ap.add_mutually_exclusive_group(required=True)
    mode.add_argument('--health',action='store_true');mode.add_argument('--test-volume',type=int);mode.add_argument('--test',metavar='ARTIST_OR_SONG');mode.add_argument('--test-likes',choices=['ordered','shuffle']);mode.add_argument('--diagnose',action='store_true')
    mode.add_argument('--sync-playlist',action='store_true');mode.add_argument('--sync-current-playlist',action='store_true');
    ap.add_argument('--expected-count',type=int,default=0,help='Exact total shown by the playlist, if known');ap.add_argument('--ask-count',action='store_true');
    mode.add_argument('--install',action='store_true');mode.add_argument('--launch',action='store_true');mode.add_argument('--test-stop',action='store_true')
    a=ap.parse_args();root=a.project.resolve();check_module(root)
    global INDEX_ROOT
    INDEX_ROOT=root
    if not 0<=a.expected_count<=50000:raise MusicError('Invalid expected track count')
    if str(root) not in sys.path:sys.path.insert(0,str(root))
    if a.launch:launch(root);return
    if a.install:install(root);return
    if a.health:health(root);return
    if a.test_volume is not None:
        if not 0<=a.test_volume<=100:raise MusicError('Volume outside 0..100')
        if run_music('volume',a.test_volume)!=f'Громкость Яндекс Музыки: {a.test_volume} процентов.':raise MusicError('Volume failed; see music_v96_last_result.json')
        print('VOLUME OK');return
    try:
        import websocket
        if not hasattr(websocket,'create_connection'):raise ImportError()
    except ImportError:
        raise MusicError('Dependency missing. Run python -m pip install websocket-client in Jarvis .venv') from None
    if a.sync_playlist or a.sync_current_playlist:
        with CDP() as c:
            probe=c.call('probe');print(json.dumps(probe,indent=2),flush=True)
            if not probe.get('desktop_page'):raise MusicError('Desktop renderer unavailable. Fully exit and relaunch Yandex Music with CDP.')
            if not probe.get('playlist_open'):raise MusicError('Open your intended playlist in desktop Yandex Music, then run SYNC_PLAYLIST.cmd again.')
            count=a.expected_count
            if a.ask_count and not count:
                raw=input('Exact number of tracks shown in the open playlist (Enter if unknown): ').strip()
                if raw:
                    if not raw.isdecimal() or not 1<=int(raw)<=50000:raise MusicError('Invalid expected track count')
                    count=int(raw)
            data=sync_playlist(c,root,True,count)
            if not data['complete']:raise MusicError('Playlist index is partial; review scanned/expected counts above')
        return
    if a.diagnose:
        info=health(root)
        if info.get('cdp',{}).get('desktop_page'):
            try:
                with CDP() as c:
                    info['playlist']=c.call('likes_diagnose');info['search']=c.call('diagnose',query='');info['volume']=c.call('transport_volume_status')
            except Exception as exc:info['diagnostic_error']=str(exc) if isinstance(exc,MusicError) else type(exc).__name__
        save_report(root,info);return
    try:
        with CDP() as c:
            print('CDP connected to Yandex Music only.')
            if a.test_stop:
                pause_music(c);save_proof(root,'pause')
                print('CDP STOP OK')
            elif a.test_likes:
                play_likes(c,a.test_likes);save_proof(root,a.test_likes)
                print('CDP LIKES OK:',a.test_likes)
            else:
                q=canonical_title(a.test);title=search_and_play(c,q)
                print('Track playing:',title)
                if q=='TV Girl':save_proof(root,'artist')
                print('CDP PLAY OK')
    except Exception:
        failure_report('pause' if a.test_stop else 'likes' if a.test_likes else 'track',a.test or a.test_likes or '',root)
        try:
            with CDP() as c:
                if a.test_stop:info=c.call('transport_status')
                elif a.test_likes:info=c.call('likes_diagnose')
                else:
                    q=canonical_title(a.test);c.expected_artist=q if q in ARTIST_ALIASES else ''
                    info=c.call('diagnose',query=q)
                save_report(root,info)
        except Exception:pass
        raise

if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('V9.6 FAILED:',str(exc) if isinstance(exc,MusicError) else type(exc).__name__,file=sys.stderr)
        sys.exit(1)
