# Instructor workspace UI

## Scope

A task-oriented redesign of the existing Django service, not a new app or a new AI workflow.

- Desktop: a 224px persistent navigation rail, task-first menu order, bounded main workspace.
- Mobile/tablet: four visible navigation actions and a single-column work area.
- Lesson setup: date, start time and duration share a desktop row; narrow screens stack them. All 09:00–20:00 half-hour choices, validation errors, CSRF, nonce and billing/key gates are retained.
- Lists: aligned title/date hierarchy, full-row navigation, one creation action after the list rather than a screen-height empty spacer.
- Conversation: compact heading/tool group, quiet user messages and document-like assistant text. On desktop the conversation feed scrolls independently so the composer remains nearby; it remains keyboard-focusable. Mobile uses normal document scrolling.
- Worksheet editor, API-key settings, account and authentication forms share control sizing and boundaries.
- Learner preview, approved image geometry, large-type manual presentation, print and anonymous sharing are explicitly excluded from the workspace layout.

## Design language

Surface: Operate / Configure, with document reading secondary. White working surface, neutral navigation ground, the existing blue for primary actions, no decorative metrics/feature tiles/gradients. Retain the installed Noto CJK font stack rather than introducing remote font requests. Typography and 8px control radii stay readable and consistent.

Before-design self-audit: wrong-surface composition (one centered generic form column used for every task); additional issues were ungrouped schedule fields, excess list spacer, saturated message blocks and inconsistent reading/action hierarchy. The remedy is composition and grouping, not a palette-only reskin. This is an original adaptation to the existing product; no new third-party reference was supplied and no new reference extraction is claimed.

## Preservation and evidence

`test_workspace_contract.py` compares retained text, link multiplicity and POST field contracts against frozen public templates in `tests/fixtures/workspace_baseline/`. Only skip navigation and approved grouping/navigation order are excluded from that comparison. Existing schedules, prompts, model parameters, data, immutable approvals and credential handling are unchanged.

Candidate assets/templates are exercised using the test-only `SENIOR_UI_CANDIDATE` selector in `settings_test.py`, outside the live service. Candidate test results: 105 Django tests and 61 offline tests passed, Django check clean, no schema changes. The earlier presentation-class assertion failure was repaired by leaving learner documents outside the new body class and hiding skip navigation during presentation; no fullscreen expectation was weakened.

Production rollout requires source/database backups, no running generation, exact UI-source promotion while the app is stopped, restart, public synthetic browser readback and unchanged pre-existing record/file metadata. Public QA must never submit generation with a synthetic provider key. Screenshots are synthetic, not customer content.
