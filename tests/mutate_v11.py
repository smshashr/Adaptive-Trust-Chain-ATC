"""Injected defects (mutation testing) for WeldComplianceASC contract v1.1.0: each mutant must make test_v11.py fail.
Run:  SOL=$A/contracts/WeldComplianceASC_v1.1.0.sol SOLC=solc TESTS=$A/tests python3 mutate_v11.py   (writes mutation_results_v11.json)"""
import subprocess, json, os
SOL = os.environ.get('SOL', '../contracts/WeldComplianceASC_v1.1.0.sol'); SOLC = os.environ.get('SOLC', 'solc')
src = open(SOL).read()
os.makedirs('mut11', exist_ok=True)
M = [
 ('M1 preheat < becomes <=', 'if (preheatTemp < t.minPreheatTemp)', 'if (preheatTemp <= t.minPreheatTemp)'),
 ('M2 interpass > becomes >=', 'if (interpassT  > t.maxInterpassTemp)', 'if (interpassT  >= t.maxInterpassTemp)'),
 ('M3 scope check removed', 'if (!qualificationScope[welderRef][wpsID])                 return (false, REASON_SCOPE);', ''),
 ('M4 humidity check removed', 'if (humidity    > t.maxHumidity)                           return (false, REASON_HUMIDITY);', ''),
 ('M5 recordWeld opened to any caller', ') external onlyGateway returns (bytes32 weldID) {', ') external returns (bytes32 weldID) {'),
 ('M6 NDT re-attachment allowed', 'require(!sp.ndtAttached,            "ATC: NDT already attached");', ''),
 ('M7 quorum lowered to two', 'if (p.signatureCount >= MIN_SIGNATORIES) {', 'if (p.signatureCount >= 2) {'),
 ('M8 confirmation check removed', 'if (block.timestamp > w.lastConfirmation + CONFIRMATION_INTERVAL) return (false, REASON_CONFIRMATION);', ''),
]
out = []
for name, a, b in M:
    assert src.count(a) == 1, name
    open('mut11/m.sol', 'w').write(src.replace(a, b))
    r = subprocess.run(SOLC + ' --combined-json abi,bin mut11/m.sol > mut11/m.json', shell=True, capture_output=True, text=True)
    if r.returncode: out.append((name, 'compile error')); print(name, 'COMPILE', r.stderr[:200]); continue
    env = dict(os.environ, CONTRACT_JSON=os.path.abspath('mut11/m.json'))
    t = subprocess.run(['python3', os.path.join(os.environ.get('TESTS', os.path.dirname(os.path.abspath(__file__))), 'test_v11.py')],
                       env=env, capture_output=True, text=True, timeout=1800, cwd=os.path.abspath('mut11'))
    fails = [l[5:] for l in t.stdout.splitlines() if l.startswith('FAIL')]
    killed = t.returncode != 0
    by = fails[0][:70] if fails else ('crash: ' + (t.stderr.strip().splitlines() or ['?'])[-1][:70])
    out.append((name, 'killed' if killed else 'SURVIVED', by if killed else ''))
    print(out[-1], flush=True)
json.dump(out, open('mutation_results_v11.json', 'w'), indent=1)
print(sum(o[1] == 'killed' for o in out), 'of', len(out), 'killed')
