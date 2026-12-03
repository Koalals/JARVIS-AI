"""Read Dota UI images. Coordinates are always derived from the current image."""
from __future__ import annotations
import asyncio
from dataclasses import dataclass
import re
import statistics
from PIL import Image, ImageChops, ImageStat, ImageOps
from pathlib import Path
from functools import lru_cache


def normalized(text):
    return re.sub(r'[^\w]+', ' ', text.lower().replace('ё', 'е')).strip()


@dataclass(frozen=True)
class Label:
    text: str
    x: float
    y: float
    width: float
    height: float

    @property
    def center(self):
        return (round(self.x + self.width / 2), round(self.y + self.height / 2))


def recognize(image):
    import pythoncom
    pythoncom.CoInitialize()
    try:
        return asyncio.run(_recognize(image))
    finally:
        pythoncom.CoUninitialize()


async def _recognize(image):
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.globalization import Language
    from winrt.windows.graphics.imaging import SoftwareBitmap, BitmapPixelFormat, BitmapAlphaMode
    from winrt.windows.storage.streams import DataWriter
    image = image.convert('RGBA')
    factor = min(1.0, OcrEngine.max_image_dimension / max(image.size))
    if factor < 1:
        image = image.resize((round(image.width*factor), round(image.height*factor)))
    writer = DataWriter()
    writer.write_bytes(image.tobytes('raw', 'BGRA'))
    bitmap = SoftwareBitmap(BitmapPixelFormat.BGRA8, image.width, image.height, BitmapAlphaMode.IGNORE)
    bitmap.copy_from_buffer(writer.detach_buffer())
    output = []
    for language in ('ru-RU', 'en-US'):
        engine = OcrEngine.try_create_from_language(Language(language))
        if engine is None:
            continue
        result = await engine.recognize_async(bitmap)
        for line in result.lines:
            words = list(line.words)
            if not words:
                continue
            rects = [word.bounding_rect for word in words]
            left, top = min(r.x for r in rects), min(r.y for r in rects)
            right, bottom = max(r.x+r.width for r in rects), max(r.y+r.height for r in rects)
            output.append(Label(line.text, left/factor, top/factor, (right-left)/factor, (bottom-top)/factor))
            output.extend(Label(word.text, word.bounding_rect.x/factor, word.bounding_rect.y/factor,
                                word.bounding_rect.width/factor, word.bounding_rect.height/factor) for word in words)
    return output


def find_label(labels, variants, region=None, size=None):
    expected = {normalized(value) for value in variants}
    matches = [label for label in labels if normalized(label.text) in expected]
    if region and size:
        w, h = size
        matches = [l for l in matches if region[0]*w <= l.center[0] <= region[2]*w and region[1]*h <= l.center[1] <= region[3]*h]
    unique = []
    for candidate in sorted(matches, key=lambda value:value.width*value.height, reverse=True):
        def same_region(other):
            overlap_x=max(0,min(candidate.x+candidate.width,other.x+other.width)-max(candidate.x,other.x))
            overlap_y=max(0,min(candidate.y+candidate.height,other.y+other.height)-max(candidate.y,other.y))
            return overlap_x*overlap_y >= .6*min(candidate.width*candidate.height,other.width*other.height)
        if not any(same_region(other) or (abs(candidate.center[0]-other.center[0]) < 12 and abs(candidate.center[1]-other.center[1]) < 12) for other in unique):
            unique.append(candidate)
    return unique[0] if len(unique) == 1 else None


# Search is a specific action, not the generic Play or Cancel button. Keep
# the original lower-right region and accept only explicit start phrases.
SEARCH_REGION = (.45, .5, 1, 1)
_SEARCH_PHRASES = (
    'найти игру', 'найти матч', 'начать поиск', 'начать поиск игры',
    'начать поиск матча', 'искать игру', 'искать матч',
    'find match', 'find game', 'search for match', 'start matchmaking',
)
_HOMOGLYPHS = str.maketrans('aceopxykmtbh', 'асеорхукмтвн')


def _search_text(text):
    text = normalized(text)
    if re.search(r'[а-я]', text):
        text = text.translate(_HOMOGLYPHS)
    return text


def _one_edit(a, b):
    if abs(len(a)-len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x,y in zip(a,b)) == 1
    if len(a) > len(b):
        a,b = b,a
    i = next((i for i,(x,y) in enumerate(zip(a,b)) if x != y), len(a))
    return a[i:] == b[i+1:]


def search_button(labels, size):
    """Return (Label, exact) only for one distinct plausible action.

    Minor OCR corruption is allowed, but the caller must confirm a fuzzy
    candidate on a second independent screenshot. Multiple separate matches
    are deliberately treated as ambiguous, even if one is exact.
    """
    w,h = size
    candidates = []
    for label in labels:
        x,y = label.center
        if not (SEARCH_REGION[0]*w <= x <= w and SEARCH_REGION[1]*h <= y <= h):
            continue
        text = _search_text(label.text)
        compact = text.replace(' ', '')
        exact = any(compact == phrase.replace(' ', '') for phrase in _SEARCH_PHRASES)
        fuzzy = not exact and any(
            len(compact) >= 7 and len(phrase.replace(' ', '')) >= 8
            and bool(set(text.split()) & set(phrase.split()))
            and _one_edit(compact, phrase.replace(' ', ''))
            for phrase in _SEARCH_PHRASES)
        if exact or fuzzy:
            candidates.append((label, exact))
    groups = []
    for label,exact in sorted(candidates, key=lambda a: (a[1], a[0].width*a[0].height), reverse=True):
        def same(other):
            ox = max(0, min(label.x+label.width,other.x+other.width)-max(label.x,other.x))
            oy = max(0, min(label.y+label.height,other.y+other.height)-max(label.y,other.y))
            area = min(label.width*label.height,other.width*other.height)
            return (area > 0 and ox*oy >= .6*area) or (abs(label.center[0]-other.center[0]) < 12 and abs(label.center[1]-other.center[1]) < 12)
        if not any(same(other) for other,_ in groups):
            groups.append((label,exact))
    return groups[0] if len(groups) == 1 else None


def recognize_search_region(image, high_contrast=False):
    """Independent OCR pass of the action area; map all boxes back to the full frame."""
    w,h = image.size
    left, top = int(w*SEARCH_REGION[0]), int(h*SEARCH_REGION[1])
    crop = image.crop((left,top,w,h)).convert('RGB')
    factor = min(2.0, 2200/max(crop.size))
    target = (max(1, round(crop.width*factor)), max(1, round(crop.height*factor)))
    sx, sy = target[0]/crop.width, target[1]/crop.height
    if high_contrast:
        crop = ImageOps.autocontrast(crop.convert('L'), cutoff=1).convert('RGB')
    enlarged = crop.resize(target, Image.Resampling.BICUBIC)
    return [Label(l.text, left+l.x/sx, top+l.y/sy, l.width/sx, l.height/sy)
            for l in recognize(enlarged)]


@lru_cache(maxsize=1)
def checkbox_templates():
    root = Path(__file__).resolve().parent / 'dota'
    with Image.open(root / 'role_checkbox_off.png') as off, Image.open(root / 'role_checkbox_on.png') as on:
        return off.convert('L'), on.convert('L')


def locate_checkbox(gray, x, y, scale):
    """Find a real square control near a label-derived point; never click a guessed coordinate."""
    templates = checkbox_templates()
    r = max(4, round(9*scale))
    best = None
    for cy in range(round(y-6*scale), round(y+6*scale)+1):
        for cx in range(round(x-10*scale), round(x+10*scale)+1):
            if cx-r < 0 or cy-r < 0 or cx+r >= gray.width or cy+r >= gray.height:
                continue
            patch = gray.crop((cx-r,cy-r,cx+r+1,cy+r+1)).resize((19,19), Image.Resampling.BILINEAR)
            scores = [ImageStat.Stat(ImageChops.difference(patch, ref)).mean[0] for ref in templates]
            state = scores[1] < scores[0]
            score = min(scores)
            # Require both a matching square border and an unambiguous interior.
            if score > 29 or abs(scores[0]-scores[1]) < 22:
                continue
            edges = [(4,0,15,2),(4,17,15,19),(0,4,2,15),(17,4,19,15)]
            if not state and any(ImageStat.Stat(patch.crop(edge)).mean[0] < 35 for edge in edges):
                continue
            center = ImageStat.Stat(patch.crop((6,6,13,13))).median[0]
            if (state and (center < 145 or sum(ImageStat.Stat(patch.crop(edge)).mean[0] < 80 for edge in edges) < 3)) or (not state and center > 42):
                continue
            candidate = (score, abs(cx-x)+abs(cy-y), cx, cy, state)
            if best is None or candidate < best:
                best = candidate
    if best is None:
        return None
    return {'center': (best[2],best[3]), 'selected': best[4]}


def _role_panel_by_text(image, labels):
    # Anchor to the actual ranked heading, rather than a fixed percentage of the screen.
    heading = find_label(labels, ['РЕЙТИНГОВАЯ ИГРА', 'RANKED MATCH', 'RANKED'])
    if not heading:
        return None
    w,h = image.size
    x0 = max(0,heading.x-heading.width*.12)
    x1 = min(w,heading.x+heading.width*1.65)
    region = (x0/w, (heading.y+heading.height)/h, x1/w, min(1,(heading.y+heading.height+h*.65)/h))
    title = find_label(labels, ['ВЫБЕРИТЕ РОЛЬ', 'ВЫБЕРИТЕ РОЛИ', 'SELECT ROLE', 'SELECT ROLES', 'CHOOSE YOUR ROLES'], region, image.size)
    off = find_label(labels, ['Сложная', 'Сложная линия', 'Off Lane', 'Offlane'], region, image.size)
    mid = find_label(labels, ['Центр', 'Центральная', 'Mid Lane', 'Midlane'], region, image.size)
    carry = find_label(labels, ['Лёгкая', 'Лёгкая линия', 'Safe Lane', 'Safelane'], region, image.size)
    if not all((title, off, mid, carry)):
        return None
    step = (carry.center[1]-off.center[1])/2
    scale = step/24
    if not .5 <= scale <= 3 or abs(mid.center[1]-(off.center[1]+carry.center[1])/2) > 4*scale:
        return None
    if max(off.x,mid.x,carry.x)-min(off.x,mid.x,carry.x) > 8*scale:
        return None
    row1 = carry.center[1]
    row5 = row1-4*step
    auto_y = row5-39*scale
    if not title.center[1] < auto_y < row5:
        return None
    # Verify the support labels in their expected rows, not elsewhere in the party list.
    for cy, names in [(row5, ['Полная поддержка','Hard Support']), (row5+step,['Поддержка','Soft Support','Support'])]:
        rr=(x0/w,max(0,(cy-step*.43)/h),x1/w,min(1,(cy+step*.43)/h))
        if not find_label(labels,names,rr,image.size):
            return None
    x = statistics.median((off.x, mid.x, carry.x))-43*scale
    gray = image.convert('L')
    roles = {role: locate_checkbox(gray,x,row1-(role-1)*step,scale) for role in range(1,6)}
    automatic = locate_checkbox(gray,x,auto_y,scale)
    states = list(roles.values())+[automatic]
    if not all(states):
        return None
    xs = [state['center'][0] for state in states]
    if max(xs)-min(xs)>4*scale:
        return None
    return {'roles':roles,'automatic':automatic}



_ROLE_WORDS = {
    5: ('полная поддержка', 'hard support'),
    4: ('поддержка', 'soft support', 'support'),
    3: ('сложная', 'off lane', 'offlane'),
    2: ('центр', 'центральная', 'mid lane', 'midlane'),
    1: ('легкая', 'safe lane', 'safelane'),
}


def _role_word_matches(text, role):
    text = normalized(text)
    if role == 4 and any(word in text for word in ('полная', 'hard')):
        return False
    return any(re.search(r'(?<!\w)' + re.escape(word) + r'(?!\w)', text)
               for word in _ROLE_WORDS[role])


def _role_panel_by_shape(image, labels):
    """Find the actual six square controls as a column, independent of exact OCR boxes.

    Require ranked/menu title evidence, at least two different role text anchors,
    six distinguishable checkbox patches, and a single plausible column.
    No inferred or unverified control coordinates are returned.
    """
    import cv2
    import numpy as np
    title = find_label(labels, ['ВЫБЕРИТЕ РОЛЬ', 'ВЫБЕРИТЕ РОЛИ', 'SELECT ROLE',
                                'SELECT ROLES', 'CHOOSE YOUR ROLES'])
    heading = find_label(labels, ['РЕЙТИНГОВАЯ ИГРА', 'RANKED MATCH', 'RANKED'])
    if not title:
        return None
    ranked_heading = bool(heading and heading.center[1] < title.center[1] and
                          abs(heading.x-title.x) <= max(heading.width*.45, title.height*3))
    tokens = [l for l in labels if re.search(r'жетон\w* ролевого поиска|role queue tokens', normalized(l.text))
              and abs(l.x-title.x) <= title.height*3 and l.center[1] > title.center[1]]
    if not ranked_heading and not tokens:
        return None
    # Restrict matching to the checkbox column beside the role title. The
    # scale is estimated independently from every actual checkbox template.
    w, h = image.size
    unit = max(6, title.height)
    left = max(0, int(title.x - 3*unit))
    right = min(w, int(title.x + 5*unit))
    top = max(0, int(title.y + title.height))
    bottom = min(h, int(title.center[1] + 23*unit))
    gray = np.asarray(image.convert('L'))[top:bottom, left:right]
    if min(gray.shape) < 10:
        return None
    templates = [np.asarray(ref) for ref in checkbox_templates()]
    solutions = []
    # The checkbox size can differ from nominal OCR text height; try a range
    # and keep only geometrically consistent complete rows.
    for size in range(max(9, int(unit*.52)), min(60, int(unit*2.35), *gray.shape)+1):
        if size < 9:
            continue
        candidates = []
        for selected, ref in enumerate(templates):
            template = cv2.resize(ref, (size,size), interpolation=cv2.INTER_LINEAR)
            corr = cv2.matchTemplate(gray, template, cv2.TM_CCOEFF_NORMED)
            peaks = (corr >= .76) & (corr >= cv2.dilate(corr, np.ones((5,5), np.uint8)) - 1e-6)
            ys, xs = np.where(peaks)
            ranked = sorted(zip(ys,xs), key=lambda pt: float(corr[pt]), reverse=True)[:45]
            for yy, xx in ranked:
                patch = gray[yy:yy+size, xx:xx+size]
                core = patch[int(size*.32):max(int(size*.32)+1,int(size*.68)),
                             int(size*.32):max(int(size*.32)+1,int(size*.68))]
                center = float(np.median(core))
                mae = float(np.abs(patch.astype(np.float32)-template).mean())
                if mae > 34 or (selected and center < 120) or (not selected and center > 65):
                    continue
                score = float(corr[yy,xx]) - mae/160
                candidates.append((left+xx+size/2-.5, top+yy+size/2-.5, bool(selected), score))
        if len(candidates) < 6:
            continue
        # Deduplicate nearby maxima from the same scale.
        points = []
        for c in sorted(candidates, key=lambda a: a[3], reverse=True):
            if not any(abs(c[0]-d[0]) < size*.35 and abs(c[1]-d[1]) < size*.35 for d in points):
                points.append(c)
        for first in points:
            # first = position 5, followed by 4,3,2,1. The separate automatic
            # checkbox is slightly farther above position 5 than one row.
            if not title.center[1]+size*2.7 < first[1] < title.center[1]+size*5.4:
                continue
            for last in points:
                step = (last[1]-first[1])/4
                if not size*1.08 <= step <= size*1.48 or abs(first[0]-last[0]) > size*.24:
                    continue
                def near(y, tol):
                    matches = [c for c in points if abs(c[0]-first[0]) <= size*.24 and abs(c[1]-y) <= tol]
                    return max(matches, key=lambda c: c[3], default=None)
                middle = [near(first[1]+i*step, size*.24) for i in (1,2,3)]
                auto = near(first[1]-step*39/24, size*.36)
                if not auto or not all(middle):
                    continue
                rows = [first, *middle, last]
                if len({(c[0],c[1]) for c in [auto,*rows]}) != 6:
                    continue
                # Validate position order from whichever role names OCR can read.
                anchors = 0
                inconsistent = False
                for role, row in zip(range(5,0,-1), rows):
                    adjacent = [l for l in labels if row[0]+size*.85 <= l.x <= row[0]+size*5.0
                                and abs(l.center[1]-row[1]) <= step*.43]
                    matched = {r for r in range(1,6) if any(_role_word_matches(l.text,r) for l in adjacent)}
                    # The word "support" can appear alone in a hard support OCR line.
                    if 5 in matched:
                        matched.discard(4)
                    if role in matched:
                        anchors += 1
                    elif matched and not (role == 5 and matched == {4}):
                        inconsistent = True
                if anchors < 2 or inconsistent:
                    continue
                if not ranked_heading and not any(step*.8 < token.center[1]-last[1] < step*4 for token in tokens):
                    continue
                score = sum(c[3] for c in [auto,*rows])/6 + anchors*.015
                solutions.append((score, auto, rows, size))
    if not solutions:
        return None
    solutions.sort(key=lambda s: s[0], reverse=True)
    _, auto, rows, size = solutions[0]
    for score2, auto2, rows2, size2 in solutions[1:]:
        if solutions[0][0]-score2 > .065:
            break
        if any(abs(a[0]-b[0]) > size*.4 or abs(a[1]-b[1]) > size*.4 or a[2] != b[2]
               for a,b in zip([auto,*rows],[auto2,*rows2])):
            return None
    def state(c):
        return {'center':(round(c[0]),round(c[1])), 'selected':c[2]}
    return {'roles':{role:state(c) for role,c in zip(range(5,0,-1),rows)},
            'automatic':state(auto)}


def role_panel(image, labels):
    """Read roles with the strict text path or the verified visual fallback."""
    return _role_panel_by_text(image, labels) or _role_panel_by_shape(image, labels)

def role_selection_notice(labels):
    """Recognize Dota's ranked-role restrictions from the current screen."""
    text = ' '.join(normalized(label.text) for label in labels)
    has_tokens = 'жетон' in text or 'token' in text
    exhausted = 'законч' in text or 'out of' in text
    blocked = 'нельзя искать игру' in text or 'cannot find a match' in text
    # The role panel always contains the generic hint “если нет жетонов,
    # выбирайте все роли”.  Require the separate exhausted/blocked notice so
    # that this hint does not reject valid role selections.
    if has_tokens and (
        (exhausted and ('все роли' in text or 'выберите все роли' in text))
        or (blocked and 'все роли' in text)
    ):
        return 'В Dota закончились жетоны. Для поиска нужно выбрать все роли.'
    if 'игроки не готовы' in text or 'проверка завершена' in text and 'не готовы' in text:
        return 'Dota не запускает поиск: в группе есть неготовые игроки. Нажмите «Готов» в лобби.'
    if 'выберите роль' in text and 'рейтинговая игра' in text:
        return None
    return None


def accept_button(image, labels):
    heading = find_label(labels, ['ИГРА НАЙДЕНА', 'MATCH FOUND', 'ВАША ИГРА ГОТОВА', 'YOUR GAME IS READY'])
    button = find_label(labels, ['ПРИНЯТЬ ИГРУ', 'ПРИНЯТЬ', 'ACCEPT MATCH', 'ACCEPT'], (.15,.15,.85,.9), image.size)
    return button if heading and button else None


def portrait_location(image, portrait):
    import cv2
    import numpy as np
    screen = cv2.cvtColor(np.array(image.convert('RGB')), cv2.COLOR_RGB2GRAY)
    source = cv2.cvtColor(np.array(portrait.convert('RGB')), cv2.COLOR_RGB2GRAY)
    best = None
    for width in range(42, min(200, image.width//5), 3):
        height = round(width*source.shape[0]/source.shape[1])
        template = cv2.resize(source, (width, height), interpolation=cv2.INTER_AREA)
        _, score, _, location = cv2.minMaxLoc(cv2.matchTemplate(screen, template, cv2.TM_CCOEFF_NORMED))
        if best is None or score > best[0]:
            best = (score, (location[0]+width//2, location[1]+height//2))
    return best[1] if best is not None and best[0] >= .92 else None
