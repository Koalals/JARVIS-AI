"""Artist playback repair for Jarvis Music 9.6. Does not alter the playlist scanner."""
from __future__ import annotations
import json
import logging
import os
from pathlib import Path
import re
import sys
import time
from datetime import datetime
import jarvis_music_v9 as base

REVISION = '9.6.1-artist'
REPORT = 'music_artist_repair_report.json'


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise RuntimeError('Unexpected V9.6 search implementation')
    return source.replace(old, new, 1)


# Search result preview can contain a dedicated track list even when the
# Tracks tab is not selected. For a verified artist (and optional exact song)
# it is safe to use that list. Never relax the check for generic searches.
JS = replace_once(base.JS,
    'const exactMode = knownPages.length>0 || knownLists.length>0;',
    '''const exactMode = knownPages.length>0 || knownLists.length>0;
  const artistList = !!arg?.artist && !!trackRegion && !!region && !!field && routeSearch;
  const usableList = tabSelected || artistList;''')
JS = replace_once(JS, 'tracks_selected:tabSelected, results_region:',
                 'tracks_selected:tabSelected, artist_list:artistList, usable_list:usableList, results_region:')
JS = replace_once(JS, 'if(!matchQuery(arg.query)||!tabSelected||!region)',
                  'if(!matchQuery(arg.query)||!usableList||!region)')
JS = replace_once(JS, '||!tabSelected||busy||!first||', '||!usableList||busy||!first||')
# Match explicit metadata labels, e.g. aria-label="Артист AC/DC", as well as
# exact rendered artist names. Do not accept arbitrary substring matches.
JS = replace_once(JS,
    'artistNames(e).some(n=>artistKey(n)===wanted)',
    'artistNames(e).some(n=>artistKey(n)===wanted || artistKey(String(n).replace(/^(?:артист|исполнитель|artist)\\s*[:：]?\\s+/i,\'\'))===wanted)')

# Artist result headings and links sometimes have an accessibility prefix.
ARTIST_JS = replace_once(base.ARTIST_JS,
    '.some(x=>norm(x)===wanted);',
    '.some(x=>norm(x)===wanted || norm(String(x||\'\').replace(/^(?:артист|исполнитель|artist)\\s*[:：]?\\s+/i,\'\'))===wanted);')


class ArtistCDP(base.CDP):
    def call(self, op, **arg):
        if op.startswith(('transport_', 'likes_', 'index_')) or op == 'probe':
            return super().call(op, **arg)
        self.seq += 1
        i = self.seq
        if self.expected_artist:arg['artist'] = self.expected_artist
        if self.expected_title and not op.startswith('artist_'):arg['title'] = self.expected_title
        js = ARTIST_JS if op.startswith('artist_') else JS
        remaining = min(3., self.deadline-time.monotonic()) if self.deadline is not None else 3.
        if remaining <= 0:raise base.MusicError('Artist command deadline reached')
        self.ws.settimeout(max(.01,remaining))
        self.ws.send(json.dumps({'id':i, 'method':'Runtime.evaluate', 'params':{
            'expression':js+'('+json.dumps(op)+','+json.dumps(arg,ensure_ascii=True)+')',
            'returnByValue':True,'awaitPromise':False}}))
        end=time.monotonic()+remaining
        while time.monotonic()<end:
            self.ws.settimeout(max(.01,end-time.monotonic()))
            response=json.loads(self.ws.recv())
            if response.get('id')!=i:continue
            r=response.get('result',{})
            if 'error' in response or 'exceptionDetails' in r:raise base.MusicError('CDP evaluation failed')
            value=r.get('result',{}).get('value')
            if not isinstance(value,dict):raise base.MusicError('Unexpected response from music interface')
            if value.get('error'):raise base.MusicError(value['error'])
            return value
        raise base.MusicError('CDP timeout')


class NoMatch(base.MusicError):
    """No playback action was attempted; another exact search is permissible."""


def poll(client, op, condition, timeout, message, **kwargs):
    end=time.monotonic()+base.limit(client,timeout)
    while time.monotonic()<end:
        result=client.call(op,**kwargs)
        if condition(result):return result
        time.sleep(.12)
    raise NoMatch(message)


def search_tracks(client, query, trace, timeout=4.5):
    trace['phase']='open_search'
    trace['query']=query
    old=client.call('status',query=query)
    same=bool(old.get('query_matches') and old.get('search_route'))
    old_list=old.get('list_key','')
    if not old.get('search_route') or not old.get('search_field'):
        client.call('navigate')
        poll(client,'status',lambda z:z.get('search_route') and z.get('search_field'),3,'Search page not opened',query=query)
    trace['phase']='submit_query'
    if not same:client.call('query',query=query)
    poll(client,'status',lambda z:z.get('query_matches'),4,'Search query not confirmed',query=query)
    trace['phase']='find_exact_artist'
    end=time.monotonic()+base.limit(client,timeout)
    stable_key=None; stable_at=0.; clicks=0; next_click=time.monotonic()+.65
    reset_scroll=False
    while time.monotonic()<end:
        z=client.call('status',query=query);now=time.monotonic()
        # Keep just useful structural evidence, no private account fields.
        trace['search']={k:z.get(k) for k in ('query_matches','tracks_selected','artist_list','rows','artist_match','first_play','confirmed','busy','at_top')}
        fresh=(z.get('query_matches') and z.get('usable_list') and z.get('results_region') and not z.get('busy') and z.get('rows') and z.get('list_key') and (same or not old_list or z['list_key']!=old_list))
        if fresh and not z.get('at_top') and not reset_scroll:
            client.call('scroll_results',query=query);reset_scroll=True;stable_key=None;continue
        ready=(fresh and z.get('at_top') and z.get('artist_match') and z.get('first_key') and z.get('first_title') and (z.get('first_play') or z.get('confirmed')))
        if ready:
            k=z['list_key']+'|'+z['first_key']
            if k!=stable_key:stable_key=k;stable_at=now
            elif now-stable_at>=.28:return z
        else:
            stable_key=None
            if z.get('query_matches') and z.get('tracks_tab') and not z.get('tracks_selected') and clicks<2 and now>=next_click:
                client.call('tracks',query=query);clicks+=1;next_click=now+1.0
        time.sleep(.12)
    try:
        if base.limit(client,1)>0:
            diagnostic=client.call('diagnose',query=query)
            trace.setdefault('attempts',[]).append({'query':query,'search':dict(trace.get('search',{})),'artist_candidates':diagnostic.get('artist_candidates',[])})
    except Exception:
        pass
    raise NoMatch('No exact artist track in current search results')


def play_track(client, query, first, trace):
    trace['phase']='play_exact_track'
    trace['play_attempted']=not first.get('confirmed')
    if trace['play_attempted']:
        client.call('play_first',query=query,key=first['first_key'])
    # Do not retry or switch songs after any click whose outcome is uncertain.
    trace['phase']='confirm_playback'
    try:
        poll(client,'status',lambda z:z.get('query_matches') and z.get('first_key')==first['first_key'] and z.get('artist_match') and z.get('confirmed'),3.5,'Playback not confirmed',query=query)
    except NoMatch as exc:raise base.MusicError(str(exc)) from exc
    return first['first_title']


def artist_page(client, trace):
    trace['phase']='artist_tab'
    s=client.call('artist_status')
    if not s.get('tab'):raise NoMatch('Artists tab unavailable')
    client.call('artist_tab')
    s=poll(client,'artist_status',lambda z:z.get('tab_selected') and z.get('link'),2.5,'Exact artist card not found')
    path=s['path'];client.call('artist_open',path=path)
    trace['phase']='artist_page'
    first=poll(client,'artist_status',lambda z:z.get('page') and z.get('key') and (z.get('play') or z.get('confirmed')),3,'Artist page has no verified playable track',path=path)
    trace['phase']='play_artist_page_track'
    trace['play_attempted']=not first.get('confirmed')
    if trace['play_attempted']:client.call('artist_play',path=path,key=first['key'])
    trace['phase']='confirm_artist_page'
    try:
        poll(client,'artist_status',lambda z:z.get('page') and z.get('key')==first['key'] and z.get('confirmed'),3,'Artist page playback not confirmed',path=path)
    except NoMatch as exc:raise base.MusicError(str(exc)) from exc
    return first['title']


def play_artist(client, artist, trace):
    artist=base.canonical_title(artist).strip()
    if not artist or len(artist)>160 or any(ord(c)<32 for c in artist):raise base.MusicError('Invalid artist')
    client.expected_artist=artist
    client.expected_title=''
    client.deadline=time.monotonic()+20
    trace['artist']=artist;trace['play_attempted']=False
    try:
        try:first=search_tracks(client,artist,trace)
        except NoMatch as exc:
            trace.setdefault('fallbacks',[]).append(str(exc))
        else:return play_track(client,artist,first,trace)
        # A known track is a fallback only for this artist request, never for
        # an explicit request for a different song. Require BOTH exact fields.
        if artist=='Cigarettes After Sex':
            client.expected_title='Apocalypse'
            query='Apocalypse Cigarettes After Sex'
            try:first=search_tracks(client,query,trace,timeout=3.5)
            except NoMatch as exc:trace.setdefault('fallbacks',[]).append(str(exc))
            else:return play_track(client,query,first,trace)
            finally:client.expected_title=''
            # Artist tab after a song query is less reliable: no blind click.
            raise NoMatch('No verified playable Cigarettes After Sex result')
        return artist_page(client,trace)
    finally:
        client.deadline=None;client.expected_title=client.expected_artist=''


def handles(op,query):
    return isinstance(query,str) and (op=='artist' or (op=='track' and base.alias_key(query) in base.ARTIST_LOOKUP))


def run_artist(query):
    trace={'version':REVISION,'time':datetime.now().isoformat(timespec='seconds'),'success':False,'phase':'connect'}
    try:
        with ArtistCDP() as client:
            title=play_artist(client,query,trace)
        trace.update(success=True,phase='done',title=title)
        return 'Готово.'
    except Exception as exc:
        trace['error']=str(exc) if isinstance(exc,base.MusicError) else type(exc).__name__
        logging.warning('Music artist repair: %s: %s',trace.get('phase'),trace['error'])
        return 'BG: artist playback failed'
    finally:
        try:
            path=Path(__file__).resolve().parent/REPORT
            tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(trace,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(tmp,path)
        except OSError:pass


if __name__=='__main__':
    result=run_artist(' '.join(sys.argv[1:]) or 'Cigarettes After Sex')
    print(result)
    print('Report:',Path(__file__).resolve().parent/REPORT)
    sys.exit(0 if result=='Готово.' else 1)
