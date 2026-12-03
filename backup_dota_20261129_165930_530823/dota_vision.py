"""Read Dota UI images. Coordinates are always derived from the current image."""
from __future__ import annotations
import asyncio
from dataclasses import dataclass
import re
import statistics
from PIL import Image, ImageChops, ImageStat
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


def role_panel(image, labels):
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
