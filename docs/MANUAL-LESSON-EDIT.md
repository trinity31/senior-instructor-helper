# 강의안 직접 편집 (candidate only)

## User path

Latest completed answer → **직접 편집** → text/Markdown **강의안 내용** → **수정본 저장** → sanitized saved **미리보기** → separate **최종 승인**.

- No autosave, automatic approval, API-key resolution, inference, or model charge.
- AI dialogue remains canonical legacy/native history. Manual documents belong only to the app. Later AI requests still receive the original conversation, **not** the manual edit. No send-edit-to-AI action is included.
- Existing immutable approvals remain unchanged. A new explicitly saved edit is a new draft; typing/cancel alone changes no approval. The latest saved edit is prefilled. Historical saved edits and approvals remain accessible.
- A nonempty unsent request composer blocks editor/preview navigation; copy the nonsecret draft and clear it before leaving. The guard preserves the existing input and sends no POST. This is a navigation guard, not persistent draft storage across tab closure/reload.
- Cancel discards unsaved editor input. No autosave is implied.

## Storage and approval

`ManualRevision` is immutable at the application save boundary. It binds owner, preparation, original source turn/material SHA-256, version, exact edited body/body SHA-256, and server-generated signed save UUID. The signed editor binding includes the base saved revision. Explicit changed saves append; unchanged saves do not copy AI output. An unchanged save does not consume its save UUID. Successfully saved UUID/body retries return the same revision; changed-body UUID reuse conflicts. Stale base revisions preserve the submitted text with409 and require deliberate reopening/comparison; there is no silent rebase.

Textarea native form transport uses CRLF. Unchanged detection ignores only LF/CRLF transport differences; genuinely edited saved text and approval snapshots preserve submitted bytes. Multipart form encoding plus a **120,000 UTF-8-byte** document limit stays below the existing **128KiB** request cap. Larger originals are displayed without truncation but must be shortened before saving. JavaScript disables oversized/blank saves without changing the text; server validation is authoritative. No global body limit is raised.

Approval adds nullable `source_revision`. Partial original-source uniqueness preserves the original path; unique manual revision approval permits original v1 plus manual v2/v3 from the same source turn. Original material dictionaries/hashes and old signed tokens are unchanged. Unapproved original tokens are refused after a saved manual edit; already-approved exact duplicates remain idempotent. Manual tokens bind the exact immutable revision and snapshot hash, with current source/revision/running checks under the existing owner first-write barrier.

Saved preview and approved material use existing `chat_markdown`; raw HTML, unsafe links and external images do not execute/load. Only the editor page is added to the existing same-origin external-script CSP allowlist. Natural document scrolling is retained; textarea grows with input, no nested feed is added.

Deletion admission blocks edit/preview/save/approval, including stale service objects and both deletion/purge tombstones. Source-turn/preparation cascades remove manual rows. Approved copies use the existing preparation approval archive, so existing purge removes them; no new archive root exists.

## Verification recipe

Use only this candidate root, the synthetic test settings, disposable private data, and pinned public dependencies. Do not run live generation or use customer credentials.

```sh
DJANGO_SETTINGS_MODULE=web.server.authsite.settings_test .venv/bin/python web/manage.py test \
  web.server.accounts.test_manual_edit \
  web.server.accounts.test_manual_edit_browser \
  web.server.accounts.test_manual_edit_migrations \
  web.server.accounts.test_preparation_approval \
  web.server.accounts.test_preparation_delete \
  web.server.accounts.test_chat_rendering \
  web.server.accounts.test_preparation_polling \
  web.server.accounts.test_native_session_contract -v 2
```

For browser execution set:

```sh
export PLAYWRIGHT_BROWSERS_PATH="$PWD/.browser-cache"
export LD_LIBRARY_PATH="$PWD/.browser-deps/ubuntu-resolute/usr/lib/x86_64-linux-gnu"
```

The storage-only native fixture calls the real isolated native commit/read bridge with synthetic text. It never constructs an inference worker or copies text into native SessionDB from manual revisions. The service test compares native `state.db` bytes before/after editing and approval. Migration acceptance migrates a populated synthetic0010 schema forward, compares every preexisting selected column, and accepts the old approval-token shape. Browser acceptance uses real textarea fill/save/reload/preview/approval/cancel at1280/390 widths, real native storage, request-composer guards, malicious Markdown, byte-limit preservation and key-metadata deletion. Credential/inference entrypoints are fail-fast tripwires.

## Evidence and scope

`evidence/manual-edit/` preserves vertical RED/GREEN logs, earlier harness/layout failures, migration checks, screenshot/request evidence, and finite changed-file hashes. Two initial browser attempts failed because the public dependency library path was wrong; the working path above was used afterward. A broad anchor-only sanitizer assertion was updated to admit exactly the application-authored editor URL while keeping model links checked. The native collector's250000 limit is bytes, not characters; initial bound evidence exposed the existing128KiB request cap, so the final editor limit is120000 bytes with multipart transport.

No deployment or live edit. Full frozen collector and independent review are parent-owned release gates, not claimed by this feature implementation.
