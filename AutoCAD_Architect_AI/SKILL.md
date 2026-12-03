---
name: autocad-architect-ai
description: Create and validate architectural AutoCAD 2025 drawings from text, PDF, sketches, DXF and user-provided DWG/DWT references. Use for architectural plans, GOST/SPDS-oriented drafting, DXF generation, approval-controlled DWG handoff, and local AutoCAD workflows. Require explicit approval of inferred dimensions and drawing layouts before final deliverables.
---

# AutoCAD Architect AI

1. Read `references/workflow.md` and `references/approval.md` before preparing a project. Extract supplied dimensions and distinguish confirmed values from proposals. Never infer measurements from an unscaled image as authoritative.
2. Read `references/project-format.md`; prepare a JSON project. Ask for missing critical dimensions, original reference drawings and user DWT/DWG template. Preserve user files unchanged.
3. For preliminary footprint-only work, use `assets/A-001.json` and run `python scripts/generate_dxf.py assets/A-001.json output/A-001_PRELIMINARY.dxf` (install `requirements.txt` first). No final project may be represented as approved until the approval fields are true.
4. Run `python scripts/validate_dxf.py assets/A-001.json output/A-001_PRELIMINARY.dxf`. Fail on incorrect footprint, missing layers, or missing preliminary marker. Check warnings about missing inputs.
5. Review generated drawing visually in CAD, confirm measurements, geometry, blocks, plot styles, layouts and applicable current GOST/SPDS standards. Automated checks are partial, not proof of building-code compliance.
6. For DWG use local AutoCAD 2025 following `references/autocad-2025.md`. Do not claim DXF is DWG or claim an AutoCAD conversion was tested without executing it. Keep a visible preliminary status until all required approvals are documented.
7. Never automatically execute untrusted LISP, macros or CAD content supplied in reference files. Never store an API key in the project or LISP. User retains approval authority for layout, openings, materials, scales and publication.

## Resources
- `scripts/generate_dxf.py`: deterministic 2D footprint generator with provisional annotation
- `scripts/validate_dxf.py`: basic DXF geometry and metadata validation
- `assets/A-001.json`: test project; pending reference/template and approvals
- `references/workflow.md`: input and drawing workflow
- `references/project-format.md`: schema and extension guide
- `references/approval.md`: release gates
- `references/autocad-2025.md`: Windows AutoCAD conversion instructions
