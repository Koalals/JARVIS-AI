#!/usr/bin/env python3
"""Jarvis Music V9.2: virtualized liked playlist readiness and native next control."""
from __future__ import annotations
import argparse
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
VERSION = '9.2'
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
  if (location.protocol !== 'music-application:' || location.host !== 'desktop') {
    // Only fixture tests can call this on other origins, by replacing this check.
    return {error:'Not the desktop music page'};
  }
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
  const nav = unique(searchLinks.filter(e=>e.closest('nav,aside,[class*="Navbar"],[class*="Sidebar"],[class*="Navigation"]'))) || unique(searchLinks)
    || unique(exact(['поиск','search']).filter(e=>e.tagName==='A' || e.closest('nav,aside,[class*="Navbar"],[class*="Sidebar"],[class*="Navigation"]')))
    || unique(exact(['поиск','search']).filter(e=>!field || !e.contains(field)));
  const tabs = exact(['треки','tracks']);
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
  const artist = e => { if(!e)return ''; const captions=all('[class*="Meta_artistCaption"]',e).filter(inResults); const nodes=captions.length?captions:all(artistSel,e).filter(inResults); return [...new Set(nodes.map(txt).filter(Boolean))].join(', '); };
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
  const wanted=norm(arg?.artist||'');
  const artistMatches=e=>!wanted || all('[class*="Meta_artistCaption"],a[href*="/artist/"]',e).some(n=>norm(txt(n))===wanted) || artist(e).split(',').some(x=>norm(x)===wanted);
  const first=rows.find(artistMatches)||null;
  const scrollParents=[];
  if(rows[0])for(let e=rows[0].parentElement;e;e=e.parentElement) {
    if(e.scrollHeight>e.clientHeight+2&&/auto|scroll/.test(getComputedStyle(e).overflowY))scrollParents.push(e);
    if(e===region)break;
  }
  const index=rows[0]?.getAttribute('data-index');
  const pos=rows[0]?.getAttribute('aria-posinset');
  const atTop=scrollParents.every(e=>e.scrollTop<3)&&(index==null||Number(index)===0)&&(pos==null||Number(pos)===1);
  const firstKey=key(first);
  // Additional guard: no earlier visible track-title landmark may be skipped.
  const landmarks=exactMode?(trackRegion?all(byId('TRACK_TITLE'),trackRegion).filter(e=>inResults(e)&&txt(e)):[]):(region?all(titleSel+','+linkSel,region).filter(e=>inResults(e)&&txt(e)):[]);
  const preceding=!wanted&&!!first&&landmarks.some(e=>!first.contains(e)&&!!(e.compareDocumentPosition(first)&Node.DOCUMENT_POSITION_FOLLOWING));
  const cover = first ? unique(all(byId('PLAY_BUTTON_WITH_COVER'),first)) : null;
  const coverButtons = cover ? all('button',cover) : [];
  // A hover-only cover button can have opacity 0; DOM click does not need a cursor.
  // An explicit Pause control inside this exact cover is a playback indicator.
  const coverPausedControl = coverButtons.length===1 && pauseBtn(coverButtons[0]) && enabled(coverButtons[0]);
  const active = e => !!e && all(buttonSel,e).some(n=>pauseBtn(n)&&rendered(n)&&getComputedStyle(n).visibility!=='hidden'&&Number(getComputedStyle(n).opacity)>0&&!n.disabled);
  const plays=exactMode ? coverButtons.filter(n=>exactCoverPlay(n)&&playBtn(n)) : (first?all(buttonSel,first).filter(playBtn):[]);
  const play=unique(plays);
  const busy = !!region && !!region.querySelector('[aria-busy="true"],[role="progressbar"],[class*="Skeleton_root"]');
  const state = navigator.mediaSession?.playbackState || '';
  const metaTitle = navigator.mediaSession?.metadata?.title || '';
  const confirmed = !!first && !!title(first) && ((exactMode?coverPausedControl:active(first)) ||
     (state==='playing' && norm(metaTitle)===norm(title(first)) && (!artist(first)||norm(navigator.mediaSession?.metadata?.artist)===norm(artist(first)))));
  const matchQuery = q => !!field && norm(field.value)===norm(q) && routeSearch && (exactMode?!!queryInUrl&&norm(queryInUrl)===norm(q):(!queryInUrl || norm(queryInUrl)===norm(q)));
  const snap = () => ({document_epoch:performance.timeOrigin,search_route:routeSearch, search_navigation:!!nav, search_field:!!field,
    tracks_tab:!!tab, tracks_selected:tabSelected, results_region:!!region, rows:rows.length,
    first_title:first?title(first):'', first_key:firstKey, first_play:!!play, artist_match:!!first&&artistMatches(first),
    busy, confirmed, media_state: ['none','paused','playing'].includes(state)?state:'unavailable', exact_track_list:!!trackRegion, exact_cover:!!cover, cover_current:!!cover&&/PlayButtonWithCover_root_current__/.test(cls(cover)), cover_pause:coverPausedControl, at_top:atTop&&!preceding, query_matches:arg?.query ? matchQuery(arg.query):false,
    url_query_matches:arg?.query ? norm(queryInUrl)===norm(arg.query):false,
    has_url_query:!!queryInUrl});
  if(op==='status')return snap();
  if(op==='diagnose') {
    // Include only structural attributes, not account values, page HTML, full
    // URLs, cookies, search history, personal labels or song/artist text.
    const safeClass=e=>cls(e).split(/\s+/).filter(x=>/^[A-Za-z][A-Za-z0-9_-]{0,99}$/.test(x)&&/track|search|meta|list|row|play|cover|card|button|scroll|result|skeleton|virtual/i.test(x)).slice(0,5).join(' ');
    const safeAttr=v=>typeof v==='string'&&/^[a-zA-Z][a-zA-Z0-9_-]{0,79}$/.test(v)&&/track|search|meta|list|row|play|cover|card|button|scroll|result|skeleton|virtual/i.test(v)?v:null;
    const brief=e=>e?{tag:e.tagName,role:safeAttr(e.getAttribute('role')),testid:safeAttr(e.getAttribute('data-testid')||e.getAttribute('data-test-id')),class:safeClass(e),is_track_link:e.matches(linkSel),is_play:playBtn(e),is_pause:pauseBtn(e),children:e.children.length}:null;
    const path=e=>{const out=[];for(let p=e;p&&p!==region&&out.length<6;p=p.parentElement)out.push(brief(p));return out;};
    const relevant=region?all('a,button,[role="button"],[role="row"],[role="listitem"],[class*="Track"],[class*="Meta"],[class*="Cover"],[class*="PlayButton"],[class*="SearchResults"],[class*="Virtual"],[data-testid],[data-test-id]',region).filter(e=>inResults(e)&&(safeClass(e)||safeAttr(e.getAttribute('data-testid')||e.getAttribute('data-test-id'))||e.matches(linkSel)||e.matches(buttonSel))):[];
    const uniqueStruct=[];const seen=new Set();
    for(const e of relevant){const x=brief(e);const k=JSON.stringify(x);if(!seen.has(k)){seen.add(k);uniqueStruct.push(x);}if(uniqueStruct.length>=70)break;}
    const likely=region?all('a,button,[role="button"],[class*="Track"],[class*="Meta"]',region).filter(e=>inResults(e)&&(e.matches(linkSel)||playBtn(e)||pauseBtn(e)||e.matches(titleSel))).slice(0,12):[];
    const coverControls=coverButtons.map(e=>({element:brief(e),label_kind:pauseBtn(e)?'pause':/^(?:воспроизвести|слушать|играть|включить|play)(?:[\s:—-]|$)/i.test(label(e))?'play':'unknown',disabled:!enabled(e),icons:all('svg,[data-testid],[data-test-id]',e).slice(0,8).map(brief)}));
    return {...snap(),document_epoch:undefined,first_title:undefined,first_key:undefined,cover_controls:coverControls,nav:brief(nav),input:brief(field),tab:brief(tab),region:brief(region),row:brief(first),row_buttons:first?all(buttonSel,first).slice(0,16).map(brief):[],play:brief(play),input_count:all('input').length,track_landmarks:landmarks.length,earlier_landmark:preceding,structural_elements:uniqueStruct,landmark_ancestors:likely.map(path)};
  }
  if(op==='navigate') { if(routeSearch&&field)return {ok:true}; if(!nav)return {error:'Search navigation not unique'}; nav.click();return {ok:true}; }
  if(op==='open_search_route') {
    // Recovery only: navigate to the app's own search page. No external URL,
    // browser input, focus, storage access or credential access.
    const q=String(arg?.query||'');if(!q.trim()||q.length>160)return {error:'Invalid query'};
    const k=['text','query','q','searchText'].find(x=>params.has(x))||'text';
    const url=new URL('/search','music-application://desktop/');url.searchParams.set(k,q);
    setTimeout(()=>location.assign(url.href),0);return {ok:true};
  }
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
  if(location.protocol!=='music-application:'||location.host!=='desktop')return {error:'Not the desktop music page'};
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
  const collection=unique(all(controls).filter(e=>outside(e)&&enabled(e)&&label(e)==='коллекция'&&validLocalLink(e)));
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
  const shuffle=unique(buttonPool.filter(e=>['SHUFFLE_BUTTON','PLAYER_SHUFFLE_BUTTON','PLAYERBAR_SHUFFLE_BUTTON'].includes(tid(e))&&(!root||!root.contains(e))))||unique(buttonPool.filter(e=>inPlayer(e)&&shuffleLabel(e)));
  function shuffleState(e){
    if(!e)return null;
    for(const k of ['aria-pressed','aria-checked','data-active','data-checked']){const v=e.getAttribute(k);if(v==='true')return true;if(v==='false')return false;}
    const state=e.getAttribute('data-state');if(['checked','on','active'].includes(state))return true;if(['unchecked','off','inactive'].includes(state))return false;
    const l=label(e);if(/^(выключить|отключить|disable|turn off) (перемешивание|случайный порядок|shuffle)/.test(l))return true;if(/^(включить|enable|turn on) (перемешивание|случайный порядок|shuffle)/.test(l))return false;
    if(/(?:^|[\s_-])(?:active|selected|checked|enabled)(?:[\s_-]|$)/i.test(cls(e)))return true;
    if(/(?:^|[\s_-])(?:inactive|unselected|unchecked|off)(?:[\s_-]|$)/i.test(cls(e)))return false;
    return null;
  }
  const shuffleOn=shuffleState(shuffle);
  const next=unique(buttonPool.filter(e=>['NEXT_TRACK_BUTTON','NEXT_BUTTON','PLAYER_NEXT_BUTTON'].includes(tid(e))&&inPlayer(e)&&(!root||!root.contains(e))))||unique(buttonPool.filter(e=>inPlayer(e)&&/^(следующий трек|следующая композиция|next track|next)(?:$|[\s:—.!-])/.test(label(e))));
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
  if(location.protocol!=='music-application:'||location.host!=='desktop')return {error:'Not the desktop music page'};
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
  const chosen=controls.length===1?controls[0]:controls.length===0&&coverControls.length===1?coverControls[0]:null;
  const state=navigator.mediaSession?.playbackState||'';
  const controlState=chosen?(pause(chosen)?'playing':'paused'):'unknown';
  // A known player control is stronger evidence than mediaSession='none',
  // which some Electron apps leave unset. Contradictory explicit states fail.
  const conflict=(state==='playing'&&controlState==='paused')||(state==='paused'&&controlState==='playing');
  const effective=conflict?'unknown':controlState!=='unknown'?controlState:['paused','playing'].includes(state)?state:'unknown';
  const snapshot=()=>({state:effective,media_state:['paused','playing','none'].includes(state)?state:'unknown',control_state:controlState,control:!!chosen,global_candidates:controls.length,current_covers:activeCovers.length,conflict});
  if(op==='transport_status')return snapshot();
  if(op==='transport_pause'){
    if(effective==='paused')return {ok:true,already:true};
    if(effective!=='playing'||!chosen||!pause(chosen))return {error:'Unique active music pause control unavailable'};
    chosen.click();return {ok:true};
  }
  return {error:'Unknown transport operation'};
})'''


class CDP:
    expected_artist = ''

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
        if self.expected_artist and not op.startswith(('likes_','transport_')):
            arg['artist'] = self.expected_artist
        js = TRANSPORT_JS if op.startswith('transport_') else LIKES_JS if op.startswith('likes_') else JS
        expr = js + '(' + json.dumps(op) + ',' + json.dumps(arg, ensure_ascii=True) + ')'
        self.ws.send(json.dumps({'id':i, 'method':'Runtime.evaluate', 'params':{
            'expression':expr,'returnByValue':True,'awaitPromise':False}}))
        end = time.monotonic() + 3
        while time.monotonic() < end:
            self.ws.settimeout(max(.1,end-time.monotonic()))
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
    end = time.monotonic() + timeout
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


def search_and_play(client, query, play=True, artist=''):
    query=canonical_title(query) if isinstance(query,str) else query
    if not isinstance(query,str) or not query.strip() or len(query)>160 or any(ord(c)<32 for c in query):
        raise MusicError('Invalid search query')
    query=query.strip()
    client.expected_artist=canonical_title(artist) if artist else (query if query in ARTIST_ALIASES else '')
    last_error=None
    for recovery in (False,True):
        try:
            old=client.call('status',query=query)
            same=bool(old.get('query_matches')) and old.get('search_route',True)
            if recovery:
                # The previous attempt could not demonstrate freshness. A local
                # navigation reloads the search view, not the Windows desktop.
                try:client.call('open_search_route',query=query)
                except MusicError:pass # navigation may destroy the old JS context
                same=False
                old_key=old.get('first_key','')
                # Never assume a reload worked: require a fresh search route.
                epoch=old.get('document_epoch')
                reloaded=wait_status(client,query,lambda z:epoch is not None and z.get('document_epoch') is not None and z.get('document_epoch')!=epoch and z.get('query_matches') and z.get('tracks_tab'),10,'Search recovery did not reach a newly loaded page')
                recovery_epoch=reloaded['document_epoch']
            else:
                old_key=old.get('first_key','')
                if not old.get('search_route',True) or not old.get('search_field'):
                    client.call('navigate')
                    wait_status(client,query,lambda z:z.get('search_route',True) and z.get('search_field'),5,'Search page not opened')
                if not same:client.call('query',query=query)
                wait_status(client,query,lambda z:z.get('query_matches') and z.get('tracks_tab'),7,'Search did not open / query not confirmed')
            client.call('tracks',query=query)
            wait_status(client,query,lambda z:z.get('query_matches') and z.get('tracks_selected'),6,'Tracks tab not selected')
            client.call('scroll_results',query=query)
            def fresh(z):
                return (z.get('query_matches') and z.get('tracks_selected') and z.get('results_region') and
                        not z.get('busy') and z.get('at_top') and bool(z.get('first_title')) and bool(z.get('first_key')) and
                        (not client.expected_artist or z.get('artist_match')) and
                        (not play or z.get('first_play') or z.get('confirmed')) and
                        (not recovery or z.get('document_epoch')==recovery_epoch) and
                        (same or not old_key or z['first_key']!=old_key or recovery))
            first=stable_result(client,query,fresh,10)
        except MusicError as exc:
            last_error=exc
            if not recovery:continue
            raise
        if not play:return first['first_title']
        key=first['first_key']
        # Do not retry a click after it might have been executed: that could pause playback.
        client.call('play_first',query=query,key=key)
        wait_status(client,query,lambda z:z.get('query_matches') and z.get('first_key')==key and z.get('confirmed'),6,'First track playback not confirmed')
        return first['first_title']
    raise last_error or MusicError('Search unavailable')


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
    'Cigarettes After Sex': ('сигаретс афтер секс','сигаретс афтер сэкс','cigarettes after sex'),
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
        if q and len(q)<=160:return '',(action,('artist',canonical_title(q)))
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
    return r


def wait_likes(client,condition,timeout,reason):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        s=client.call('likes_status')
        if condition(s):return s
        time.sleep(.15)
    raise MusicError(reason)


def play_likes(client, mode):
    if mode not in ('ordered','shuffle'):raise MusicError('Unknown playlist mode')
    state=client.call('likes_status')
    if not state.get('full_playlist'):
        client.call('likes_collection')
        wait_likes(client,lambda s:s.get('full_playlist') or s.get('likes_link'),5,'Liked playlist link not identified')
        client.call('likes_open')
        wait_likes(client,lambda s:s.get('full_playlist'),6,'Full liked playlist not opened')
    client.call('likes_reset')
    end=time.monotonic()+12
    first=None;reset_at=0.0;stable_key=None;stable_at=0.0
    while time.monotonic()<end:
        state=client.call('likes_status');now=time.monotonic()
        if state.get('ready') and (state.get('first_play') or state.get('first_playing')):
            if state.get('first_key')!=stable_key:stable_key=state.get('first_key');stable_at=now
            elif now-stable_at>=.35:first=state;break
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
    playing=wait_likes(client,lambda s:s.get('ready') and s.get('first_key')==key and s.get('first_playing'),6,'First liked track playback not confirmed')
    wait_likes(client,lambda s:s.get('first_playing') and s.get('shuffle_enabled') and isinstance(s.get('shuffle_on'),bool),5,'Native shuffle state not available')
    shuffled=mode=='shuffle'
    client.call('likes_shuffle',key=key,enabled=shuffled)
    state=wait_likes(client,lambda s:s.get('first_playing') and s.get('first_key')==key and s.get('shuffle_on') is shuffled,4,'Native shuffle mode not confirmed')
    if shuffled:
        # If the native control was enabled after the first track started,
        # advance once via the player's shuffled queue, not a sampled DOM row.
        before=(state.get('media_title'),state.get('media_artist'))
        client.call('likes_next',key=key)
        def advanced(s):
            after=(s.get('media_title'),s.get('media_artist'))
            return s.get('full_playlist') and s.get('shuffle_on') is True and not s.get('first_playing') and (
                bool(s.get('active_key') and s['active_key']!=key) or (s.get('media_state')=='playing' and bool(after[0]) and after!=before))
        wait_likes(client,advanced,6,'Shuffled next track not confirmed')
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


def failure_report(op,query,root=None):
    root=Path(root) if root is not None else Path(__file__).resolve().parent
    try:
        with CDP() as c:
            if op=='likes':info=c.call('likes_diagnose');name='likes'
            elif op=='pause':info=c.call('transport_status');name='pause'
            else:
                q=canonical_title(query)
                c.expected_artist=q if op=='artist' or q in ARTIST_ALIASES else ''
                info=c.call('diagnose',query=q);name='search'
        report=root/('music_cdp_v92_'+name+'_diagnostic.json')
        report.write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf-8')
        logging.info('Music V9.2 diagnostic: %s',report.name)
    except Exception as exc:logging.warning('Music V9.2 diagnostic unavailable: %s',type(exc).__name__)


def run_music(op,query):
    try:
        if op not in ('track','search','artist','likes','pause'):
            return 'BG: unsupported CDP command'
        with CDP() as c:
            if op=='likes':play_likes(c,query)
            elif op=='pause':pause_music(c)
            else:search_and_play(c,query,play=op!='search',artist=canonical_title(query) if op=='artist' else '')
        return 'Готово.'
    except Exception as exc:
        logging.warning('Yandex Music V9.2: %s',str(exc) if isinstance(exc,MusicError) else type(exc).__name__)
        failure_report(op,query)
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
    path=root/'music_cdp_v92_verified.json'
    try:p=json.loads(path.read_text(encoding='utf-8'))
    except (OSError,ValueError):p={}
    if p.get('script')!=script_hash():p={'script':script_hash(),'tests':{}}
    p['tests'][test]=time.time();path.write_text(json.dumps(p),encoding='utf-8')


def install(root):
    helper=check_module(root);original=helper.read_bytes();data=Path(__file__).read_bytes()
    if original==data:print('V9.2 already installed');return
    if hashlib.sha256(original.replace(b'\r\n',b'\n')).hexdigest() not in (BASELINE_HASH,V91_HASH):
        raise MusicError('Unexpected helper version; no files changed')
    compile(data,str(helper),'exec')
    backup=root/('backup_music_cdp_v92_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'));backup.mkdir()
    (backup/helper.name).write_bytes(original)
    tmp=helper.with_suffix('.v92.tmp')
    try:
        tmp.write_bytes(data);os.replace(tmp,helper)
    finally:tmp.unlink(missing_ok=True)
    print('Backup:',backup)
    print('JARVIS MUSIC V9.2 FIX OK')
    print('Only jarvis_music_v9.py replaced. Live ordered/shuffle playback not yet verified.')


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
    report=root/'music_cdp_v92_diagnostic.json'
    report.write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf-8')
    summary={k:v for k,v in info.items() if k not in ('structural_elements','landmark_ancestors','row_buttons','structure')}
    print(json.dumps(summary,ensure_ascii=False,indent=2))
    print('Diagnostic report:',report)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--project',type=Path,default=ROOT)
    mode=ap.add_mutually_exclusive_group(required=True)
    mode.add_argument('--test',metavar='ARTIST_OR_SONG');mode.add_argument('--test-likes',choices=['ordered','shuffle']);mode.add_argument('--diagnose',action='store_true')
    mode.add_argument('--install',action='store_true');mode.add_argument('--launch',action='store_true');mode.add_argument('--test-stop',action='store_true')
    a=ap.parse_args();root=a.project.resolve();check_module(root)
    if str(root) not in sys.path:sys.path.insert(0,str(root))
    if a.launch:launch(root);return
    if a.install:install(root);return
    try:
        import websocket
        if not hasattr(websocket,'create_connection'):raise ImportError()
    except ImportError:
        raise MusicError('Dependency missing. Run python -m pip install websocket-client in Jarvis .venv') from None
    if a.diagnose:
        with CDP() as c:info=c.call('likes_diagnose')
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
        print('V9.2 FAILED:',str(exc) if isinstance(exc,MusicError) else type(exc).__name__,file=sys.stderr)
        sys.exit(1)
