# Approval gate

Never mark A-001 final while any of the following is false: `reference_plan_received`, `custom_template_received`, `approval.layout`, `approval.openings`, `approval.dimensions`, `approval.drawing_template`.

The generator deliberately refuses `status=FINAL` without all approvals. Final architectural deliverables additionally require human review of applicable GOST/SPDS rules, drawing set completeness, fire/egress and other engineering requirements. Approval of a preliminary footprint alone is not approval of a construction drawing.

Before publishing, show user a list of missing values and obtain explicit approval of the proposed geometry, dimensions, openings and template. Preserve an audit trail outside of the drawing.
