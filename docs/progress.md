# Progress log

## 2026-12-01 — Session 1: environment (step 0)

**Done**
- Installed Git 2.56.1, GitHub CLI 2.106.0, VS Code 1.148.0 (winget, user scope).
- Reused the existing Anaconda install (conda 25.11.1) instead of Miniconda; ran `conda init powershell`.
- Created conda env `bvf` (Python 3.12.16, conda-forge). Notable versions: pandas 3.1.2, lightgbm 4.7.0, scikit-learn 1.9.1.
- Verified Pyomo + HiGHS (`appsi_highs`) on a 2-variable LP (obj 12) and a small MILP (obj 20 vs. LP relaxation 21). Kept as `tests/test_solver.py`.
- Created the repository skeleton locally.

**Issues / notes**
- pandas 3.x is installed (copy-on-write and string dtype are defaults); keep this in mind when following older tutorials.

- Initial commit pushed to the public repo `tianzhaowuu/battery-value-france` (author: Tianzhao Wu, GitHub noreply email).

**Next**
- Verify the ENTSO-E API access procedure and the 15-minute day-ahead go-live date; test Energy-Charts as a fallback price source.
- Write `docs/model.md` (phase 1 battery model).
