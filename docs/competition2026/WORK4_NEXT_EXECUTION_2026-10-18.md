# Work4 next execution — 2026-10-18 (research-only)

This is an execution checklist, not evidence that desktop/Gold/WSL2 operations have been performed. Baseline remains **S0-S4 18/25**, models/strategies approved 0, G_INT3 BLOCKED, execution_permitted=false. No account, broker, live/DEMO order, credential, cloud deployment, or paid-resource operation is authorized. Preserve Draft PR #4 and the source/model/Gold branches.

## A. GitHub-only controls completed

- Added adversarial inventory tests in `tests/trading/bplus/test_work4_evidence_adversarial.py` to reject desktop self-attestation, separate claimed ext4/24h from independently verified reboot durability, and reject symlink/invalid ledger.
- The tests **do not** independently attest Windows ProgramGarden, ext4 host or Gold collection.
- Treat GitHub CI's per-commit conclusion as separate from user-host receipts. The untested host must never be upgraded from a CI result.

## B. Reproducible safe inventory (no network, only explicitly selected local inputs)

On an existing checkout of `axis-s0-s5-evidence-hardening-20261017`, first inspect `git status --short` and `git rev-parse HEAD`. Do not reset local uncommitted work. Run from the repository root with Python environment already configured:

```bash
python -m pytest -q tests/trading/bplus/test_work4_evidence_inventory.py tests/trading/bplus/test_work4_evidence_adversarial.py
python scripts/work4_evidence_inventory.py --out data/runtime/competition2026/work4_evidence_inventory_NEW.json
```

Choose a **nonexisting** output path each time. Without external evidence the expected classification is seven remaining blocked gates and zero promotions. Inspect the JSON and do not edit `docs/competition2026/s04/acceptance_results.json` merely to change the score.

## C. Inputs only a locally authorized operator can obtain

1. **Gold**: An authorized metadata-only `NewsItem`/Event export (not credentials, Telegram sessions, raw body or an arbitrary public snapshot). See `WORK4_GOLD_NEWS_LOCAL_EXPORT_AND_WSL2_PREP_2026-10-18.md`. On receipt, re-run the same inventory with `--gold-export PRIVATE_METADATA.jsonl`; review source timestamps, original receipt and revision chains. A successful metadata parse alone is **not** S3 PIT approval.
2. **Windows WSL2 ext4**: First check `wsl --list --verbose` in Windows; in Ubuntu run `findmnt -T "$HOME" -o TARGET,FSTYPE,SOURCE`. Work only in a new, private WSL home QA directory on ext4 and use `scripts/work3_host_acceptance.py` after reviewing its conditions. A 120s smoke is not 24h; a claimed 24h JSON is not independent reboot attestation. Do not reuse or delete a historical trading ledger.
3. **ProgramGarden Windows desktop**: Manually import one of the three locked NO_TRADE workflows into a fresh development-only workflow with scheduling off. Verify code-node output is RESEARCH/FLAT/quantity0/false and broker nodes, account requests and orders remain zero. Record actual SDK/app versions and hash in a new local receipt. SDK parity tests do not imply desktop import.
4. **LS clock/roll/macro**: Require the actual official provider interpretation of o3103 bar start/end, timezone/timediff, DST/date-specific session and roll evidence; require contemporary receipt/vintage custody for historical macro PIT. Do not infer these from retrospective 1m data or official document fetched much later.

## D. Stop conditions and next formal gate review

- On ambiguous times, absent first receipt, unreconciled revisions, missing independent OOS, mismatched hash, an unverified Windows executor or failed durability, record BLOCKED; never lift NO_TRADE.
- Required receipts: input/output SHA256, executed UTC and KST, code SHA, versions, environment/mount, measured elapsed time, per-check pass/fail, any failure and explicit nonapproval.
- Work3 reported 18 PASS / 7 blocked. Only independent review of additional *actual evidence* can change the formal 25-gate ledger.
- S5 independent forward observations and S6 operating readiness remain separately blocked despite offline engineering progress. No automatic order enablement on 2026-10-19.
