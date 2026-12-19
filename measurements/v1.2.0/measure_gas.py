"""Gas use of WeldComplianceASC contract v1.2.0 on a local EVM (eth-tester / py-evm).
Run:  solc --optimize --combined-json abi,bin WeldComplianceASC_v1.2.0.sol > v12.json ; python3 measure_gas.py
Writes gas_results.json. (The unoptimized build exceeds the 24,576-byte EIP-170 size limit and is not deployable.)"""
import json, os, statistics as S
from web3 import Web3, EthereumTesterProvider
w3 = Web3(EthereumTesterProvider()); t = w3.provider.ethereum_tester; acc = w3.eth.accounts
C1, C2, C3, REG, CERT, GW, COORD, NEW = acc[:8]
b = lambda s: Web3.keccak(text=s); DAY = 86400; Z = b'\0' * 32
j = json.load(open(os.environ.get('CONTRACT_JSON', 'v12.json')))
k = [x for x in j['contracts'] if x.endswith(':WeldComplianceASC')][0]
abi = j['contracts'][k]['abi']; abi = json.loads(abi) if isinstance(abi, str) else abi
bc = '0x' + j['contracts'][k]['bin']; WPS = b('WPS-1'); THR = (1000, 2500, 0, 800, 100)
tx = w3.eth.contract(abi=abi, bytecode=bc).constructor([C1, C2, C3], [REG], [CERT], [GW], [COORD], WPS, THR).transact({'from': C1})
rc = w3.eth.get_transaction_receipt(tx); c = w3.eth.contract(address=rc.contractAddress, abi=abi)
g = {'deploy': rc.gasUsed, 'bytecode_bytes': (len(bc) - 2) // 2}
def use(name, fn, frm):
    r = w3.eth.wait_for_transaction_receipt(fn.transact({'from': frm})); g.setdefault(name, []).append(r.gasUsed); return r
now = lambda: w3.eth.get_block('latest').timestamp
W, EQ = b('w'), b('eq')
use('registerWelder', c.functions.registerWelder(W, now() + 3 * 365 * DAY), REG)
use('confirmWelder', c.functions.confirmWelder(W), REG)
use('setScope', c.functions.setScope(W, WPS, True), REG)
use('setCalibration', c.functions.setCalibration(EQ, now() + 300 * DAY), REG)
n = [0]
def pin(joint, passno, lo, hi):
    n[0] += 1
    return (joint, passno, W, EQ, WPS, lo, hi, 300, b('batch'), Z, b('permit%d' % n[0]), n[0], now())
for i in range(10):
    use('recordWeld_pass1_compliant', c.functions.recordWeld(pin(b('J%d' % i), 1, 1500, 1600)), GW)
for i in range(10):
    use('recordWeld_pass2_compliant', c.functions.recordWeld(pin(b('J%d' % i), 2, 1500, 2000)), GW)
for i in range(10):
    use('recordWeld_pass1_noncompliant', c.functions.recordWeld(pin(b('N%d' % i), 1, 500, 2000)), GW)
for i in range(10):
    use('attachNDT', c.functions.attachNDT(b('J%d' % i), b('ndt%d' % i), True, 'bafy' + 'x' * 42), CERT)
r = use('proposeThresholds', c.functions.proposeThresholds(WPS, (1100, 2500, 0, 800, 100)), C1)
pid = c.events.ProposalSubmitted().process_receipt(r)[0]['args']['proposalID']
use('signProposal_2nd', c.functions.signProposal(pid), C2)
use('signProposal_3rd_executes_thresholds', c.functions.signProposal(pid), C3)
r = use('proposeRoleChange', c.functions.proposeRoleChange(1, NEW, True), C1)
pid = c.events.ProposalSubmitted().process_receipt(r)[0]['args']['proposalID']
use('signProposal_2nd_role', c.functions.signProposal(pid), C2)
use('signProposal_3rd_executes_role', c.functions.signProposal(pid), C3)
start = now()
r = use('requestFallback', c.functions.requestFallback(EQ, start, start + 8 * 3600, b('outage')), COORD)
fid = c.events.FallbackRequested().process_receipt(r)[0]['args']['fallbackID']
use('authorizeFallback', c.functions.authorizeFallback(fid), CERT)
t.time_travel(now() + 60); t.mine_block()
for i in range(5):
    use('recordFallbackPass', c.functions.recordFallbackPass(pin(b('F%d' % i), 1, 1500, 1600), fid), COORD)
g['checkCompliance_estimate'] = c.functions.checkCompliance(W, EQ, WPS, 1500, 2000, 300).estimate_gas()
out = {k: (int(S.median(v)) if isinstance(v, list) else v) for k, v in g.items()}
out['_note'] = 'contract v1.2.0, solc 0.8.20 --optimize (200 runs), py-evm via eth-tester; medians where repeated'
json.dump(out, open('gas_results.json', 'w'), indent=1); print(json.dumps(out, indent=1))
