# Consistent list → create → detail UX

## Applied surfaces

- `/prepare/`: owned saved conversations as full-width list rows, title + date + right-hand `>`; one bottom `다음 강의 준비` navigation action. No inline creation form.
- `/prepare/new/`: authenticated date/time/duration/topic form, explicit paid generation only on POST, top back link. Key gate, KST context, request UUID and idempotency unchanged. Legacy POST `/prepare/` delegates to the same creation handler so an already-open form or replay keeps its original request identity.
- `/worksheets/`: owned screenshot worksheets as the same list rows; one bottom creation navigation action.
- `/worksheets/new/`: authenticated worksheet-title form; GET does not create a row. Explicit POST creates an owned draft then redirects to the editor. Legacy POST to the gallery remains compatible. Invalid long titles now retain the entered value beside an inline error.
- Lesson/detail/API-key/worksheet edit/preview/approval: consistent top back-link presentation. Version lists use the same full-row click target and chevron pattern. Anonymous worksheet shares remain free of private navigation and owner controls.
- Authenticated header exposes account, lesson preparation and worksheets with the current section indicated by `aria-current`. On mobile the menu gets its own row. Existing authentication forms and logout flow remain intact.

## Interaction rules

Navigation is semantic GET links styled as buttons, not generation POSTs or automatic draft creation. The entire list row and its decorative, `aria-hidden` chevron activate the same destination. Keyboard Enter works; focus styles remain visible. Bottom creation actions stay in document flow, so they never overlay the last row or mobile form input. Long titles can wrap instead of being hidden.

## Preservation

No schema/model/worker/provider/key/storage policy changes. Existing conversation content, worksheet revisions, approval hashes and sharing states are unchanged. A worksheet linked to a lesson still uses the existing one-to-one relation; this UX update does not implement multiple linked worksheets per lesson.

## Verification

- Observed failing tests for the missing separate creation routes and missing list-row affordance before implementation; focused 13 tests passed afterward.
- Full Django suite: 96 passed. Independent offline suite: 52 passed. System checks passed; no migrations required.
- Chromium mobile/desktop checks: full-row and chevron click, keyboard Enter, list → new page → back, minimum row/button hit areas, below-list CTA, no horizontal overflow, zero navigation POSTs and no provider dispatch.
- Real HTTPS QA: authenticated creation-page navigation, saved conversation chevron/back navigation, registered/unregistered key gating, synthetic worksheet creation/edit/upload/save/approve/lecture/print/share/revoke and ownership guards passed. Customer records compared before/after and preserved; no customer API key used and zero AI calls.
- Deployment guard distinguishes the shared browser journey helper from production files; its expected navigation update is recorded separately, rather than presenting a test helper as a runtime change.

Evidence: `evidence/navigation-ux/production-verification.json`, local responsive screenshots in that folder, and public screenshots in `evidence/password-only-public/` and `evidence/worksheet-public/`.
