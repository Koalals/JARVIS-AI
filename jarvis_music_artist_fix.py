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

REVISION = '9.6.3-phonetic'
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
  const artistList = !!(arg?.artist || arg?.title) && !!trackRegion && !!region && !!field && routeSearch;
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
    raise NoMatch('No exact requested track or artist in current search results')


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
    return isinstance(query,str) and op=='artist'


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



# A local user-specific alias, not a claim about the actual song's title.
# The previous playlist export contains Cigarettes out the Window by TV Girl.
CAS = 'Cigarettes After Sex'
TV = 'TV Girl'
WINDOW = 'Cigarettes out the Window'
CAS_KEYS = {base.alias_key(v) for v in (CAS, *base.ARTIST_ALIASES[CAS],
    'сигарет автора секс', 'сигаретс автора секс', 'сигарет автор секс',
    'сигарет афтора секс', 'сигарет афта секс', 'сигаретс афта секс',
    'сигарет афтер сэкс', 'сигарет афтер секс', 'сигареты афтер секс')}
TV_KEYS = {base.alias_key(v) for v in (TV, *base.ARTIST_ALIASES[TV])}
WINDOW_KEYS = {base.alias_key(v) for v in (WINDOW, 'сигаретс аут зе виндоу',
    'сигаретс аут оф зе виндоу', 'сигаретс аут зэ виндоу', 'сигарет аут зе виндоу')}


AC = 'AC/DC'
HIGHWAY = 'Highway to Hell'
AC_KEYS = {base.alias_key(v) for v in (AC, *base.ARTIST_ALIASES[AC],
    'иси диси','и си ди си','иси ди си','и си диси','исидиси',
    'айси диси','ай си ди си','ай си диси','аиси диси','эс эй ди си',
    'эйсиди си','э й си ди си','эй сиди си','эйси диси')}
# Exact pronunciation variants for the requested track, with either word order.
HIGHWAY_KEYS = {base.alias_key(v) for v in (HIGHWAY, *(
    h+' '+to+' '+hell for h in ('хайвэй','хайвей','хай вэй','хай вей','хайуэй','хайуей','хай уэй','хэйвэй','хайвэйй')
    for to in ('ту','то','тэ','та','т') for hell in ('хэл','хел','хэлл','хелл','хил','хилл')))}
ARTIST_KEYS = dict(base.ARTIST_LOOKUP)
ARTIST_KEYS.update({k:AC for k in AC_KEYS})


def personal_pair(query):
    """Return title+artist for this user's exact aliases; do not fuzzy-match other names."""
    k=base.alias_key(query)
    k=re.sub(r'\b(?:исполнителя|исполнитель|группы|группа|артиста|artist|by)\b',' ',k)
    k=' '.join(k.split())
    if any((k.startswith(a+' ') and k[len(a)+1:] in HIGHWAY_KEYS) or (k.endswith(' '+a) and k[:-len(a)-1] in HIGHWAY_KEYS) for a in AC_KEYS):
        # The playlist may contain a cover, but the user explicitly asked for AC/DC.
        return HIGHWAY,AC
    # A bare phonetic title is a song, not an artist. The known original is the
    # user's intended default for this specific pronunciation; preserve existing
    # local-index behavior for a literal Latin title without an artist.
    if k in HIGHWAY_KEYS and re.search(r'[а-яё]',k,re.I):
        return HIGHWAY,AC
    if k in WINDOW_KEYS or any(k in (f'{a} {b}',f'{b} {a}') for a in WINDOW_KEYS for b in TV_KEYS):
        return WINDOW,TV
    if k in CAS_KEYS or any(k in (f'{a} {b}',f'{b} {a}') for a in CAS_KEYS for b in TV_KEYS):
        # If a future local export contains the literal same-title TV Girl track,
        # respect it rather than using the personal alias to the known song.
        found=base.playlist_lookup(CAS+' '+TV,fuzzy=False)
        if found and found[0]=='track' and base.alias_key(found[1])==base.alias_key(CAS) and any(base.alias_key(a) in TV_KEYS for a in found[2]):
            return found[1],TV
        return WINDOW,TV
    return None


def track_query(title,artist=''):
    return json.dumps([title,artist],ensure_ascii=False,separators=(',',':'))


def split_known_artist(query):
    # A named artist on either side of the title is a constraint, not a
    # request to play that artist's arbitrary track. Prefer longer aliases.
    words=query.split()
    matches=[]
    for i in range(1,len(words)):
        for maybe_artist,maybe_title in ((' '.join(words[:i]),' '.join(words[i:])),(' '.join(words[i:]),' '.join(words[:i]))):
            a=ARTIST_KEYS.get(base.alias_key(maybe_artist))
            if not a:continue
            t=re.sub(r'^(?:исполнителя|исполнитель|группы|группа|артиста|artist|by)\s+|\s+(?:исполнителя|исполнитель|группы|группа|артиста|artist|by)$','',maybe_title,flags=re.I).strip(' -–—:«»"')
            if t:matches.append((len(maybe_artist),t,a))
    if not matches:return None
    longest=max(x[0] for x in matches)
    unique={(t,a) for n,t,a in matches if n==longest}
    if len(unique)!=1:return None
    title,artist=next(iter(unique))
    canonical=base.canonical_title(title)
    if base.alias_key(title) in HIGHWAY_KEYS:
        canonical=HIGHWAY
    # Resolve an explicitly named performer BEFORE considering the playlist.
    # Match only records for that performer, even if the index contains a cover.
    # A literal Latin title must not be replaced via fuzzy matching.
    is_cyrillic=bool(re.search(r'[а-яё]',title,re.I))
    for candidate in dict.fromkeys((canonical+' '+artist,title+' '+artist)):
        found=base.playlist_lookup(candidate,fuzzy=is_cyrillic and canonical==title)
        if found and found[0]=='track' and any(base.alias_key(n)==base.alias_key(artist) for n in found[2]):
            if is_cyrillic or base.alias_key(found[1])==base.alias_key(canonical):
                return found[1],artist
    return canonical,artist


def route_request(raw):
    """Override only explicit music/title collisions and the personal alias."""
    if not isinstance(raw,str):return None
    text=re.sub(r'^(?:эй[ ,]+)?(?:дж[ае]р\s*в[ие][сз]|jarvis)[\s,.!?:;–—-]*','',raw.strip(),flags=re.I)
    text=re.sub(r'^(?:пожалуйста|будь добр)[\s,]+','',text,flags=re.I)
    text=re.sub(r'[\s,]+пожалуйста[.!?]*$','',text,flags=re.I)
    text=' '.join(text.rstrip(' !?.,').split())
    text=re.sub(r'\s+(?:в|из|на)\s+яндекс\s+музык(?:е|и|у|а)$','',text,flags=re.I)
    m=re.fullmatch(r'(?:включи|запусти|поставь|сыграй|играй|воспроизведи|найди)\s+(?:мне\s+)?(.+)',text,re.I)
    if not m:return None
    query=m[1].strip(' «»"')
    artist_request=re.fullmatch(r'(?:исполнителя|группу|артиста)\s+(.+)',query,re.I)
    if artist_request:
        if base.alias_key(artist_request[1]) in CAS_KEYS:return 'artist',CAS
        if base.alias_key(artist_request[1]) in AC_KEYS:return 'artist',AC
        return None
    explicit=re.fullmatch(r'(?:английск(?:ий|ую)\s+)?(?:трек|песню|песня|композицию)\s+(.+)',query,re.I)
    if explicit:query=explicit[1].strip(' «»"')
    # A search-only command must not start playback. Leave it to the original route.
    if text.casefold().startswith('найди '):return None
    pair=personal_pair(query)
    if pair:return 'track_exact',track_query(*pair)
    key=base.alias_key(query)
    if not explicit and key in AC_KEYS:return 'artist',AC
    if explicit:
        pair=split_known_artist(query)
        if pair:return 'track_exact',track_query(*pair)
    if explicit or key in ARTIST_KEYS:
        # Prefer a title in the local index over an identically named artist.
        found=base.playlist_lookup(query,fuzzy=False)
        if found is False:return 'track_ambiguous',''
        if found and found[0]=='track':
            return 'track_exact',track_query(found[1],found[2][0] if found[2] else '')
        if explicit:
            # For a Russian phonetic spelling, retain the existing conservative
            # vocabulary matcher, but never reinterpret a title as an artist.
            canonical=base.canonical_title(query)
            if not found and canonical==query and re.search(r'[а-яё]',query,re.I):
                matched=base.playlist_lookup(query,fuzzy=True)
                if matched is False:return 'track_ambiguous',''
                if matched and matched[0]=='track':
                    return 'track_exact',track_query(matched[1],matched[2][0] if matched[2] else '')
            return 'track_exact',track_query(canonical)
    return None


def play_exact(client,title,artist,trace):
    if not title or len(title)>160 or len(artist)>160 or any(ord(c)<32 for c in title+artist):
        raise base.MusicError('Invalid exact track request')
    client.expected_title=title
    client.expected_artist=artist
    client.deadline=time.monotonic()+17
    trace.update(title_requested=title,artist=artist,play_attempted=False)
    queries=list(dict.fromkeys([title+' '+artist if artist else title,title]))
    try:
        for query in queries:
            if len(query)>160:continue
            try:first=search_tracks(client,query,trace,timeout=4.5)
            except NoMatch as exc:
                trace.setdefault('fallbacks',[]).append(str(exc))
                continue
            # Expected title and performer are never cleared during retries.
            return play_track(client,query,first,trace)
        raise NoMatch('Requested song not found; no other song was started')
    finally:client.deadline=None;client.expected_title=client.expected_artist=''


def run_exact(encoded):
    trace={'version':REVISION,'time':datetime.now().isoformat(timespec='seconds'),'success':False,'phase':'connect'}
    try:
        pair=json.loads(encoded)
        if not isinstance(pair,list) or len(pair)!=2 or not all(isinstance(x,str) for x in pair):raise base.MusicError('Invalid exact track request')
        with ArtistCDP() as client:
            title=play_exact(client,*pair,trace)
        trace.update(success=True,phase='done',title=title)
        return 'Готово.'
    except Exception as exc:
        trace['error']=str(exc) if isinstance(exc,base.MusicError) else type(exc).__name__
        logging.warning('Music title repair: %s: %s',trace.get('phase'),trace['error'])
        return 'BG: exact track playback failed'
    finally:
        try:
            path=Path(__file__).resolve().parent/REPORT
            tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(trace,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(tmp,path)
        except OSError:pass

if __name__=='__main__':
    request=' '.join(sys.argv[1:]) or 'включи трек хайвэй то хэл иси диси'
    selected=route_request(request)
    result=(run_exact(selected[1]) if selected[0]=='track_exact' else run_artist(selected[1])) if selected and selected[0] in ('track_exact','artist') else 'BG: unrecognized or ambiguous test command'
    print(result)
    print('Report:',Path(__file__).resolve().parent/REPORT)
    sys.exit(0 if result=='Готово.' else 1)
