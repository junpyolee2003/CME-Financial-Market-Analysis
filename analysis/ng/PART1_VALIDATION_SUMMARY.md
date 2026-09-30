# Part 1 Validation Summary

- Branch: `NG-Analysis`
- Upstream: `origin/NG-Analysis`
- Base commit: `669ad77f2d136cd1efe9f98fe9e353af3c642961`
- Frozen baseline SHA256 unchanged: `47f18f3b967aa6613370cec3ce1509b825167700f8eeb0ce4b5a03812d7d12bb`
- Historical signal range: `2009-11-02` to `2025-12-31`
- OOS 2026 excluded from relationship selection: yes
- NG explanatory-variable leakage: none (validated by predefined registry)
- Forward return paths: future valid NG rows, entry day excluded
- Overlapping regression covariance: HAC/Newey-West, maxlags = horizon - 1
- Evidence rows: `44`
- Figures: `9`
- Focused NG tests: `9 passed`
- Full existing test suite: `71 passed` (14 third-party Streamlit deprecation warnings)
- Interpretation: historical conditional / ex-post relationship evidence
