# UI readability and action polish

## Applied

- Account: `내 API 키 설정` is now a full-width, 50px-high secondary button aligned with the primary lesson action. Buttons have 12px gaps; logout is visually separated without changing its CSRF-protected POST.
- Global: small section labels raised from 11px to 14px (the explicitly approved landing label remains 16px), conversation storage/status notes raised from 12px to 14px, secondary navigation link targets raised to at least 44px. Secondary pressed states keep readable contrast.
- Authentication: removed same-page links below login/signup forms. Logout confirmation now has a return-to-account action that does not log out on GET.
- Worksheet editor: remove an empty navigation wrapper for unlinked worksheets. Keep AI cost and Gateway logging notices visible beside the optional action; put only detailed retry/rebilling-scope instructions into an expandable disclosure. Opening the disclosure is exercised without model calls.

No backend/worker/model/credential/persistence policy changed. Existing UI copy is retained except for redundant self-navigation; no customer data, approvals or sharing states changed.

## Verification

Observed the API-key link's missing border in the failing rendered acceptance test before implementation. Afterwards, browser checks passed at 320/390/1280 widths for button dimensions/alignment, real key-settings navigation, readable helper text, link touch targets, logout return link, no overflow and zero inspection POSTs.

The first full collector was blocked when the old scratch browser dependency folder disappeared. This was a browser launch failure, not an app assertion regression. Restored 16 distribution packages into `.browser-deps/ubuntu-resolute`, verifying .deb hashes against APT metadata and extracting locally without a system installation. `ldd` and a standalone Korean-page smoke test passed. The first restored full run exposed an obsolete single-paragraph disclosure selector; the final version explicitly verifies the visible logging notice and the expandable retry explanation separately.

Fresh final execution: Django 98 tests passed; offline 52 tests passed; system check passed. Public HTTPS signup/login/key-save-delete, navigation, worksheet edit/upload/save/approval/lecture/print/share/revoke, and landing geometry checks passed. No customer key used; AI calls zero. Original customer record state compared before/after and preserved.

Evidence: `evidence/ux-polish/before-manifest.json`, `evidence/ux-polish/production-verification.json`, and matching synthetic screenshots under `evidence/ux-polish/`, `evidence/password-only-public/`, `evidence/worksheet-public/`.

## Durable QA environment

For future project QA, use these nonsecret selectors rather than the pruned scratch directory:

```sh
LD_LIBRARY_PATH=/home/hermes/projects/senior-instructor/.browser-deps/ubuntu-resolute/usr/lib/x86_64-linux-gnu
FONTCONFIG_FILE=/home/hermes/projects/senior-instructor/.browser-deps/fonts.conf
PLAYWRIGHT_BROWSERS_PATH=/home/hermes/projects/senior-instructor/.browser-cache
```

Package versions/hashes: `.browser-deps/ubuntu-resolute/package-manifest.json`. Keep test failures distinct from deployed service behavior, and never count a pre-restoration collector as passing.
