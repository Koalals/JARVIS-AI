"""Offline verification. OCR labels are simulated; no live game is accessed."""
import json
from pathlib import Path
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import patch
from PIL import Image
from command_router import resolve_command
from dota_vision import Label, role_panel, checkbox_templates

# The Windows adapter is replaced only for the offline tests.
class DotaError(RuntimeError):
    pass
with patch.dict(sys.modules, {'dota_desktop':types.SimpleNamespace(DotaDesktop=object,DotaError=DotaError)}):
    from dota_control import DotaController

LABELS=[Label('Рейтинговая игра',146,107,222,16),Label('Выберите роль',141,213,167,15),
        Label('Полная поддержка',192,287,145,15),Label('Поддержка',192,311,90,15),
        Label('Сложная',192,335,66,15),Label('Центр',192,359,54,15),Label('Лёгкая',192,383,60,15)]
ROWS={1:391,2:367,3:343,4:319,5:295,'auto':256}
BUTTON=Label('Найти игру',650,700,110,20)

def make_image(selected,auto=False,scale=1):
    im=Image.new('RGB',(800,800),(44,48,50))
    off,on=checkbox_templates()
    for key,y in ROWS.items():
        im.paste(on if (auto if key=='auto' else key in selected) else off,(140,y-9))
    if scale!=1:
        im=im.resize((round(im.width*scale),round(im.height*scale)),Image.Resampling.BILINEAR)
    return im

class RouterTests(unittest.TestCase):
    def test_all_positions(self):
        for n,word in enumerate(('один','два','три','четыре','пять'),1):
            with self.subTest(n=n):
                kind,command=resolve_command(f'Джарвис, поставь позицию {word} и запусти игру')[1]
                self.assertEqual((kind,command['action'],command['roles'],command['auto_accept']),('dota','find_match',(n,),False))
    def test_several_positions(self):
        self.assertEqual(resolve_command('выбери роли четыре и пять и начни поиск')[1][1]['roles'],(4,5))
    def test_ordinal(self):
        self.assertEqual(resolve_command('поставь третью позицию и запусти игру')[1][1]['roles'],(3,))
    def test_only_roles(self):
        self.assertEqual(resolve_command('поставь позицию три')[1][1]['action'],'set_roles')
    def test_only_search(self):
        for phrase in ('запусти поиск','найди игру','начни поиск матча'):
            self.assertEqual(resolve_command(phrase)[1][1]['auto_accept'],False)
    def test_ambiguous_search_rejected(self):
        for phrase in ('поставь позицию шесть и запусти игру','поставь позицию три и не запускай игру','поставь позицию три и запусти игру завтра','поставь позицию 9 и запусти игру'):
            self.assertIsNone(resolve_command(phrase)[1],phrase)
    def test_open_app_unchanged(self):
        self.assertEqual(resolve_command('запусти калькулятор')[1],('program','calc.exe'))

class VisionTests(unittest.TestCase):
    def test_selection_and_scale(self):
        for scale in (.75,1,1.25,1.5,2):
            with self.subTest(scale=scale):
                labels=[Label(l.text,l.x*scale,l.y*scale,l.width*scale,l.height*scale) for l in LABELS]
                p=role_panel(make_image({4,5},scale=scale),labels)
                self.assertIsNotNone(p)
                self.assertEqual({i for i,s in p['roles'].items() if s['selected']},{4,5})
                self.assertFalse(p['automatic']['selected'])
                self.assertLessEqual(abs(p['roles'][3]['center'][1]-343*scale),3)
    def test_every_role_and_automatic(self):
        for roles in ({1},{2},{3},{4},{5},set(range(1,6))):
            p=role_panel(make_image(roles,auto=True),LABELS)
            self.assertEqual({i for i,s in p['roles'].items() if s['selected']},roles)
            self.assertTrue(p['automatic']['selected'])
    def test_no_controls(self):
        for color in (0,30,40,200):
            self.assertIsNone(role_panel(Image.new('RGB',(800,800),(color,)*3),LABELS))
    def test_no_heading(self):
        self.assertIsNone(role_panel(make_image({4,5}),LABELS[1:]))
    def test_no_support_label(self):
        self.assertIsNone(role_panel(make_image({4,5}),LABELS[:2]+LABELS[3:]))

class FastStop(threading.Event):
    def wait(self,timeout=None):
        return self.is_set()

class FakeDesktop:
    def __init__(self,selected={4,5},auto=True,button=True,broken=False):
        self.selected=set(selected); self.auto=auto; self.button=button; self.broken=broken
        self.clicks=[]; self.search=False
    def window(self): return 1
    def activate(self): pass
    def snapshot(self):
        if self.search:
            return types.SimpleNamespace(image=make_image(self.selected),labels=[Label('Поиск игры',600,700,100,20)])
        labels=LABELS+([BUTTON] if self.button else [])
        image=make_image(self.selected,self.auto)
        if self.broken: image=Image.new('RGB',image.size)
        return types.SimpleNamespace(image=image,labels=labels)
    def click(self,frame,point):
        self.clicks.append(point)
        if point==BUTTON.center:
            self.search=True
            return
        k=min(ROWS,key=lambda key:abs(ROWS[key]-point[1]))
        if abs(ROWS[k]-point[1])>4 or abs(149-point[0])>4: raise AssertionError('Click outside checkbox')
        if k=='auto': self.auto=not self.auto
        elif k in self.selected: self.selected.remove(k)
        else: self.selected.add(k)
        if not self.selected: raise AssertionError('No selected roles')

class WorkflowTests(unittest.TestCase):
    def controller(self,desktop):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        return DotaController(lambda text:None,desktop=desktop,settings_path=Path(temp.name)/'settings.json')
    def test_combined(self):
        d=FakeDesktop(); c=self.controller(d)
        reply=c.configure_and_search((3,),True,FastStop())
        self.assertEqual(d.selected,{3}); self.assertFalse(d.auto); self.assertTrue(d.search)
        self.assertEqual(d.clicks[-1],BUTTON.center)
        self.assertTrue(c.accept_cancel.is_set())
        self.assertIn('Рейтинговый поиск запущен',reply)
        self.assertEqual(json.loads(c.path.read_text())['roles'],[3])
    def test_no_search_for_set_roles(self):
        d=FakeDesktop(); c=self.controller(d)
        c.configure_and_search((1,2),False,FastStop())
        self.assertEqual(d.selected,{1,2}); self.assertFalse(d.search)
    def test_missing_button(self):
        d=FakeDesktop(button=False); c=self.controller(d)
        with self.assertRaises(DotaError): c.configure_and_search((3,),True,FastStop())
        self.assertEqual(d.selected,{3}); self.assertFalse(d.search)
    def test_unrecognized_menu(self):
        d=FakeDesktop(broken=True); c=self.controller(d)
        with self.assertRaises(DotaError): c.configure_and_search((3,),True,FastStop())
        self.assertEqual(d.clicks,[])
    def test_cancelled(self):
        d=FakeDesktop(); c=self.controller(d); stop=FastStop(); stop.set()
        with self.assertRaises(DotaError): c.configure_and_search((3,),True,stop)
        self.assertEqual(d.clicks,[])
    def test_search_already_running(self):
        d=FakeDesktop(); d.search=True; c=self.controller(d)
        with self.assertRaises(DotaError): c.configure_and_search((3,),True,FastStop())
        self.assertEqual(d.clicks,[])

if __name__=='__main__': unittest.main()
