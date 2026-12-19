# Changelog

Contract versions are written with a `v` (v1.2.0); archive releases without (2.0.0). See VERSIONS.md for every DOI.

## Archive release 2.0.0 (December 2026)

Reference archive for the article. Adds the source and tests of every contract version, which earlier archive releases did not contain.

### Contract v1.2.0 (new)
- Records are written per pass. Each record names its joint (`jointID`) and pass number and stores the minimum and maximum temperature at the start of the pass. NDT results attach to the joint; a joint is finalized only if every pass is compliant and the NDT result passed.
- `recordWeld` evaluates compliance at the signed issue time of the permissive the pass followed (`permitIssuedAt`), within a 12 h recording window (issue time at most 60 s ahead of block time), and stores the permit hash and nonce. Each permit can be used once. Thresholds keep every version; credentials, scope, and calibration keep the time of the last change and the previous value. Records outside the window are `OUTSIDE_RECORD_WINDOW`; records whose state at issue time cannot be resolved are `STATE_UNRESOLVED`. Both are stored as non-compliant.
- Supervised fallback: the welding coordinator requests a window of at most 24 h for one station, the inspection body countersigns it, and passes welded under it are recorded by the coordinator with `ledgerVerified = false`.
- No owner key. Every role change, including council membership, needs the 3-of-n council quorum; the council cannot shrink below the quorum.
- Tests: `tests/test_v12.py` (57 checks, all pass); `tests/mutate_v12.py` (16 injected defects, all detected); Slither: no high- or medium-severity findings.

### Tests of earlier contract versions
- `tests/mutate_v11.py` (new): eight injected defects for contract v1.1.0, all detected by `tests/test_v11.py` (33 checks).
- `tests/test_orig_defects.py`: labels aligned with discrepancies D1–D6 of the article; adds the check of D6 (calibration flag never expires) and reports the owner-key quorum issue as L1.
- Slither results for all three contract versions in `results/` (no high-severity findings; one medium-severity finding in contract v1.0.0, an uninitialized local variable in `_executeProposal` without effect).
- Repository metadata: `CITATION.cff` and `.zenodo.json` updated to archive release 2.0.0.
- Gas and QBFT measurements: `measurements/v1.2.0/`.

### Interlock logic (Algorithm 2, second revision)
- Step 4 distinguishes a new payload, the same payload read again (same nonce and content; accepted only within the reuse bound `K_REUSE` cycles, never a lock) and a replay (older nonce, or same nonce with different content; Hard Lock).
- Step 3b also rejects payloads dated more than `EPS_SYNC` ahead of the PLC clock and withholds the permissive on a clock alarm.
- `interlock/atc_model_check.py` checks three versions of the logic (V0 as first published, V1 first revision, V2 second revision): 12,288 transitions each, invariants I1–I7, findings F1–F5.

## Archive release 1.2.0 (5 December 2026)
State-space check of the first revision and gas and QBFT measurements of contract v1.1.0. No contract source or tests (contract v1.1.0 is included in archive release 2.0.0).

## Archive release 1.1.0 (12 October 2026)
Simulators, Monte Carlo script, and scenario models. Also an interim revision of contract v1.0.0 with Hardhat tests, which the article does not describe; superseded by contract v1.1.0 (included in archive release 2.0.0).

## Archive release 1.0.0 (2 October 2026)
Contract v1.0.0 and the first version of the Monte Carlo simulator.

Zenodo record 10.5281/zenodo.23322427 (13 October 2026, `atc-prototype.zip`) is a superseded prototype snapshot that the article does not cite.
