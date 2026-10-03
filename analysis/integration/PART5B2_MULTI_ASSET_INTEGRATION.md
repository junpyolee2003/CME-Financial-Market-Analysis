# Part 5B-2 — Multi-Asset Research Integration

As of: 2026-10-03T15:16:00+09:00

All five assets now expose canonical component states with current operational data separated from historical evidence. FRED, EIA, and CFTC have real fetch/normalize/atomic-store/scheduler paths; real FRED and EIA smoke tests succeeded, and CFTC NQ succeeded. Actual futures prices and options remain provider/entitlement blocked and are never fabricated.

The Next.js asset workspace consumes canonical APIs, uses Apache-2.0 lightweight-charts for explicitly auxiliary continuous-futures charts, and keeps scenario probabilities, expected values, and trade recommendations absent. The calendar normalizes verified ALFRED release history, preserves source timezone plus KST, routes events without direction, and leaves consensus null.

Auto-update capable: 0 → 44. Hook-only: 38 → 10. Frozen NQ modified: false. Ready for Part 6 contract validation: true.
