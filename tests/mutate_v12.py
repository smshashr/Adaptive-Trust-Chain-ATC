import subprocess, json, sys, os
SOL = os.environ.get('SOL', '../contracts/WeldComplianceASC_v1.2.0.sol'); SOLC = os.environ.get('SOLC', 'solc')
src = open(SOL).read()
os.makedirs('mut', exist_ok=True)
M = [
 ('M1 preheat < becomes <=', 'if (minStartTemp < t.minPreheatTemp)', 'if (minStartTemp <= t.minPreheatTemp)'),
 ('M2 interpass > becomes >=', 'if (maxStartTemp > t.maxInterpassTemp)', 'if (maxStartTemp >= t.maxInterpassTemp)'),
 ('M3 humidity check removed', 'if (humidity     > t.maxHumidity)          return (false, REASON_HUMIDITY);', ''),
 ('M4 recordWeld evaluates at block time', '(ok, reason) = _evaluateAt(p.welderRef, p.equipmentID, p.wpsID, p.minStartTemp, p.maxStartTemp, p.humidity, at);', '(ok, reason) = _evaluateAt(p.welderRef, p.equipmentID, p.wpsID, p.minStartTemp, p.maxStartTemp, p.humidity, block.timestamp);'),
 ('M5 permit reuse check removed', 'require(!permitUsed[p.permitHash], "ATC: permit already used");', ''),
 ('M6 fallback second-party check removed', 'require(msg.sender != f.coordinator, "ATC: second party required");', ''),
 ('M7 quorum lowered to two', 'if (p.signatureCount >= MIN_SIGNATORIES) {', 'if (p.signatureCount >= 2) {'),
 ('M8 council-size floor removed', '_setRole(p.role, p.account, p.grant);\n                require(councilSize >= MIN_SIGNATORIES, "ATC: council below quorum");', '_setRole(p.role, p.account, p.grant);'),
 ('M9 credential history ignored', 'else if (w.prevRegisteredAt <= at) exp = w.prevExpiry;      // 0 if never registered before\n        else return (false, 0, 0);', ''),
 ('M10 scope history ignored', 'if (s.changedAt <= at)     return (true, s.covered);', 'return (true, s.covered);'),
 ('M11 pass order not enforced', 'require(p.passNo == j.passCount + 1, "ATC: pass out of order");', ''),
 ('M12 finalization ignores non-compliant passes', 'j.passCount > 0 && j.nonCompliantPasses == 0 && j.ndtAttached', 'j.passCount > 0 && j.ndtAttached'),
 ('M13 confirmation checked at block time', 'if (at > conf + CONFIRMATION_INTERVAL)', 'if (block.timestamp > conf + CONFIRMATION_INTERVAL)'),
 ('M14 fallback passes marked as verified', 'return _store(p, ok, reason, p.permitIssuedAt, false, fallbackID);', 'return _store(p, ok, reason, p.permitIssuedAt, true, fallbackID);'),
 ('M15 record window not enforced', '&& block.timestamp <= p.permitIssuedAt + MAX_RECORD_DELAY) {', ') {'),
 ('M16 calibration history ignored', 'if (c.setAt <= at)     return (true, c.expiry);', 'return (true, c.expiry);'),
]
out = []
for name, a, b in M:
    assert src.count(a) == 1, name
    open('mut/m.sol', 'w').write(src.replace(a, b))
    r = subprocess.run(SOLC + ' --optimize --combined-json abi,bin mut/m.sol > mut/m.json', shell=True, capture_output=True, text=True)
    if r.returncode: out.append((name, 'compile error')); print(name, 'COMPILE', r.stderr[:200]); continue
    env = dict(os.environ, CONTRACT_JSON='mut/m.json', RESULT_JSON='mut/r.json')
    t = subprocess.run(['python3', os.path.join(os.environ.get('TESTS', os.path.dirname(os.path.abspath(__file__))), 'test_v12.py')], env=env, capture_output=True, text=True, timeout=600)
    fails = [l[5:] for l in t.stdout.splitlines() if l.startswith('FAIL')]
    killed = t.returncode != 0
    by = fails[0][:70] if fails else ('crash: ' + (t.stderr.strip().splitlines() or ['?'])[-1][:70])
    out.append((name, 'killed' if killed else 'SURVIVED', by if killed else ''))
    print(out[-1], flush=True)
json.dump(out, open('mutation_results_v12.json', 'w'), indent=1)
print(sum(o[1] == 'killed' for o in out), 'of', len(out), 'killed')
