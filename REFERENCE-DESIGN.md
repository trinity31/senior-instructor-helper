# Reference-driven redesign — senior instructor

## Scope and provenance

- User-supplied Mobile Apps Prototyping Kit contact sheet, 3008 × 2578 pixels; linked Figma Community file `1129468881607079432` returned HTTP 403. The uploaded image is the visual source; no claim of inspecting Figma design properties.
- `extract-taste`: installed and loaded as an image-first Hermes adaptation of ibelick/skills revision `aa3806d9817883d1c9d7a0a31d14d22d2da06571`. Original instructions and MIT license retained. The upstream canvas runtime is byte-identical to the pinned downloaded source and was reviewed read-only.
- Reusable executable board: `taste/mobile-prototyping-kit/index.html`, with 10 pieces. `source.png` is private comparison material, ignored by `.gitignore`; do not publish it as an application asset.
- Pixel palette measured with Pillow. Font family, CSS sizes, spacing and radii are adaptations, not measured Figma tokens. The upstream `measure.mjs check` was not run; `deploy/verify_reference_canvas.py` exercised the board independently and offline.

## Applied language

Primary surface: operate/configure. Teaching conversation is a focused reading/work surface, not a marketing landing page.

- White working background, ink `#1f2024`, quiet surface `#f8f9fe`, selected surface `#ecf2fe`, hairlines `#e8e9f0`.
- Source image blue `#3d71f5` adapted to `#245fe4` for readable white button labels. Measured contrast: white/button 5.48:1; ink/white 16.27:1; muted `#626571` on the quiet surface 5.52:1.
- Remove the enclosing 24px rounded card, cream canvas, decorative outer shadow and green theme. Preserve left-aligned form labels and task order. Saved materials become quiet, divided rows; avoid filler illustrations, metrics or new product sections.
- Body 16–17px; controls generally 50px tall with 10px radii; headings 27–32px. Native Korean sans chosen explicitly. Chromium platform-font inspection verified actual `NotoSansCJKkr-Bold` glyph rendering, rather than only checking the declared CSS stack.
- Conversation: blue user bubbles, pale assistant surfaces, smaller corner radii, no enclosing card; Markdown reading and composer remain intact.
- Screenshot editor/viewer: same source images, markers, step order and large action/support hierarchy. Preserve desktop lecture 88/56px and mobile 60/44px, overflow-safe vertical alignment, native fullscreen/fallback and print geometry.

## Preservation and execution evidence

Only three existing production files changed: `web/static/auth.css`, `web/static/chat.css`, `web/static/worksheets.css`. Template, JavaScript, ownership, model, credential and worker source hashes match the original manifest. No content or features were added to mimic the reference.

- Failing rendered-reference acceptance observed before implementation (cream background vs white); passing after implementation.
- Full Django suite: 92 tests passed. Independent offline suite: 52 tests passed. System checks passed; no migration changes.
- Real HTTPS browser: signup/login/logout, private-page guard, API-key settings with synthetic save/delete, lesson schedule and dialogue, worksheet upload/edit/save/reload/approval, 30-step limit, viewer/print, fullscreen/font/crop, anonymous sharing/copy/revoke/rotation all passed.
- Public CSS bytes equal the candidate files. Existing customer account, dialogue, key revision, material revision, approval hash and share state were compared before/after and unchanged. No customer provider key used; AI calls zero.
- Taste board: all 10 pieces rendered at declared widths; source image decoded; hover/focus/disabled controls exercised; no script errors or network requests. This is independent browser verification, not a fabricated upstream-check result.

## Evidence

- `evidence/reference-redesign/before-manifest.json`
- `evidence/reference-redesign/extraction.json`
- `evidence/reference-redesign/rendered-metrics.json`
- `evidence/reference-redesign/production-verification.json`
- `evidence/reference-redesign/canvas-verification.json`
- `evidence/reference-redesign/before-after-mobile.png`
- Matching public screenshots: `evidence/password-only-public/`, `evidence/worksheet-public/`.

The board and comparison are local design evidence. The running service receives the actual CSS, not the board, source contact sheet or synthetic account data. Desktop/mobile checks were performed in Chromium; they do not establish physical iOS testing.
