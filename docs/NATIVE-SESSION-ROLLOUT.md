# New-conversation native session rollout — authorized scope

## Acceptance boundary

Implement native Hermes session-backed conversation continuity for newly created lesson-preparation conversations only. Keep the pinned engine and current model, member BYOK, no-tools sandbox, explicit HTTP transport and existing UI. Compression activation, importing old conversations, changing profiles, changing shared gateways and regenerating existing material are excluded.

During development use this separate source tree, disposable databases and explicit local synthetic model upstreams. Do not copy production .env, databases, encryption masters, operator authentication or customer files. Public runtime source/dependencies are reused read-only; runtime job directories and capacity slots are separate from production.

## Required invariants

- Existing rows default to the legacy backend; old conversations retain read, follow-up, polling and approval through their current path.
- New web creations select the native backend only at a server-owned creation boundary. Retry and old tabs cannot silently change a conversation's backend.
- Native session IDs and private storage roots are server-owned and owner-bound, never authorization supplied by a browser.
- Keep one completed-transcript authority for each backend. Native-backed turns keep request/status/reference/hash metadata in the app, not a second indefinite completed-body mirror.
- Preserve pending/failed-input recovery and immutable app approval snapshots bound to the existing source-turn UUIDs.
- Never persist member/Gateway credentials. Continue per-request current-key resolution with replacement/deletion publication fences.
- Native transcript commit and app-status commit need durable reconciliation. Unknown outcomes never automatically repeat paid inference.
- Do not expose a response saved under a stale/revoked credential merely by hiding it in the web renderer. The canonical-write gate must enforce the publication fence.
- Caption-only worksheet calls and all existing worksheet/share/approved data keep their current behavior.
- New sessions must survive worker/process restart and remain usable without the Django completed-body fields.
- A native state-store API plus isolated inference must be reported as such; do not mislabel it full native gateway-session admission.

## Gates

1. Inspect and exercise the exact pinned native persistence/session contract with disposable data; record any gap from current official documentation.
2. Add backward-compatible backend/session/message metadata and a tested native bridge; preserve legacy operation.
3. Verify new creation, two-turn continuation across process restart, reload/read-only polling, approval, same-request reconciliation, response loss, stale key, foreign owner and storage-failure behavior through the actual native/synthetic-provider path.
4. Run complete regression and independent hash-bound security/logic review.
5. Back up production, fence new work, confirm no running lesson/caption generation, apply only additive schema/source changes and verify old-data preservation before activating new conversations.
6. Verify the deployed consumer with synthetic credentials/data only. No customer-paid model call is authorized for QA.

## Rollback boundary

Before any native-backed creation, the prior release can remain the fallback. After native-backed writes exist, keep a reader-compatible release and turn off only new native creation if necessary; do not restore an old app DB/source that cannot read the new conversations. Keep original rows, approval hashes, image bytes, sharing and encryption master unchanged.

Implementation details and actual verification receipts are recorded only after the native contract and final candidate are exercised.
