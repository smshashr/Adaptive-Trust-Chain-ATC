# Adaptive Trust Chain (ATC): research archive 2.0.0

Code, tests, and raw results for the article "Blockchain in cyber-physical production: a smart-contract framework for weld certification and digital product passports in green hydrogen infrastructure" (Ashraf, Rahman, Noche, Gürpinar; Frontiers in Blockchain).

Contract versions (v1.0.0, v1.1.0, v1.2.0) and archive releases (1.0.0 … 2.0.0) are labeled separately; see **VERSIONS.md** for the mapping and every DOI, and **CHANGELOG.md** for what changed.

## Layout

| Folder | Contents |
|---|---|
| `contracts/` | WeldComplianceASC v1.0.0, v1.1.0, v1.2.0 (Solidity 0.8.20) |
| `tests/` | `test_orig_defects.py` (v1.0.0, D1–D6 and L1), `test_v11.py` (v1.1.0, 33 checks), `mutate_v11.py` (v1.1.0, 8 injected defects), `test_v12.py` (v1.2.0, 57 checks), `mutate_v12.py` (v1.2.0, 16 injected defects) |
| `interlock/` | `atc_model_check.py`: exhaustive state-space check of Algorithm 2 (three versions), with its output |
| `measurements/v1.1.0/`, `measurements/v1.2.0/` | Gas (local EVM) and QBFT (Hyperledger Besu) scripts and raw results |
| `measurements/network/` | Four-validator QBFT network configuration; the keys in `qbft_test_accounts.json` are throwaway test keys for a local network only |
| `analysis/` | `atc_weibull_recalibration.py`: relative-risk illustration (Table 6) |
| `results/v1.0.0/`, `results/v1.1.0/`, `results/v1.2.0/` | Test, mutation, and Slither results of each contract version |

The simulators, the Monte Carlo script, and the scenario models (Supplementary Notes S1 and S2) are in archive release 1.1.0 (https://doi.org/10.5281/zenodo.23325469).

## Requirements
Python 3.12+, `pip install web3 "eth-tester[py-evm]" hypothesis slither-analyzer`, solc 0.8.20 (static binary from the Solidity releases), and for the QBFT measurements Java 21 and Hyperledger Besu 25.10.0.

## Reproduce
Run from an empty working folder; paths are relative to the archive root `$A`.

```
solc --optimize --combined-json abi,bin $A/contracts/WeldComplianceASC_v1.2.0.sol > v12.json
solc --combined-json abi,bin $A/contracts/WeldComplianceASC_v1.1.0.sol > v11.json
solc --combined-json abi,bin $A/contracts/WeldComplianceASC_v1.0.0.sol > orig.json

python3 $A/tests/test_v12.py              # 57 checks, contract v1.2.0 (about 20 s)
SOL=$A/contracts/WeldComplianceASC_v1.2.0.sol SOLC=solc TESTS=$A/tests python3 $A/tests/mutate_v12.py   # 16 mutants (about 6 min)
python3 $A/tests/test_v11.py              # 33 checks, contract v1.1.0 (several minutes)
SOL=$A/contracts/WeldComplianceASC_v1.1.0.sol SOLC=solc TESTS=$A/tests python3 $A/tests/mutate_v11.py   # 8 mutants (about 30 min)
python3 $A/tests/test_orig_defects.py     # reproduces D1-D6 and L1 on contract v1.0.0
slither $A/contracts/WeldComplianceASC_v1.2.0.sol --solc /path/to/solc-0.8.20

python3 $A/interlock/atc_model_check.py   # 3 versions x 12,288 transitions

python3 $A/measurements/v1.2.0/measure_gas.py      # writes gas_results.json (expects v12.json)
# QBFT: copy measurements/network/* next to an unpacked besu-25.10.0, then
besu operator generate-blockchain-config --config-file=qbftConfigFile.json --to=networkFiles --private-key-file-name=key
./qbft_start_network.sh
ACCOUNTS=$A/measurements/network/qbft_test_accounts.json CONTRACT_JSON=v12.json python3 $A/measurements/v1.2.0/qbft_bench.py 600   # writes qbft_results.json
```

## Limits
Testing, not formal verification. The QBFT figures come from four validators on one host and exclude network delay between sites, the Oracle Gateway, the OPC UA link, and the PLC. The unoptimized build of contract v1.2.0 exceeds the 24,576-byte contract size limit; deploy the optimized build.

## License
MIT (see LICENSE).
