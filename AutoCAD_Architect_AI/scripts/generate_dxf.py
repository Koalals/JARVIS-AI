#!/usr/bin/env python3
"""Generate a deliberately incomplete, approval-gated architectural footprint."""
import argparse
import json
from pathlib import Path
import ezdxf

REQUIRED_APPROVALS = ('layout', 'openings', 'dimensions', 'drawing_template')

def load_project(path):
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    fp = data['footprint']
    if data.get('units') != 'mm' or fp.get('measurement') != 'external_faces':
        raise ValueError('Only millimetres and external_faces are supported')
    w, h, t = float(fp['width']), float(fp['height']), float(data['outer_wall_thickness'])
    if min(w, h, t) <= 0 or 2*t >= min(w,h):
        raise ValueError('Invalid footprint/wall thickness')
    if data.get('status') == 'FINAL':
        a = data.get('approval', {})
        if not (data.get('reference_plan_received') and data.get('custom_template_received') and all(a.get(k) is True for k in REQUIRED_APPROVALS)):
            raise ValueError('FINAL blocked: missing reference, template or approval')
        raise ValueError('FINAL blocked: this footprint-only generator cannot produce a complete architectural plan')
    return data, w, h, t

def draw(data, w, h, t):
    doc = ezdxf.new('R2013', setup=True)
    doc.header['$INSUNITS'] = 4
    doc.header['$MEASUREMENT'] = 1
    for name, color in [('A-WALL-EXT',7),('A-DIMS',2),('A-NOTES',1)]:
        doc.layers.new(name, dxfattribs={'color':color})
    m = doc.modelspace()
    m.add_lwpolyline([(0,0),(w,0),(w,h),(0,h)], close=True, dxfattribs={'layer':'A-WALL-EXT'})
    m.add_lwpolyline([(t,t),(w-t,t),(w-t,h-t),(t,h-t)], close=True, dxfattribs={'layer':'A-WALL-EXT'})
    # Geometric dimension guides and labels; do not pretend these are associative CAD DIMENSION entities.
    y = -650
    m.add_line((0,y),(w,y),dxfattribs={'layer':'A-DIMS'})
    for x in (0,w):
        m.add_line((x,-800),(x,-450),dxfattribs={'layer':'A-DIMS'})
    m.add_text(f'{w:.0f} mm',dxfattribs={'layer':'A-DIMS','height':180,'insert':(w/2-500,y+90)})
    x = -650
    m.add_line((x,0),(x,h),dxfattribs={'layer':'A-DIMS'})
    for yv in (0,h):
        m.add_line((-800,yv),(-450,yv),dxfattribs={'layer':'A-DIMS'})
    m.add_text(f'{h:.0f} mm',dxfattribs={'layer':'A-DIMS','height':180,'insert':(-1600,h/2)})
    notes = ['A-001 PRELIMINARY - NOT FOR CONSTRUCTION',
             'EXTERIOR FOOTPRINT ONLY; WALL THICKNESS PROVISIONAL',
             'ROOMS / OPENINGS: AWAITING REFERENCE PLAN',
             'CUSTOM DWG/DWT TEMPLATE: NOT PROVIDED',
             'APPROVAL REQUIRED BEFORE FINAL DWG']
    for i, note in enumerate(notes):
        m.add_text(note,dxfattribs={'layer':'A-NOTES','height':180,'insert':(0,-1300-i*280)})
    return doc

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('project'); ap.add_argument('output')
    args=ap.parse_args()
    data,w,h,t=load_project(args.project)
    output=Path(args.output)
    output.parent.mkdir(parents=True,exist_ok=True)
    draw(data,w,h,t).saveas(output)
    print(f'PRELIMINARY DXF created: {output}')

if __name__ == '__main__': main()
