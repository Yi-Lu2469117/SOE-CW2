# Deployment, installation and error handling

Python 3.11+ and lxml >=6.1,<7; supported persistence environment: macOS local filesystem.
Install with `python -m pip install .` in an isolated virtual environment. Do not deploy
`.venv`, caches or temporary experiment stores. Packaged XSD files are included in wheels.
The Stage 7 clean-install log records the exact tested versions; it does not certify every
allowed future dependency version or every macOS filesystem.

All processes must use the same library lock protocol. Do not replace/delete the fixed
lock file. Stop old processes before upgrading; old writers cannot preserve newer share
or index rules. Recover pending transactions with the old version where practical before
upgrading. Version 1/2 journal recognition is not unconditional migration of out-of-range
old data. No Windows, network filesystem, OS-crash or power-loss guarantee is claimed.

- ValidationError / XMLValidationError: rejected input/structure; fix the request or inspect
  invalid persisted data. XML errors do not authorize deleting recovery materials.
- Named not-found, duplicate-ID, context and response-revision errors: business rejection.
  Reload relevant state before deciding whether to submit a new operation.
- TransactionAbortedError: no commit decision; no business record change from this attempt.
  Derived index validity may already have been revoked, causing safe scan fallback.
- CommitPendingRecoveryError: committed decision exists; allow recovery and inspect results.
  Do not blindly repeat append/create operations.
- TransactionOutcomeUnknownError: preserve transaction materials and investigate status;
  a missing successful return does not imply no commit.
- RecoveryError / StorageError: normal access could not safely proceed. Do not suppress the
  error, skip authoritative records, or manually discard active transaction directories.
- IndexPublicationOutcomeUnknownError / ExportOutcomeUnknownError: inspect the index status
  or export target. A complete publication may already exist. Cleanup failure after known
  publication does not undo success.

Returned mutation transaction IDs are receipts, not idempotency keys or durable exactly-once
request records. No-op results have changed=False and transaction_id=None. Read results are
detached. Ended transaction objects cannot be reused. Each read/transaction scope is isolated;
multiple API calls do not form a snapshot. Low-level repository deletion does not enforce
all business sharing rules; use ConversationLibrary for FR01/03/12 deletion guarantees.

Data preferences are stored declarations only. Sharing is a local whitelist snapshot, not
public hosting or authentication. Export contains complete private data. Revocation cannot
recall exported/copied data or securely erase filesystem backups. Indexes contain derived
text fragments and must be protected with the data directory.
