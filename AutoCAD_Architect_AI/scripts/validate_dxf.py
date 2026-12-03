#!/usr/bin/env python3
"""Validate footprint geometry, layers and provisional notes (not full CAD QA)."""
import argparse
import json
from pathlib import Path
import ezdxf

def validate(project, filename):
    cfg=json.loads(Path(project).read_text(encoding='utf-8'))
    doc=ezdxf.readfile(filename)
    audit=doc.audit()
    errors=[]
    if audit.has_errors: errors.append('DXF audit reports errors')
    if doc.header.get('$INSUNITS') != 4: errors.append('Drawing units are not mm')
    layers={layer.dxf.name for layer in doc.layers}
    if not {'A-WALL-EXT','A-DIMS','A-NOTES'}.issubset(layers): errors.append('Required layers missing')
    m=doc.modelspace()
    outlines=list(m.query('LWPOLYLINE[layer=="A-WALL-EXT"]'))
    if len(outlines)!=2: errors.append('Expected exactly two wall boundary polylines')
    else:
        w=float(cfg['footprint']['width']); h=float(cfg['footprint']['height']); t=float(cfg['outer_wall_thickness'])
        expected=[[(0,0),(w,0),(w,h),(0,h)],[(t,t),(w-t,t),(w-t,h-t),(t,h-t)]]
        for line,points in zip(outlines,expected):
            actual=[(float(p[0]),float(p[1])) for p in line.get_points('xy')]
            if not line.closed or len(actual)!=4 or any(abs(a-b)>0.001 for pair, target in zip(actual,points) for a,b in zip(pair,target)):
                errors.append('Wall boundary coordinates do not match project')
    notes=' '.join(ent.dxf.text for ent in m.query('TEXT'))
    for token in ('PRELIMINARY','NOT FOR CONSTRUCTION','APPROVAL REQUIRED'):
        if token not in notes: errors.append(f'Missing provisional warning: {token}')
    return errors

def main():
    ap=argparse.ArgumentParser();ap.add_argument('project');ap.add_argument('dxf');args=ap.parse_args()
    problems=validate(args.project,args.dxf)
    if problems:
        for problem in problems: print('FAIL:',problem)
        raise SystemExit(1)
    print('PASS: DXF structure, exterior footprint, units, layers and provisional warnings')
    print('PENDING: reference plan, openings, custom template, approvals, AutoCAD visual review')

if __name__=='__main__': main()
