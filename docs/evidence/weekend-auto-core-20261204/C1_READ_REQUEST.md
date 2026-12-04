# C1 read-only evidence request (not executed)

This request is for the separately assigned read-only observation batch. The weekend development worker did not use SSH, production DB, lease, session, order, exchange, or deployment APIs. Nothing below authorizes a new run, a new lease, or a write.

## Historical identity pins

Use these only to locate and verify the already-preserved execution; do not infer they describe current state:

- Product/source: `bf2514f5a6cf79196c5ad65de667baf5ebd27497` (`bf2514f5a`).
- Monitor pin: `c9cf1cfe7576e1418a87b04d940682c76e7ca7e9a8cbd8f9aa7edc7f0607433c` (`c9cf1cfe`).
- Backend image: `sha256:f6ef5ba9e1c923eb35b0ff356b040d440566ab01fa70fd32d2e5f07601674194`; product boot: `0c8b0dc9-ef86-4748-91aa-67adf8e80a13`.
- Session: `DYNAMIC:94`, REAL, started epoch `1796182967.594155`; the 12-04 captured order IDs were `[12341, 12344]`.
- Existing transition record: `pair94-cont-20261204-r1`, SHA-256 `d6eff42dc635c11f7c236d5f79f8bb3deb8b1751f8f4f08bf07592d6e5380656`; predecessor `pair94-cont-20261203-r1`.
- At the captured 12-04 post-deploy read, `status.json` reported `DEPLOYED_TRANSITION_READY_USER_EXECUTION_REQUIRED`, lease grants `0`, and `#94` RUNNING. This is a historical point, not a current-state assertion.

## Additional already-preserved later snapshot

`origin/main` at `c4bbc4981710b29ed07c96a22fbed626f85ba9a1` adds `docs/evidence/weekend-status-20261204-1852/final-runtime-101045065045Z.json` (raw SHA-256 `c361e57816f0c616f2d5a98cab70eb5f1ed181e58c655470c621f9eeb0cbe502`, matching that commit's `SHA256SUMS`). It records one historical point at `2026-12-04T10:10:44.999465Z` (19:10:44.999 KST), product source `bf2514f5a6cf79196c5ad65de667baf5ebd27497`, backend image `sha256:f6ef5ba9e1c923eb35b0ff356b040d440566ab01fa70fd32d2e5f07601674194`, boot `0c8b0dc9-ef86-4748-91aa-67adf8e80a13`, monitor manifest `c9cf1cfe7576e1418a87b04d940682c76e7ca7e9a8cbd8f9aa7edc7f0607433c`.

At that snapshot the record reports `#203/#94` RUNNING, orders `0/2`, positions/active/pending/cleanup `0`, a valid DYNAMIC:94 lease, first-grant event `true` at `1796361892.7125137`, and `granted_once=true`. Observer/watchdog PIDs `2563088/2563412` were `alive_matching=true`; runner PID `2562987` was `alive_matching=false`. Bound cumulative usage including prior KRW was `15467.93210375`, confirmed `15456.93132836`, remaining bound `34532.06789625`. The consumed-transition snapshot binds record SHA `d6eff42d…80656` and marker SHA `2a3f4196…3293a`.

This later point clarifies the sequence after the earlier `USER_EXECUTION_REQUIRED` status; it is not current state or permission to grant/use a lease. A read-only `git grep` of the new `origin/main` evidence found the expected digest `7cd34322…3df7` in both `input-integrity-deploy-20261204/actual-files/new-record.json` and `input-integrity-deploy-20261204/status.json`; the evidence tree contains only the repository fixture `handover-consumed-20261203-r1.from-read.json`, whose digest is `29021544…d5fb`. Neither reference file contains the missing raw predecessor bytes. A tree-name search found no separate copy of that raw file. The snapshot has no `/proc` command line and `transition_consumed.spec` does not contain the exact predecessor `handover-consumed` raw bytes/hash. The mismatch remains a hard acceptance blocker. Do not infer a current process/lease state or byte identity from this snapshot.

## Required read scope

1. Preserve and return exact raw bytes plus SHA-256 for the predecessor batch's `run-config.json`, `handover-record.json`, `handover-approval.used.json`, `handover-consumed.json`, `01-DYNAMIC-94/observer-config.json`, `pid.txt`, `01-DYNAMIC-94/phase.json`, HOLD/error/watchdog files, `lease-granted.json`, and every marker in the predecessor block directory. Return the complete directory listing so added or missing files remain visible.
2. For the already-existing `pair94-cont-20261204-r1`, return exact bytes/listing for `run-config.json`, `transition-record.json`, any approval/consumption/receipt files, observer config, PID/phase, HOLD/error/watchdog, `lease-granted.json`, and all block markers. Do not create any missing artifact. If a file is absent, report absent; if unreadable, report read failure.
3. At one timestamped snapshot, read the current backend/source/image/boot, monitor pin, #94 execution epoch/mode/status/order IDs, #203 status, actual lease status (read only), all relevant controller/monitor/watchdog process identities and `/proc` command-line state, DB positions (OPEN/CLOSING), pending orders, fills, unsettled and cleanup-pending counts, and cumulative BUY plus fees/remaining cap. Permission errors, stale evidence, unknown owner, and missing fields must stay unknown/fail-closed rather than becoming zero or dead.
4. Bind the observation to the timestamp, observer process/source hash, source/image/boot/pin, session start epoch, query/script hash, and complete raw-file SHA-256 manifest. Do not merge separate timestamps into one snapshot.

## Material mismatch that blocks acceptance

The preserved 12-04 transition record pins predecessor `handover_consumed_sha256=7cd34322cdc1481f6d7d5a225bd7ffe49c4a86c402ece5c9661658f4da7f3df7`. The repository's `transition-r9-20261203/fixtures/handover-consumed-20261203-r1.from-read.json` raw bytes hash to `29021544b969a37b3cdde8a8eed08d58a5d66fd38e24e77942dbe73a3c1ed5fb`, so that fixture is not byte evidence for the referenced file. Do not normalize/re-serialize either file, replace a marker, or bypass the check. Acceptance needs the exact raw predecessor bytes matching the pinned digest, or an explicit fail-closed finding that they are unavailable.

## Command/source boundary

Use only the separate observation batch's already-approved read-only command and its pinned script/hash. The developer branch contains no new SSH command and did not execute a server query. Before any read, that batch must verify the command/script pin against its reviewed runbook and report the exact command, exit status, timestamp, and output hashes. No start/stop/restart/configure/lease-grant/lease-renewal/order/deploy/cron/Telegram action is in scope.
