"""Property-based and differential tests for WeldComplianceASC v1.1.0 (eth-tester / py-evm)."""
import json, sys
from hypothesis import given, settings, strategies as st, HealthCheck
from web3 import Web3, EthereumTesterProvider
from web3.exceptions import ContractLogicError
from eth_tester.exceptions import TransactionFailed

w3 = Web3(EthereumTesterProvider())
tester = w3.provider.ethereum_tester
acc = w3.eth.accounts
OWNER, C2, C3, GW, CERT, OUT = acc[0], acc[1], acc[2], acc[3], acc[4], acc[5]
import os
j = json.load(open(os.environ.get('CONTRACT_JSON','v11.json')))
key = [k for k in j['contracts'] if k.endswith(':WeldComplianceASC')][0]
abi = j['contracts'][key]['abi']; abi = json.loads(abi) if isinstance(abi,str) else abi
binc = '0x'+j['contracts'][key]['bin']
b32 = lambda s: Web3.keccak(text=s)
WPS, WPS2 = b32('WPS-1'), b32('WPS-2')
MINPRE, MAXINT, MINH, MAXH, MINNDT = 1000, 2500, 0, 800, 100   # degC x10, % RH x10
tx = w3.eth.contract(abi=abi, bytecode=binc).constructor(WPS, MINPRE, MAXINT, MINH, MAXH, MINNDT).transact({'from': OWNER})
c = w3.eth.contract(address=w3.eth.get_transaction_receipt(tx).contractAddress, abi=abi)
DAY = 86400
def reverts(fn):
    try: fn(); return False
    except (ContractLogicError, TransactionFailed, ValueError): return True
def now(): return w3.eth.get_block('latest').timestamp
def tt(ts): tester.time_travel(ts); tester.mine_block()
results = []
def ok(name, cond):
    results.append((name, bool(cond))); print(('PASS ' if cond else 'FAIL ') + name)

# ---- setup roles and credentials
c.functions.addGateway(GW).transact({'from': OWNER})
c.functions.addCertifier(CERT).transact({'from': OWNER})
c.functions.addCouncilMember(C2).transact({'from': OWNER}); c.functions.addCouncilMember(C3).transact({'from': OWNER})
T0 = now()
A, B, Cn, D = b32('welderA'), b32('welderB'), b32('welderNone'), b32('welderNoScope')
EQ, EQ_UNCAL = b32('EQ1'), b32('EQ-uncal')
c.functions.registerWelder(A, T0 + 3*365*DAY).transact({'from': OWNER})        # three-year route
c.functions.registerWelder(B, T0 + 100*DAY).transact({'from': OWNER})
c.functions.registerWelder(D, T0 + 3*365*DAY).transact({'from': OWNER})
for w in (A, B): c.functions.setScope(w, WPS, True).transact({'from': OWNER})
c.functions.setCalibration(EQ, T0 + 5*365*DAY).transact({'from': OWNER})
CONF = 180*DAY

def oracle(ts, welder, equip, wps, pre, inter, hum, thr):
    """Reference model of the specification (revised Algorithm 1), in the same check order."""
    if wps not in thr: return (False, b'WPS_UNKNOWN')
    cred = {A: (T0 + 3*365*DAY, T0), B: (T0 + 100*DAY, T0), D: (T0 + 3*365*DAY, T0)}.get(welder)
    if cred is None: return (False, b'CERT_NOT_FOUND')
    exp, conf = cred
    if ts > exp: return (False, b'CERT_EXPIRED')
    if ts > conf + CONF: return (False, b'CONFIRMATION_LAPSED')
    if not (welder in (A, B) and wps == WPS): return (False, b'SCOPE_NOT_QUALIFIED')
    if equip != EQ: return (False, b'CALIBRATION_EXPIRED')
    mp, mi, mh = thr[wps]
    if pre < mp: return (False, b'PREHEAT_BELOW_MIN')
    if inter > mi: return (False, b'INTERPASS_ABOVE_MAX')
    if hum > mh: return (False, b'HUMIDITY_HIGH')
    return (True, b'COMPLIANT')
strip = lambda b: bytes(b).rstrip(b'\x00')
THR = {WPS: (MINPRE, MAXINT, MAXH)}

PRE = st.one_of(st.integers(0, 3000), st.sampled_from([MINPRE-1, MINPRE, MINPRE+1]))
INT = st.one_of(st.integers(0, 4000), st.sampled_from([MAXINT-1, MAXINT, MAXINT+1]))
HUM = st.one_of(st.integers(0, 1500), st.sampled_from([MAXH-1, MAXH, MAXH+1]))
# ---- T1 differential test of checkCompliance in three time phases
@settings(max_examples=80, deadline=None, suppress_health_check=list(HealthCheck))
@given(st.sampled_from([A, B, Cn, D]), st.sampled_from([EQ, EQ_UNCAL]), st.sampled_from([WPS, WPS2]),
       PRE, INT, HUM)
def diff(welder, equip, wps, pre, inter, hum):
    got = c.functions.checkCompliance(welder, equip, wps, pre, inter, hum).call()
    exp = oracle(now(), welder, equip, wps, pre, inter, hum, THR)
    assert (got[0], strip(got[1])) == exp, (welder.hex()[:6], got, exp)
for label, day in (('day 10: all credentials valid', 10), ('day 150: B expired, A confirmed', 150), ('day 200: A confirmation lapsed', 200)):
    tt(T0 + day*DAY)
    try: diff(); ok(f'T1 differential vs reference model ({label})', True)
    except AssertionError as e: ok(f'T1 differential vs reference model ({label}) :: {e}', False)

# ---- T1b deterministic boundary table (welder A, calibrated equipment, valid WPS): each threshold alone
tt(T0 + 220*DAY); c.functions.confirmWelder(A).transact({'from': OWNER})
cases = [((MINPRE, MAXINT, MAXH), (True, b'COMPLIANT')), ((MINPRE-1, MAXINT, MAXH), (False, b'PREHEAT_BELOW_MIN')),
         ((MINPRE, MAXINT+1, MAXH), (False, b'INTERPASS_ABOVE_MAX')), ((MINPRE, MAXINT, MAXH+1), (False, b'HUMIDITY_HIGH')),
         ((MINPRE, MAXINT, 0), (True, b'COMPLIANT')), ((MINPRE-1, MAXINT+1, MAXH+1), (False, b'PREHEAT_BELOW_MIN'))]
okb = True
for (pre, inter, hum), exp in cases:
    g = c.functions.checkCompliance(A, EQ, WPS, pre, inter, hum).call()
    okb &= (g[0], strip(g[1])) == exp
ok('T1b deterministic boundary table: each threshold alone flips the result with the right reason code', okb)

# ---- T1c calibration expiry is evaluated against block time
EQ3 = b32('EQ3'); c.functions.setCalibration(EQ3, now() + 10*DAY).transact({'from': OWNER})
g1 = c.functions.checkCompliance(A, EQ3, WPS, MINPRE, MAXINT, MAXH).call()
tt(now() + 11*DAY); c.functions.confirmWelder(A).transact({'from': OWNER})
g2 = c.functions.checkCompliance(A, EQ3, WPS, MINPRE, MAXINT, MAXH).call()
ok('T1c calibration expiry: compliant before, CALIBRATION_EXPIRED after the expiry date', g1[0] is True and (g2[0], strip(g2[1])) == (False, b'CALIBRATION_EXPIRED'))
ok('T1d setCalibration rejects a past expiry', reverts(lambda: c.functions.setCalibration(EQ3, now() - 1).transact({'from': OWNER})))

# ---- T2 recordWeld re-evaluates compliance (cannot be caller-supplied) and stores the right reason
@settings(max_examples=40, deadline=None, suppress_health_check=list(HealthCheck))
@given(PRE, INT, HUM)
def rec(pre, inter, hum):
    exp = oracle(now() + 2, A, EQ, WPS, pre, inter, hum, THR)
    # Welder A confirmed at day 220 (not in the static oracle table): evaluate manually
    ref_ok = (pre >= MINPRE and inter <= MAXINT and hum <= MAXH)
    seq = c.functions.weldSequence(EQ).call()
    h = c.functions.recordWeld(A, EQ, WPS, pre, inter, hum, b32('batch'), b'\x00'*32).transact({'from': GW})
    wid = Web3.solidity_keccak(['bytes32','bytes32','uint256'], [A, EQ, seq])
    p = c.functions.getPassport(wid).call()
    comp, reason = p[14], strip(p[15])
    exp_reason = (b'COMPLIANT' if ref_ok else (b'PREHEAT_BELOW_MIN' if pre < MINPRE else (b'INTERPASS_ABOVE_MAX' if inter > MAXINT else b'HUMIDITY_HIGH')))
    assert comp == ref_ok and reason == exp_reason, (pre, inter, hum, comp, reason, exp_reason)
    assert p[13] == seq
try: rec(); ok('T2 recordWeld re-evaluates compliance; stored flag and reason match the specification', True)
except AssertionError as e: ok(f'T2 recordWeld re-evaluation :: {e}', False)

# ---- T3 weldID uniqueness and sequence monotonicity
ids = set(); good = True
for i in range(25):
    seq = c.functions.weldSequence(EQ).call()
    c.functions.recordWeld(A, EQ, WPS, 1200, 2000, 500, b32('b'), b'\x00'*32).transact({'from': GW})
    wid = Web3.solidity_keccak(['bytes32','bytes32','uint256'], [A, EQ, seq])
    good &= wid not in ids and c.functions.weldSequence(EQ).call() == seq + 1
    ids.add(wid)
ok('T3 weldIDs unique and per-equipment sequence strictly increments over 25 records', good)

# ---- T4 access control and NDT one-time write
wid0 = Web3.solidity_keccak(['bytes32','bytes32','uint256'], [A, EQ, 0])
ok('T4a recordWeld reverts for owner, registrar, certifier and outsider (gateway-only)',
   all(reverts(lambda a=a: c.functions.recordWeld(A, EQ, WPS, 1200, 2000, 500, b32('b'), b'\x00'*32).transact({'from': a})) for a in (OWNER, CERT, OUT, C2)))
ok('T4b attachNDT reverts for non-certifier', reverts(lambda: c.functions.attachNDT(wid0, b32('ndt'), True, 'cid').transact({'from': OUT})))
ok('T4c attachNDT reverts for unknown weld', reverts(lambda: c.functions.attachNDT(b32('nope'), b32('ndt'), True, 'cid').transact({'from': CERT})))
ok('T4d attachNDT reverts for zero hash', reverts(lambda: c.functions.attachNDT(wid0, b'\x00'*32, True, 'cid').transact({'from': CERT})))
c.functions.attachNDT(wid0, b32('ndt'), True, 'cid').transact({'from': CERT})
ok('T4e second attachNDT reverts (one-time write)', reverts(lambda: c.functions.attachNDT(wid0, b32('ndt2'), True, 'cid2').transact({'from': CERT})))

# ---- T5 finalization only for compliant weld with passing NDT; rejected NDT leaves it unfinalized; repair links to parent
fin_ok = True
for comp_params, passed in ((True, True), (True, False), (False, True), (False, False)):
    seq = c.functions.weldSequence(EQ).call()
    pre = 1200 if comp_params else 100
    c.functions.recordWeld(A, EQ, WPS, pre, 2000, 500, b32('b'), b'\x00'*32).transact({'from': GW})
    wid = Web3.solidity_keccak(['bytes32','bytes32','uint256'], [A, EQ, seq])
    c.functions.attachNDT(wid, b32('n'+str(seq)), passed, 'cid').transact({'from': CERT})
    fin_ok &= (c.functions.isFinalized(wid).call() == (comp_params and passed))
ok('T5a isFinalized is true only for compliant weld with a passing NDT result', fin_ok)
bad = Web3.solidity_keccak(['bytes32','bytes32','uint256'], [A, EQ, c.functions.weldSequence(EQ).call()-3])  # compliant, NDT rejected
c.functions.recordWeld(A, EQ, WPS, 1200, 2000, 500, b32('b'), bad).transact({'from': GW})
rid = Web3.solidity_keccak(['bytes32','bytes32','uint256'], [A, EQ, c.functions.weldSequence(EQ).call()-1])
ok('T5b repair record links to its parent weld', c.functions.getPassport(rid).call()[3] == bad)
ok('T5c recordWeld reverts for a non-existent parent', reverts(lambda: c.functions.recordWeld(A, EQ, WPS, 1200, 2000, 500, b32('b'), b32('ghost')).transact({'from': GW})))

# ---- T6 governance: quorum of three distinct council members; threshold update takes effect per WPS
rcpt = w3.eth.wait_for_transaction_receipt(c.functions.proposeThresholds(WPS2, 900, 2300, 0, 700, 100).transact({'from': OWNER}))
pid = c.events.GovernanceProposalSubmitted().process_receipt(rcpt)[0]['args']['proposalID']
ok('T6a unknown WPS before quorum', c.functions.thresholds(WPS2).call()[5] is False)
c.functions.signProposal(pid).transact({'from': C2})
ok('T6b still undefined after two signatures', c.functions.thresholds(WPS2).call()[5] is False)
ok('T6c same signer cannot sign twice', reverts(lambda: c.functions.signProposal(pid).transact({'from': C2})))
ok('T6d non-council cannot sign or propose', reverts(lambda: c.functions.signProposal(pid).transact({'from': OUT})) and reverts(lambda: c.functions.proposeThresholds(WPS2, 1,1,1,1,1).transact({'from': OUT})))
ok('T6e unknown proposal ID reverts', reverts(lambda: c.functions.signProposal(b32('ghost')).transact({'from': C3})))
c.functions.signProposal(pid).transact({'from': C3})
t = c.functions.thresholds(WPS2).call()
ok('T6f third distinct signature executes and sets the WPS thresholds', t[0] == 900 and t[1] == 2300 and t[3] == 700 and t[5] is True)
ok('T6g executed proposal cannot be signed again', reverts(lambda: c.functions.signProposal(pid).transact({'from': OWNER})))
ok('T6h update of WPS-2 does not change WPS-1', c.functions.thresholds(WPS).call()[0] == MINPRE)

# ---- T7 credential bounds and confirmation
ok('T7a registerWelder accepts 3 years + 30 days', not reverts(lambda: c.functions.registerWelder(b32('w3'), now() + 3*365*DAY + 29*DAY).transact({'from': OWNER})))
ok('T7b registerWelder rejects beyond 3 years + 30 days', reverts(lambda: c.functions.registerWelder(b32('w4'), now() + 3*365*DAY + 40*DAY).transact({'from': OWNER})))
ok('T7c registerWelder rejects a past expiry', reverts(lambda: c.functions.registerWelder(b32('w5'), now() - 1).transact({'from': OWNER})))
ok('T7d confirmWelder rejects an unregistered welder', reverts(lambda: c.functions.confirmWelder(b32('unreg')).transact({'from': OWNER})))
ok('T7e confirmWelder rejected for an expired credential (welder B)', reverts(lambda: c.functions.confirmWelder(B).transact({'from': OWNER})))
ok('T7f non-registrar cannot register, confirm, set scope or calibration',
   all(reverts(f) for f in (lambda: c.functions.registerWelder(b32('x'), now()+DAY).transact({'from': OUT}),
                              lambda: c.functions.confirmWelder(A).transact({'from': OUT}),
                              lambda: c.functions.setScope(A, WPS, True).transact({'from': OUT}),
                              lambda: c.functions.setCalibration(EQ, 0).transact({'from': OUT}))))

# ---- T8 ownership: two-step transfer
c.functions.transferOwnership(OUT).transact({'from': OWNER})
ok('T8a pending owner cannot act before accepting', reverts(lambda: c.functions.addGateway(OUT).transact({'from': OUT})))
ok('T8b only the pending owner can accept', reverts(lambda: c.functions.acceptOwnership().transact({'from': C2})))
c.functions.acceptOwnership().transact({'from': OUT})
ok('T8c ownership transferred', c.functions.owner().call() == OUT)

fails = [n for n, p in results if not p]
print(f'\n{len(results)-len(fails)}/{len(results)} checks passed')
json.dump(results, open('results_v11.json','w'))
sys.exit(1 if fails else 0)
