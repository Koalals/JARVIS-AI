# AutoCAD 2025 on Windows: DXF to DWG

1. Install Python 3.10+ and run `py -m pip install -r requirements.txt` in the extracted skill folder.
2. Run `py scripts\generate_dxf.py assets\A-001.json output\A-001_PRELIMINARY.dxf` and `py scripts\validate_dxf.py assets\A-001.json output\A-001_PRELIMINARY.dxf`.
3. Start AutoCAD 2025 and open the DXF using OPEN. Review model-space geometry and annotations, drawing units (mm), dimension positions, layers and lineweights. Do not treat the generated preliminary as a complete architectural plan.
4. When supplied, open the user's approved DWT template as a NEW drawing and insert/import approved model-space geometry, or transfer layouts/styles using AutoCAD tools. Check units, plot style tables, title block attributes, font substitution and plot preview. A DXF import does not automatically adopt a custom template.
5. Use SAVEAS, select AutoCAD 2018 Drawing (*.dwg) or another compatible DWG version, and save to a new path. Verify by reopening the saved DWG and running AUDIT (answer Yes to fix errors if prompted); review the output and PDF plot.
6. Keep PRELIMINARY in the drawing filename until approvals are complete. Do not run arbitrary downloaded .lsp or macros.

Optional helper `scripts/open_in_autocad.lsp` only opens a file through a file picker; it does not bypass review or automatically approve/save a final DWG.
