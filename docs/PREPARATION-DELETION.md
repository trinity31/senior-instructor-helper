# Stored preparation deletion (candidate only)

This implementation is staged in `senior-instructor-delete-stage`; it is not a deployment or authorization to delete an actual member's material.

## User contract

- Stored conversation rows and the detail screen have a separate **삭제** link (no nested forms/links).
- GET displays a Korean warning and actual associated lesson-approval, worksheet, image, worksheet-approval and share-record counts. It never calls a model or mutates a conversation. Cancel/back does not delete.
- Only owner-authenticated POST with valid CSRF and `confirm_delete=yes` admits deletion. JSON/GET values cannot supply confirmation. Running lesson/caption ledgers and a busy owner execution lock refuse admission; the confirmation button is disabled for running associated ledgers.
- Associated snapshots, linked worksheet rows/images/versions/share links and the exact owned folder copies are removed. Other preparations, standalone worksheets and API keys are retained.
- Once admitted, even incomplete deletion hides content, blocks mutations and immediately revokes linked anonymous shares. The owner can navigate back to the list's content-free **삭제 마무리** entry, review counts and explicitly retry. This is not a trash/restore feature.
- Deletion is not a promise of forensic erasure or immediate deletion of operating-system backups.

## Persistence and locking

Additive migration `0010_preparation_deletion` introduces `deleted_at` and `purged_at`. A completed preparation remains as a content-free tombstone with its existing owner/UUID/creation-request/native-session bindings. Its title/context are cleared and child turns, approval snapshots and linked worksheet data are deleted. Initial creation retries must find and reject this tombstone rather than creating another billable request.

Normal lock order is persistent owner `execution.lock` → short `owner_write_barrier` transaction. Native, legacy and caption execution share that filesystem fence. No database transaction spans provider/network I/O. A running ledger also refuses deletion (including conservative refusal of an un-settled interrupted ledger). No lock inode is replaced or removed.

The first transaction durably closes admission and revokes shares. Bounded filesystem cleanup runs outside a DB transaction, then a final short transaction removes DB bodies/children, clears title/context and marks completion. Failed I/O, final-transaction failure and process death retain an owned retry path. If a damaged execution-lock path prevents acquiring a flock, a DB-only barrier may close admission/revoke shares after refusing any running ledger; it performs **no** filesystem cleanup without the flock. It never acquires a filesystem lock from inside a DB transaction.

Legacy turn and lesson/worksheet approval archive publication take only the owner DB first-write barrier and recheck live bindings before writing local files. They never acquire an owner flock while holding that DB barrier, cannot recreate tombstoned archives, and convert deletion races into not-found responses instead of stale content or server errors. Attachment creation shares the first-write barrier.

`deploy/preparation_purge.py` does not import the native engine. It uses the existing descriptor-pinned no-follow/private-owner guard and deletes only:

- `users/<owner>/conversations/<preparation>/`
- `users/<owner>/approvals/<preparation>/`
- `users/<owner>/worksheets/<associated worksheet>/`
- `users/<owner>/hermes/<bound native session>/`

Native cleanup also respects an existing `storage.lock`. Missing paths are idempotent. Every owned directory must be0700 and every regular file0600, owned by the process, with a single hard link. Symlinks, special files, unsafe directories and inode substitutions are refused with fixed safe UI errors. Recursion is capped at four levels and4096 entries per attempt. Parent directories are fsynced after removals. Public data-root permissions, owner roots and `execution.lock` are never changed/removed.

## Local verification

Run only in this isolated candidate. The runner uses a clean allowlisted environment, disposable SQLite/media/data fixtures and existing public dependencies. Browser tests use real local Chromium and native SessionDB writes, but **zero provider requests**. The crash test abruptly exits a child process after a real file removal and resumes the same durable tombstone. No live service, customer DB or credentials are involved.

```
TMPDIR=/home/hermes/.hermes/cache/scratch .venv/bin/python scripts/check_preparation_delete.py --scope focused
TMPDIR=/home/hermes/.hermes/cache/scratch .venv/bin/python scripts/check_preparation_delete.py --scope regression
TMPDIR=/home/hermes/.hermes/cache/scratch .venv/bin/python scripts/check_preparation_delete.py --scope browser
TMPDIR=/home/hermes/.hermes/cache/scratch .venv/bin/python scripts/check_preparation_delete.py --scope native-storage
TMPDIR=/home/hermes/.hermes/cache/scratch .venv/bin/python scripts/check_preparation_delete.py --scope checks
```

Actual receipts/logs/source hashes are in `evidence/delete/final-*.json`, `final-*.log` and `source-manifest.json`. `01`–`21` logs retain iterative vertical RED/GREEN evidence (including browser launch/harness failures and a corrected initially non-discriminating approval fixture). Supplemental security/recovery assertions were then exercised as regressions, not presented as additional independent acceptance passes. `regression-first.log` retains the previous UI contract's expected failure on the newly authorized deletion link; the test now permits exactly that one text/link addition while retaining the frozen content/forms comparison.

The runner's regression scope is a coherent relevant collector, **not** a claim to have rerun every historical suite. Final independent review, frozen combined collection and deployment remain separate parent-agent gates.
