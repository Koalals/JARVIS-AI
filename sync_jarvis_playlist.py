#!/usr/bin/env python3
"""Jarvis V9.4 playlist sync recovery. Manual playlist selection, no navigation or code installation."""
from __future__ import annotations
import argparse
import ast
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlsplit
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler

ROOT = Path.home() / 'Downloads' / 'JarviZX' / 'JarviZX' / 'Jarvis_clean'

BASE = 'http://127.0.0.1:9333'

PLAYLIST_ID = 'lk.0b7a619f-6959-4c27-9fa5-4fee409e5832'

INDEX_FILE = 'music_playlist_index.json'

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

INDEX_JS = r'''(function(op,arg){
  // Compare parsed URLs rather than relying on Location.host for a custom scheme.
  // Both URLs must identify the same local desktop renderer; do not accept web pages.
  const parse=u=>{try{return new URL(u);}catch{return null;}};
  const loc=parse(location.href), doc=parse(document.URL);
  const desktop=u=>!!u&&u.protocol==='music-application:'&&u.host==='desktop'&&!u.username&&!u.password;
  const trusted=desktop(loc)&&desktop(doc);
  const originKind=u=>!u?'unknown':desktop(u)?'desktop':u.protocol==='chrome-error:'?'chrome-error':u.protocol==='about:'?'about':u.protocol==='https:'?'https':u.protocol==='http:'?'http':'other';
  if(op==='index_probe'){
    const root=trusted?document.querySelector('[data-testid="PLAYLIST_PAGE"],[data-test-id="PLAYLIST_PAGE"]'):null;
    return {desktop_page:trusted,location_kind:originKind(loc),document_kind:originKind(doc),ready_state:document.readyState,playlist_open:!!root,visible_rows:root?root.querySelectorAll('[data-testid="TRACK_PLAYLIST"],[data-test-id="TRACK_PLAYLIST"]').length:0};
  }
  if(!trusted)return {error:'Desktop page unavailable. Exit Yandex Music fully, relaunch with CDP, then open the playlist inside the desktop app.'};
  const all=(s,r=document)=>Array.from(r.querySelectorAll(s));
  const id=s=>`[data-testid="${s}"],[data-test-id="${s}"]`;
  const txt=e=>String(e?.textContent||'').trim().replace(/\s+/g,' ');
  const cls=e=>String(e?.getAttribute('class')||'');
  const rendered=e=>!!e&&e.getClientRects().length>0&&getComputedStyle(e).display!=='none'&&!e.closest('[hidden],[aria-hidden="true"]');
  const unique=a=>a.length===1?a[0]:null;
  const norm=s=>String(s||'').toLowerCase().replace(/ё/g,'е').trim();
  const route=loc.pathname.replace(/\/$/,'');
  const wanted='/playlists/'+arg.playlist;
  const target=route===wanted;
  const root=unique(all(id('PLAYLIST_PAGE')).filter(rendered));
  const heading=root?unique(all('h1,[role="heading"][aria-level="1"]',root).filter(rendered)):null;
  const page=!!root&&!!heading;
  if(!page)return {page:false,target};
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
    const stableKey=ix!==''?'position:'+ix:href?'track:'+href:'title:'+txt(title)+'|'+names.join('|');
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
        if op not in ('index_probe','index_status','index_reset','index_scroll'):
            raise MusicError('Unexpected index operation')
        js = INDEX_JS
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

def limit(client,seconds):
    deadline=getattr(client,'deadline',None)
    return max(0.,min(seconds,deadline-time.monotonic())) if deadline is not None else seconds

def sync_playlist(client,root,manual=True,expected_count=0):
    # The user explicitly runs this once, not in response to an ordinary play command.
    if not manual:raise MusicError('Open the desired playlist manually; automatic navigation is disabled')
    arg={'playlist':PLAYLIST_ID,'manual':True}
    client.deadline=time.monotonic()+900
    def status():return client.call('index_status',**arg)
    def wait_ready(timeout=10):
        end=time.monotonic()+limit(client,timeout)
        while time.monotonic()<end:
            try:s=status()
            except MusicError as e:
                if str(e) not in ('CDP evaluation failed','Unexpected response from music interface'):raise
                time.sleep(.2);continue
            if s.get('page') and s.get('items'):return s
            time.sleep(.2)
        raise MusicError('Open the specified full playlist in desktop Yandex Music, then use --sync-current-playlist')
    records={};complete=False;reason='';heading='';expected=expected_count
    try:
        s=wait_ready(15);heading=s['heading'];route=s.get('route','')
        if not expected:expected=s.get('expected',0)
        print('Playlist:',heading,'; expected tracks:',expected or 'unknown',flush=True)
        client.call('index_reset',**arg)
        end=time.monotonic()+limit(client,10)
        while time.monotonic()<end:
            s=status()
            if s.get('page') and s.get('items') and s.get('filter_ok') and not s.get('filled') and s.get('pos',0)<3:break
            time.sleep(.2)
        else:raise MusicError('Playlist filters or first rows not ready')
        last_count=0;last_keys=set();unchanged=0;bottom_stable=0;last_print=0
        for step in range(2500):
            if limit(client,1)<=0:raise MusicError('Playlist scan time limit reached')
            if not s.get('page') or not s.get('filter_ok') or s.get('filled'):raise MusicError('Playlist changed during scan')
            if s.get('heading')!=heading or s.get('route','')!=route:raise MusicError('Playlist changed during scan')
            items=s.get('items',[])
            keys={x['key'] for x in items}
            if last_keys and keys and not keys.intersection(last_keys):
                # Virtualized list scrolled too far; do not mark a gapped scan complete.
                raise MusicError('Playlist scan lost overlap between batches')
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
                delta=max(12,float(s.get('view',0))*.55)
                client.call('index_scroll',position=float(s['pos'])+delta,**arg)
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
    data={'playlist':PLAYLIST_ID,'source':'manually opened playlist','heading':heading,'expected':expected or None,'scanned':len(records),'complete':complete,'tracks':tracks}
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



def check_installed(root):
    helper=root/'jarvis_music_v9.py'
    if not helper.is_file():
        raise MusicError('Jarvis V9.4 is not installed. Install the existing V9.4 update first.')
    try:
        tree=ast.parse(helper.read_text(encoding='utf-8-sig'))
        values={}
        for n in tree.body:
            if isinstance(n,ast.Assign):
                for t in n.targets:
                    if isinstance(t,ast.Name) and t.id in ('VERSION','INDEX_FILE','PLAYLIST_ID'):
                        values[t.id]=ast.literal_eval(n.value)
        if values.get('VERSION')!='9.4' or values.get('INDEX_FILE')!=INDEX_FILE or values.get('PLAYLIST_ID')!=PLAYLIST_ID:
            raise ValueError('unexpected version')
    except (OSError,ValueError,SyntaxError):
        raise MusicError('The installed music module is not the expected V9.4. No files changed.') from None


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--project',type=Path,default=ROOT)
    ap.add_argument('--diagnose',action='store_true',help='Only inspect page state; no changes')
    ap.add_argument('--expected-count',type=int,default=0)
    a=ap.parse_args()
    if not 0<=a.expected_count<=50000:raise MusicError('Invalid expected track count')
    root=a.project.resolve()
    if not a.diagnose:check_installed(root)
    try:import websocket
    except ImportError:raise MusicError('Install websocket-client in the Jarvis virtual environment') from None
    with CDP() as c:
        p=c.call('index_probe')
        print(json.dumps(p,indent=2),flush=True)
        if a.diagnose:return
        if not p.get('desktop_page'):
            raise MusicError('Exit Yandex Music fully, relaunch with CDP, and open your playlist in the desktop app. No index changed.')
        if not p.get('playlist_open'):
            print('Open your intended playlist inside the desktop app. Waiting briefly for its tracks...',flush=True)
        data=sync_playlist(c,root,manual=True,expected_count=a.expected_count)
        if not data['complete']:print('Partial vocabulary only. Not all tracks verified.',flush=True)

if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('PLAYLIST SYNC FAILED:',str(exc) if isinstance(exc,MusicError) else type(exc).__name__,file=sys.stderr)
        sys.exit(1)

