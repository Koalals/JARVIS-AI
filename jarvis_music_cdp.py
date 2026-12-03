#!/usr/bin/env python3
"""Jarvis Music V8.2: opt-in local CDP music control, test before install."""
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
MARKER = '# JARVIS_MUSIC_CDP_V82'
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
  const knownField = all(byId('SEARCH_PAGE_SEARCH_INPUT')).filter(e=>e.tagName==='INPUT'&&scope(e)&&!e.readOnly&&enabled(e));
  const field = knownField.length ? unique(knownField) : unique(all('input').filter(e=>scope(e)&&!e.readOnly&&enabled(e)&&
    (/search|поиск|найти/i.test([e.type,e.placeholder,e.getAttribute('aria-label'),e.getAttribute('data-testid'),String(e.className)].join(' ')) ||
      (routeSearch && (e.type==='text'||e.type==='search')))));
  const nav = unique(exact(['поиск','search']).filter(e=>e.tagName==='A' || e.closest('nav,aside,[class*="Navbar"],[class*="Sidebar"]')))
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
  const first=rows[0]||null;
  const scrollParents=[];
  if(first)for(let e=first.parentElement;e;e=e.parentElement) {
    if(e.scrollHeight>e.clientHeight+2&&/auto|scroll/.test(getComputedStyle(e).overflowY))scrollParents.push(e);
    if(e===region)break;
  }
  const index=first?.getAttribute('data-index');
  const pos=first?.getAttribute('aria-posinset');
  const atTop=scrollParents.every(e=>e.scrollTop<3)&&(index==null||Number(index)===0)&&(pos==null||Number(pos)===1);
  const firstKey=key(first);
  // Additional guard: no earlier visible track-title landmark may be skipped.
  const landmarks=exactMode?(trackRegion?all(byId('TRACK_TITLE'),trackRegion).filter(e=>inResults(e)&&txt(e)):[]):(region?all(titleSel+','+linkSel,region).filter(e=>inResults(e)&&txt(e)):[]);
  const preceding=!!first&&landmarks.some(e=>!first.contains(e)&&!!(e.compareDocumentPosition(first)&Node.DOCUMENT_POSITION_FOLLOWING));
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
  const snap = () => ({search_route:routeSearch, search_navigation:!!nav, search_field:!!field,
    tracks_tab:!!tab, tracks_selected:tabSelected, results_region:!!region, rows:rows.length,
    first_title:first?title(first):'', first_key:firstKey, first_play:!!play,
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
    return {...snap(),first_title:undefined,first_key:undefined,cover_controls:coverControls,nav:brief(nav),input:brief(field),tab:brief(tab),region:brief(region),row:brief(first),row_buttons:first?all(buttonSel,first).slice(0,16).map(brief):[],play:brief(play),input_count:all('input').length,track_landmarks:landmarks.length,earlier_landmark:preceding,structural_elements:uniqueStruct,landmark_ancestors:likely.map(path)};
  }
  if(op==='navigate') { if(field)return {ok:true}; if(!nav)return {error:'Search navigation not unique'}; nav.click();return {ok:true}; }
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


class CDP:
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
        expr = JS + '(' + json.dumps(op) + ',' + json.dumps(arg, ensure_ascii=True) + ')'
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
        s = client.call('status',query=query)
        if condition(s):
            return s
        time.sleep(.15)
    raise MusicError(reason)


def search_and_play(client, query, play=True):
    if not isinstance(query,str) or not query.strip() or len(query)>160 or any(ord(c)<32 for c in query):
        raise MusicError('Invalid search query')
    query=query.strip()
    old=client.call('status',query=query)
    if not old.get('search_field'):
        client.call('navigate')
        old=wait_status(client,query,lambda s:s.get('search_field'),4,'Search field not found')
    same=bool(old.get('query_matches'))
    if not same:
        client.call('query',query=query)
    wait_status(client,query,lambda s:s.get('query_matches') and s.get('tracks_tab'),8,'Search did not open / query not confirmed')
    client.call('tracks',query=query)
    wait_status(client,query,lambda s:s.get('query_matches') and s.get('tracks_selected'),5,'Tracks tab not selected')
    client.call('scroll_results',query=query)
    # Require search results to be fresh and stable. No guess from bottom player.
    old_key=old.get('first_key','')
    def fresh(s):
        return (s.get('query_matches') and s.get('tracks_selected') and s.get('results_region') and
                not s.get('busy') and s.get('at_top') and bool(s.get('first_title')) and bool(s.get('first_key')) and
                (not play or s.get('first_play') or s.get('confirmed')) and
                (same or not old_key or s['first_key']!=old_key))
    first=wait_status(client,query,fresh,8,'Fresh first track or its play control not identified')
    # One short stability check; no fixed multisecond sleep.
    time.sleep(.18)
    first2=client.call('status',query=query)
    if not fresh(first2) or first2['first_key']!=first['first_key']:
        raise MusicError('Search results still changing; retry')
    if not play:
        return first['first_title']
    key=first['first_key']
    client.call('play_first',query=query,key=key)
    wait_status(client,query,lambda s:s.get('first_key')==key and s.get('confirmed'),5,'First track playback not confirmed')
    return first['first_title']


def run_music(op,query):
    try:
        if op not in ('track','search'):
            return 'BG: unsupported CDP command'
        with CDP() as c:
            search_and_play(c,query,play=(op=='track'))
        return 'Готово.'
    except Exception as exc:
        # Avoid logging URLs, query, credentials or arbitrary page content.
        logging.warning('Yandex Music CDP: %s',str(exc) if isinstance(exc,MusicError) else type(exc).__name__)
        return 'BG: CDP search/play failed'


def check_module(root):
    p=root/'jarvis_yandex_music.py'
    if not p.is_file() or not (root/'Start_AI_Local.bat').is_file() or not (root/'jarvis_action_status.py').is_file():
        raise MusicError('V7 project files not found')
    return p


def install(root):
    p=check_module(root)
    # Install only after a fresh successful test against this machine's real app.
    stamp=root/'music_cdp_v82_verified.json'
    try:
        proof=json.loads(stamp.read_text(encoding='utf-8'))
        if proof.get('script')!=hashlib.sha256(Path(__file__).read_bytes()).hexdigest() or not 0<=time.time()-proof['time']<3600:
            raise ValueError()
    except (OSError,ValueError,KeyError,TypeError):
        raise MusicError('Run --test with a song successfully before installing V8.2') from None
    original=p.read_bytes()
    if MARKER.encode() in original:
        print('V8.2 already installed');return
    if hashlib.sha256(original.replace(b'\r\n',b'\n')).hexdigest()!=V7_HASH:
        raise MusicError('Unexpected V7 source; no files changed')
    helper=root/'jarvis_music_cdp.py'
    if helper.exists():
        raise MusicError('Existing CDP helper found; no files changed')
    patch='''\n\n# JARVIS_MUSIC_CDP_V82\n_v7_bg_run_ui = _bg_run_ui\ndef _bg_run_ui(op, row, query=''):\n    if op in ('track','search'):\n        from jarvis_music_cdp import run_music\n        return run_music(op,query)\n    return _v7_bg_run_ui(op,row,query)\n'''
    updated=original.decode('utf-8')+patch
    compile(updated,str(p),'exec')
    data=Path(__file__).read_bytes();compile(data,str(helper),'exec')
    backup=root/('backup_music_cdp_v82_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f'))
    backup.mkdir();(backup/p.name).write_bytes(original)
    tmp=p.with_suffix('.v8.tmp')
    try:
        helper.write_bytes(data);tmp.write_bytes(updated.encode('utf-8'));os.replace(tmp,p)
    except Exception:
        helper.unlink(missing_ok=True);raise
    finally:
        tmp.unlink(missing_ok=True)
    print('Backup:',backup)
    print('JARVIS MUSIC V8.2 FIX OK')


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
    report=root/'music_cdp_v82_diagnostic.json'
    report.write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf-8')
    summary={k:v for k,v in info.items() if k not in ('structural_elements','landmark_ancestors','row_buttons')}
    print(json.dumps(summary,ensure_ascii=False,indent=2))
    print('Diagnostic report:',report)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--project',type=Path,default=ROOT)
    mode=ap.add_mutually_exclusive_group(required=True)
    mode.add_argument('--test',metavar='SONG');mode.add_argument('--diagnose',action='store_true')
    mode.add_argument('--install',action='store_true');mode.add_argument('--launch',action='store_true')
    a=ap.parse_args();root=a.project.resolve();check_module(root)
    if a.launch:launch(root);return
    if a.install:install(root);return
    try:
        import websocket
        if not hasattr(websocket,'create_connection'):raise ImportError()
    except ImportError:
        raise MusicError('Dependency missing. Run python -m pip install websocket-client in Jarvis .venv') from None
    if a.diagnose:
        with CDP() as c:info=c.call('diagnose')
        save_report(root,info);return
    proof=root/'music_cdp_v82_verified.json';proof.unlink(missing_ok=True)
    try:
        with CDP() as c:
            print('CDP connected to Yandex Music only.')
            title=search_and_play(c,a.test)
            print('First track playing:',title)
        proof.write_text(json.dumps({'time':time.time(),'script':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}),encoding='utf-8')
        print('CDP PLAY OK. Now run --install.')
    except Exception:
        try:
            with CDP() as c:save_report(root,c.call('diagnose',query=a.test))
        except Exception:pass
        raise

if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('V8.2 FAILED:',str(exc) if isinstance(exc,MusicError) else type(exc).__name__,file=sys.stderr)
        sys.exit(1)
