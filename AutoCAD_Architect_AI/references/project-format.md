# Project JSON

Required: `project_id`, `units` = `mm`, `footprint.width`, `footprint.height`, `footprint.measurement` = `external_faces`, `outer_wall_thickness`, `status`, `approval`, `reference_plan_received`, `custom_template_received`.

All coordinates in model space are millimetres at 1:1. Footprint lower-left at (0,0); outside rectangle from (0,0) to (width,height). Interior face offset by wall thickness. The `provisional` field documents missing design inputs, not actual geometry. Additional walls and openings must be added only through a reviewed extension of the schema/generator, never silently synthesized.
