# Versions of the contract and of the archive releases

Two kinds of labels are used and are never mixed:

- **Contract versions** of the WeldComplianceASC smart contract are written with a `v`: **v1.0.0, v1.1.0, v1.2.0**.
- **Archive releases** (Zenodo releases of this repository) are written without a `v`: **1.0.0, 1.1.0, 1.2.0, 2.0.0**.

The article ("Blockchain in cyber-physical production: a smart-contract framework for weld certification and digital product passports in green hydrogen infrastructure", Frontiers in Blockchain) cites archive release 2.0.0 as its reference archive and describes contract v1.2.0 in Algorithm 1.

## Contract versions

| Contract | File in this archive | Described in the article | Status |
|---|---|---|---|
| v1.0.0 | `contracts/WeldComplianceASC_v1.0.0.sol` | Section 4.3, discrepancies D1–D6 (Supplementary Table S4) | First public version; superseded |
| v1.1.0 | `contracts/WeldComplianceASC_v1.1.0.sol` | Supplementary Tables S4 and S5 (earlier measurements) | Superseded by v1.2.0 |
| v1.2.0 | `contracts/WeldComplianceASC_v1.2.0.sol` | Algorithm 1, Sections 3.2.3 and 4.3, Supplementary Tables S4 and S5 | Current |

## Archive releases

| Archive release | DOI | Contents |
|---|---|---|
| 1.0.0 | https://doi.org/10.5281/zenodo.23107641 | Contract v1.0.0; first version of the Monte Carlo simulator and the Streamlit interface |
| 1.1.0 | https://doi.org/10.5281/zenodo.23325469 | Simulators, Monte Carlo script, scenario models (Supplementary Notes S1 and S2). Also contains an interim revision of contract v1.0.0 with Hardhat tests (reason codes such as `DID_INVALID`, two-thirds council quorum, `revokeWelder`). The article does not describe that interim contract; contract v1.1.0 supersedes it. The file name `Adaptive-Trust-Chain-ATC-v1.1.0.zip` refers to the archive release, not to contract v1.1.0. |
| 1.2.0 | https://doi.org/10.5281/zenodo.24862026 | State-space check of the first revision; gas and QBFT measurements of contract v1.1.0. **Contains no contract source or tests.** |
| 2.0.0 | https://doi.org/10.5281/zenodo.25428400 | This archive: source and tests of contracts v1.0.0, v1.1.0, and v1.2.0; state-space check of all three versions of the interlock logic; gas and QBFT scripts and raw results for v1.1.0 and v1.2.0; this file. GitHub tag `archive-2.0.0`. |

Zenodo record https://doi.org/10.5281/zenodo.23322427 (published 13 October 2026, `atc-prototype.zip`, Zenodo version label "v4", which is not a contract version) is a prototype snapshot. It is superseded by archive releases 1.1.0 to 2.0.0 and not cited in the article.

The GitHub repository https://github.com/smshashr/Adaptive-Trust-Chain-ATC holds the same content as archive release 2.0.0 under the tag `archive-2.0.0`. The repository tag `archive-2.0.0` names archive release 2.0.0; contract versions are only ever written with a `v`, and no repository tag or release uses the form `v1.x.x`.
