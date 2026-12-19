"""Property-based, differential and scenario tests for WeldComplianceASC contract v1.2.0 (eth-tester / py-evm).
Run:  solc --optimize --combined-json abi,bin WeldComplianceASC_v1.2.0.sol > v12.json ; python3 test_v12.py
"""
import json, os, random
from hypothesis import given, settings, strategies as st, HealthCheck
from web3 import Web3, EthereumTesterProvider
from web3.exceptions import ContractLogicError
from eth_tester.exceptions import TransactionFailed

w3 = Web3(EthereumTesterProvider())
tester = w3.provider.ethereum_tester
acc = w3.eth.accounts
C1, C2, C3, C4, REG, CERT, GW, COORD, OUT, BOTH = acc[:10]
j = json.load(open(os.environ.get('CONTRACT_JSON', 'v12.json')))
key = [k for k in j['contracts'] if k.endswith(':WeldComplianceASC')][0]
abi = j['contracts'][key]['abi']; abi = json.loads(abi) if isinstance(abi, str) else abi
binc = '0x' + j['contracts'][key]['bin']
b32 = lambda s: Web3.keccak(text=s)
Z = b'\x00' * 32
WPS, WPS2 = b32('WPS-1'), b32('WPS-2')
MINPRE, MAXINT, MAXH = 1000, 2500, 800
THR0 = (MINPRE, MAXINT, 0, MAXH, 100)
DAY = 86400
strip = lambda b: bytes(b).rstrip(b'\x00')
def reverts(fn):
    try: fn(); return False
    except (ContractLogicError, TransactionFailed, ValueError): return True
def now(): return w3.eth.get_block('latest').timestamp
def tt(ts): tester.time_travel(ts); tester.mine_block()
def ts_of(h): return w3.eth.get_block(w3.eth.get_transaction_receipt(h).blockNumber).timestamp
results = []
def ok(name, cond):
    results.append((name, bool(cond))); print(('PASS ' if cond else 'FAIL ') + name, flush=True)

def deploy(gateways=(GW,), certifiers=(CERT, BOTH), coordinators=(COORD, BOTH)):
    tx = w3.eth.contract(abi=abi, bytecode=binc).constructor(
        [C1, C2, C3], [REG], list(certifiers), list(gateways), list(coordinators), WPS, THR0).transact({'from': C1})
    return w3.eth.contract(address=w3.eth.get_transaction_receipt(tx).contractAddress, abi=abi)

c = deploy()
def quorum(fn_propose, proposer=C1, signers=(C2, C3)):
    r = w3.eth.wait_for_transaction_receipt(fn_propose.transact({'from': proposer}))
    pid = c.events.ProposalSubmitted().process_receipt(r)[0]['args']['proposalID']
    hs = [c.functions.signProposal(pid).transact({'from': s}) for s in signers]
    return pid, hs

# ───────────── reference model with full history ─────────────
class Ref:
    def __init__(s, t_deploy):
        s.thr = {WPS: [(t_deploy, (MINPRE, MAXINT, MAXH))]}
        s.reg = {}; s.conf = {}; s.scope = {}; s.cal = {}
    @staticmethod
    def at_(hist, at):            # value in force at `at`, and number of changes after `at`
        v = None; later = 0
        for t, x in hist:
            if t <= at: v = x
            else: later += 1
        return v, later
    def evaluate(s, welder, eq, wps, pre, inter, hum, at):
        th, _ = s.at_(s.thr.get(wps, []), at)
        if th is None: return (False, b'WPS_UNKNOWN')
        exp, l1 = s.at_(s.reg.get(welder, []), at)
        conf, l2 = s.at_(s.conf.get(welder, []), at)
        if l1 >= 2 or l2 >= 2: return (False, b'STATE_UNRESOLVED')
        if not exp: return (False, b'CERT_NOT_FOUND')
        if at > exp: return (False, b'CERT_EXPIRED')
        if at > (conf or 0) + 180 * DAY: return (False, b'CONFIRMATION_LAPSED')
        cov, l3 = s.at_(s.scope.get((welder, wps), []), at)
        if l3 >= 2: return (False, b'STATE_UNRESOLVED')
        if not cov: return (False, b'SCOPE_NOT_QUALIFIED')
        ce, l4 = s.at_(s.cal.get(eq, []), at)
        if l4 >= 2: return (False, b'STATE_UNRESOLVED')
        if at > (ce or 0): return (False, b'CALIBRATION_EXPIRED')
        mp, mi, mh = th
        if pre < mp: return (False, b'PREHEAT_BELOW_MIN')
        if inter > mi: return (False, b'INTERPASS_ABOVE_MAX')
        if hum > mh: return (False, b'HUMIDITY_HIGH')
        return (True, b'COMPLIANT')

dep_ts = now()
ref = Ref(dep_ts)
def register(wl, exp):
    h = c.functions.registerWelder(wl, exp).transact({'from': REG}); t = ts_of(h)
    ref.reg.setdefault(wl, []).append((t, exp)); ref.conf.setdefault(wl, []).append((t, t))
def confirm(wl):
    h = c.functions.confirmWelder(wl).transact({'from': REG}); t = ts_of(h); ref.conf.setdefault(wl, []).append((t, t))
def scope(wl, wps, cov):
    h = c.functions.setScope(wl, wps, cov).transact({'from': REG}); ref.scope.setdefault((wl, wps), []).append((ts_of(h), cov))
def calib(eq, exp):
    h = c.functions.setCalibration(eq, exp).transact({'from': REG}); ref.cal.setdefault(eq, []).append((ts_of(h), exp))
def set_thr(wps, pre, inter, hum):
    _, hs = quorum(c.functions.proposeThresholds(wps, (pre, inter, 0, hum, 100)))
    ref.thr.setdefault(wps, []).append((ts_of(hs[-1]), (pre, inter, hum)))

T0 = now()
A, B, N, D = b32('welderA'), b32('welderB'), b32('welderNone'), b32('welderNoScope')
EQ, EQX = b32('EQ1'), b32('EQ-uncal')
register(A, T0 + 3 * 365 * DAY); register(B, T0 + 100 * DAY); register(D, T0 + 3 * 365 * DAY)
scope(A, WPS, True); scope(B, WPS, True)
calib(EQ, T0 + 5 * 365 * DAY)

_seq = [0]
def pin(welder, eq, wps, pre, inter, hum, issued, joint=None, passno=1, parent=Z, permit=None, nonce=None):
    _seq[0] += 1
    joint = joint or b32('joint-%d' % _seq[0])
    permit = permit or b32('permit-%d' % _seq[0])
    return (joint, passno, welder, eq, wps, pre, inter, hum, b32('batch'), parent, permit, nonce or _seq[0], issued)

PRE = st.one_of(st.integers(0, 3000), st.sampled_from([MINPRE - 1, MINPRE, MINPRE + 1]))
INT = st.one_of(st.integers(0, 4000), st.sampled_from([MAXINT - 1, MAXINT, MAXINT + 1]))
HUM = st.one_of(st.integers(0, 1500), st.sampled_from([MAXH - 1, MAXH, MAXH + 1]))

# ───────────── T1 differential checkCompliance in three time phases ─────────────
@settings(max_examples=60, deadline=None, suppress_health_check=list(HealthCheck))
@given(st.sampled_from([A, B, N, D]), st.sampled_from([EQ, EQX]), st.sampled_from([WPS, WPS2]), PRE, INT, HUM)
def diff(welder, eq, wps, pre, inter, hum):
    got = c.functions.checkCompliance(welder, eq, wps, pre, inter, hum).call()
    exp = ref.evaluate(welder, eq, wps, pre, inter, hum, now())
    assert (got[0], strip(got[1])) == exp, (got, exp)
for label, day in (('day 10: all valid', 10), ('day 150: B expired', 150), ('day 200: A confirmation lapsed', 200)):
    tt(T0 + day * DAY)
    try: diff(); ok(f'T1 checkCompliance equals the reference model ({label})', True)
    except AssertionError as e: ok(f'T1 checkCompliance ({label}) :: {e}', False)

# ───────────── T1b boundary table ─────────────
tt(T0 + 220 * DAY); confirm(A)
cases = [((MINPRE, MAXINT, MAXH), (True, b'COMPLIANT')), ((MINPRE - 1, MAXINT, MAXH), (False, b'PREHEAT_BELOW_MIN')),
         ((MINPRE, MAXINT + 1, MAXH), (False, b'INTERPASS_ABOVE_MAX')), ((MINPRE, MAXINT, MAXH + 1), (False, b'HUMIDITY_HIGH')),
         ((MINPRE - 1, MAXINT + 1, MAXH + 1), (False, b'PREHEAT_BELOW_MIN'))]
okb = all((lambda g: (g[0], strip(g[1])) == e)(c.functions.checkCompliance(A, EQ, WPS, *v).call()) for v, e in cases)
ok('T1b boundary table: each threshold alone flips the result with the right reason code', okb)

EQ3 = b32('EQ3'); calib(EQ3, now() + 10 * DAY)
g1 = c.functions.checkCompliance(A, EQ3, WPS, MINPRE, MAXINT, MAXH).call()
tt(now() + 11 * DAY)
g2 = c.functions.checkCompliance(A, EQ3, WPS, MINPRE, MAXINT, MAXH).call()
ok('T1c calibration expiry: compliant before, CALIBRATION_EXPIRED after', g1[0] and strip(g2[1]) == b'CALIBRATION_EXPIRED')
ok('T1d setCalibration rejects a past expiry', reverts(lambda: c.functions.setCalibration(EQ3, now() - 1).transact({'from': REG})))
confirm(A)

# ───────────── T2 recordWeld re-evaluates compliance at the permit issue time ─────────────
@settings(max_examples=30, deadline=None, suppress_health_check=list(HealthCheck))
@given(PRE, INT, HUM)
def rec(pre, inter, hum):
    issued = now()
    p = pin(A, EQ, WPS, pre, inter, hum, issued)
    c.functions.recordWeld(p).transact({'from': GW})
    r = c.functions.getPass(p[0], 1).call()
    exp = ref.evaluate(A, EQ, WPS, pre, inter, hum, issued)
    assert (r[13], strip(r[14])) == exp and r[11] == issued and r[9] == p[10] and r[10] == p[11] and r[15] is True, (r, exp)
try: rec(); ok('T2 recordWeld: outcome, reason, permit hash and nonce match the specification; caller cannot supply the outcome', True)
except AssertionError as e: ok(f'T2 recordWeld :: {e}', False)

# ───────────── T3 per-pass records ─────────────
J = b32('multi-pass-joint'); t = now()
for n, (lo, hi) in enumerate([(1200, 1250), (1500, 2100), (1600, 2400)], start=1):
    c.functions.recordWeld(pin(A, EQ, WPS, lo, hi, 300, now(), joint=J, passno=n)).transact({'from': GW})
jt = c.functions.getJoint(J).call()
recs = [c.functions.getPass(J, n).call() for n in (1, 2, 3)]
ok('T3a three passes of one joint are stored as three records with their own start temperatures',
   jt[2] == 3 and [r[5] for r in recs] == [1200, 1500, 1600] and [r[6] for r in recs] == [1250, 2100, 2400])
ok('T3b pass numbers must be consecutive', reverts(lambda: c.functions.recordWeld(pin(A, EQ, WPS, 1500, 2000, 300, now(), joint=J, passno=5)).transact({'from': GW})))
ok('T3c a joint cannot change WPS between passes', reverts(lambda: c.functions.recordWeld(pin(A, EQ, WPS2, 1500, 2000, 300, now(), joint=J, passno=4)).transact({'from': GW})))
ok('T3d a new joint must start at pass 1', reverts(lambda: c.functions.recordWeld(pin(A, EQ, WPS, 1500, 2000, 300, now(), passno=2)).transact({'from': GW})))
p_used = pin(A, EQ, WPS, 1500, 2000, 300, now())
c.functions.recordWeld(p_used).transact({'from': GW})
ok('T3e a permit hash can be used for one record only', reverts(lambda: c.functions.recordWeld(pin(A, EQ, WPS, 1500, 2000, 300, now(), permit=p_used[10])).transact({'from': GW})))
ok('T3f a record without a permit hash is rejected', reverts(lambda: c.functions.recordWeld(pin(A, EQ, WPS, 1500, 2000, 300, now(), permit=Z)).transact({'from': GW})))

# ───────────── T4 access control ─────────────
pp = pin(A, EQ, WPS, 1500, 2000, 300, now())
ok('T4a recordWeld only by a gateway', all(reverts(lambda a=a: c.functions.recordWeld(pp).transact({'from': a})) for a in (C1, REG, CERT, COORD, OUT)))
ok('T4b credential functions only by a registrar', all(reverts(lambda a=a: c.functions.registerWelder(b32('x'), now() + DAY).transact({'from': a})) for a in (C1, GW, CERT, OUT)))
ok('T4c attachNDT only by a certifier', reverts(lambda: c.functions.attachNDT(J, b32('n'), True, 'cid').transact({'from': GW})))
ok('T4d proposals only by council members', reverts(lambda: c.functions.proposeThresholds(WPS, THR0).transact({'from': OUT})))
ok('T4e the contract has no owner key and no unilateral role functions',
   not any(f.get('name') in ('owner', 'transferOwnership', 'addGateway', 'addCouncilMember', 'addCertifier', 'addRegistrar') for f in abi))

# ───────────── T5 NDT and joint finalization ─────────────
c.functions.attachNDT(J, b32('ndt-J'), True, 'bafyJ').transact({'from': CERT})
ok('T5a joint with three compliant passes and a passing NDT is finalized', c.functions.isFinalized(J).call())
ok('T5b NDT can be attached once', reverts(lambda: c.functions.attachNDT(J, b32('n2'), True, 'c').transact({'from': CERT})))
ok('T5c no pass can be added after the joint is inspected', reverts(lambda: c.functions.recordWeld(pin(A, EQ, WPS, 1500, 2000, 300, now(), joint=J, passno=4)).transact({'from': GW})))
J2 = b32('joint-with-bad-pass')
c.functions.recordWeld(pin(A, EQ, WPS, 1500, 2000, 300, now(), joint=J2, passno=1)).transact({'from': GW})
c.functions.recordWeld(pin(A, EQ, WPS, 1500, MAXINT + 50, 300, now(), joint=J2, passno=2)).transact({'from': GW})
c.functions.attachNDT(J2, b32('ndt-J2'), True, 'bafy').transact({'from': CERT})
ok('T5d one non-compliant pass prevents finalization even with a passing NDT', not c.functions.isFinalized(J2).call() and c.functions.getJoint(J2).call()[3] == 1)
J3 = b32('joint-ndt-fail'); c.functions.recordWeld(pin(A, EQ, WPS, 1500, 2000, 300, now(), joint=J3)).transact({'from': GW})
c.functions.attachNDT(J3, b32('ndt-J3'), False, 'bafy').transact({'from': CERT})
ok('T5e a failed NDT prevents finalization', not c.functions.isFinalized(J3).call())
ok('T5f a repair must reference an existing joint', reverts(lambda: c.functions.recordWeld(pin(A, EQ, WPS, 1500, 2000, 300, now(), parent=b32('none'))).transact({'from': GW})))
c.functions.recordWeld(pin(A, EQ, WPS, 1500, 2000, 300, now(), joint=b32('repair-J3'), parent=J3)).transact({'from': GW})
ok('T5g a repair joint referencing the failed joint is accepted', c.functions.getJoint(b32('repair-J3')).call()[1] == J3)

# ───────────── T6 threshold governance ─────────────
r = w3.eth.wait_for_transaction_receipt(c.functions.proposeThresholds(WPS, (1100, MAXINT, 0, MAXH, 100)).transact({'from': C1}))
pid = c.events.ProposalSubmitted().process_receipt(r)[0]['args']['proposalID']
c.functions.signProposal(pid).transact({'from': C2})
ok('T6a two signatures do not change the thresholds', c.functions.currentThresholds(WPS).call()[0] == MINPRE)
ok('T6b a member cannot sign twice', reverts(lambda: c.functions.signProposal(pid).transact({'from': C2})))
h = c.functions.signProposal(pid).transact({'from': C3}); ref.thr[WPS].append((ts_of(h), (1100, MAXINT, MAXH)))
ok('T6c the third signature executes the change and adds a threshold version',
   c.functions.currentThresholds(WPS).call()[0] == 1100 and c.functions.thresholdVersions(WPS).call() == 2)
ok('T6d an executed proposal cannot be signed again', reverts(lambda: c.functions.signProposal(pid).transact({'from': C1})))

# ───────────── T7 role governance and council membership ─────────────
_, _ = quorum(c.functions.proposeRoleChange(1, C4, True))
ok('T7a a council member is added only through the quorum', c.functions.hasRole(1, C4).call() and c.functions.councilSize().call() == 4)
_, _ = quorum(c.functions.proposeRoleChange(1, C4, False))
ok('T7b a council member is removed through the quorum', not c.functions.hasRole(1, C4).call() and c.functions.councilSize().call() == 3)
r = w3.eth.wait_for_transaction_receipt(c.functions.proposeRoleChange(1, C3, False).transact({'from': C1}))
pid = c.events.ProposalSubmitted().process_receipt(r)[0]['args']['proposalID']
c.functions.signProposal(pid).transact({'from': C2})
ok('T7c the council cannot shrink below the quorum', reverts(lambda: c.functions.signProposal(pid).transact({'from': C3})))
GW2 = OUT
_, _ = quorum(c.functions.proposeRoleChange(4, GW2, True))
ok('T7d a gateway is granted only through the quorum', c.functions.hasRole(4, GW2).call())
_, _ = quorum(c.functions.proposeRoleChange(4, GW2, False))
ok('T7e a revoked gateway cannot record', reverts(lambda: c.functions.recordWeld(pin(A, EQ, WPS, 1500, 2000, 300, now())).transact({'from': GW2})))
ok('T7f deployment with fewer than three council members is rejected',
   reverts(lambda: w3.eth.contract(abi=abi, bytecode=binc).constructor([C1, C2], [REG], [CERT], [GW], [COORD], WPS, THR0).transact({'from': C1})))

# ───────────── T8 evaluation at the permit issue time (state changes between permit and record) ─────────────
EQ8, W8 = b32('EQ8'), b32('welder8'); calib(EQ8, now() + 300 * DAY); register(W8, now() + 2 * 365 * DAY); scope(W8, WPS, True)
tt(now() + 179 * DAY + 23 * 3600)        # confirmation of W8 lapses in about one hour
issued = now()
tt(now() + 2 * 3600)                     # recorded two hours later, after the lapse
p8 = pin(W8, EQ8, WPS, 1500, 2000, 300, issued)
c.functions.recordWeld(p8).transact({'from': GW}); r8 = c.functions.getPass(p8[0], 1).call()
ok('T8a confirmation lapsing between permit and record: evaluated at issue time (compliant)', r8[13] and r8[11] == issued)
ok('T8b the same pass with a permit issued after the lapse is non-compliant',
   strip(c.functions.checkCompliance(W8, EQ8, WPS, 1500, 2000, 300).call()[1]) == b'CONFIRMATION_LAPSED')
confirm(W8)
issued = now(); tt(now() + 600); calib(EQ8, 0)               # calibration revoked after the permit
p = pin(W8, EQ8, WPS, 1500, 2000, 300, issued); c.functions.recordWeld(p).transact({'from': GW})
ok('T8c calibration revoked after the permit: record compliant at issue time', c.functions.getPass(p[0], 1).call()[13])
p = pin(W8, EQ8, WPS, 1500, 2000, 300, now()); c.functions.recordWeld(p).transact({'from': GW})
ok('T8d permit issued after the revocation: CALIBRATION_EXPIRED', strip(c.functions.getPass(p[0], 1).call()[14]) == b'CALIBRATION_EXPIRED')
calib(EQ8, now() + 300 * DAY)
issued = now(); tt(now() + 600); set_thr(WPS, 1600, MAXINT, MAXH)     # threshold raised after the permit
p = pin(W8, EQ8, WPS, 1500, 2000, 300, issued); c.functions.recordWeld(p).transact({'from': GW})
ok('T8e threshold raised after the permit: evaluated against the thresholds in force at issue time',
   c.functions.getPass(p[0], 1).call()[13] and not c.functions.checkCompliance(W8, EQ8, WPS, 1500, 2000, 300).call()[0])
issued = now(); tt(now() + 600); scope(W8, WPS, False)
p = pin(W8, EQ8, WPS, 1700, 2000, 300, issued); c.functions.recordWeld(p).transact({'from': GW})
ok('T8f scope withdrawn after the permit: compliant at issue time', c.functions.getPass(p[0], 1).call()[13])
scope(W8, WPS, True)
issued = now(); tt(now() + 600); calib(EQ8, now() + 100 * DAY); calib(EQ8, now() + 200 * DAY)
p = pin(W8, EQ8, WPS, 1700, 2000, 300, issued); c.functions.recordWeld(p).transact({'from': GW})
ok('T8g two changes of one object after the permit: STATE_UNRESOLVED, stored as non-compliant',
   strip(c.functions.getPass(p[0], 1).call()[14]) == b'STATE_UNRESOLVED' and not c.functions.getPass(p[0], 1).call()[13])
issued = now(); tt(now() + 13 * 3600)
p = pin(W8, EQ8, WPS, 1700, 2000, 300, issued); c.functions.recordWeld(p).transact({'from': GW})
ok('T8h a record later than the 12 h window is kept as OUTSIDE_RECORD_WINDOW, never compliant',
   strip(c.functions.getPass(p[0], 1).call()[14]) == b'OUTSIDE_RECORD_WINDOW')
p = pin(W8, EQ8, WPS, 1700, 2000, 300, now() + 3600); c.functions.recordWeld(p).transact({'from': GW})
ok('T8i a permit dated more than 60 s ahead of block time is OUTSIDE_RECORD_WINDOW', strip(c.functions.getPass(p[0], 1).call()[14]) == b'OUTSIDE_RECORD_WINDOW')

# ───────────── T9 random histories: on-chain evaluation at issue time equals the full-history reference ─────────────
rng = random.Random(7)
W9, EQ9 = b32('welder9'), b32('EQ9'); register(W9, now() + 3 * 365 * DAY); scope(W9, WPS, True); calib(EQ9, now() + 400 * DAY)
mism = []; n9 = 0
for k in range(60):
    issued = now()
    tt(now() + rng.randint(60, 3 * 3600))
    for _ in range(rng.choice([0, 0, 1, 1, 2])):
        act = rng.choice(['conf', 'scope', 'cal', 'reg', 'thr'])
        if act == 'conf': confirm(W9)
        elif act == 'scope': scope(W9, WPS, rng.random() < .7)
        elif act == 'cal': calib(EQ9, rng.choice([0, now() + rng.randint(1, 400) * DAY]))
        elif act == 'reg': register(W9, now() + rng.randint(30, 900) * DAY)
        else: set_thr(WPS, rng.choice([1400, 1500, 1600, 1800]), rng.choice([2200, 2500]), MAXH)
        tt(now() + rng.randint(60, 1800))
    pre, inter, hum = rng.randint(1300, 1900), rng.randint(1800, 2600), rng.randint(200, 900)
    p = pin(W9, EQ9, WPS, pre, inter, hum, issued); c.functions.recordWeld(p).transact({'from': GW})
    g = c.functions.getPass(p[0], 1).call(); e = ref.evaluate(W9, EQ9, WPS, pre, inter, hum, issued)
    n9 += 1
    if (g[13], strip(g[14])) != e: mism.append((k, g[13], strip(g[14]), e))
    if rng.random() < .15: tt(now() + rng.randint(10, 60) * DAY)
ok(f'T9 {n9} random state histories: recorded outcome equals the full-history reference model', not mism)
if mism: print(mism[:5])

# ───────────── T10 supervised manual fallback ─────────────
EQF = b32('EQF'); calib(EQF, now() + 300 * DAY); confirm(A)
start = now()
r = w3.eth.wait_for_transaction_receipt(c.functions.requestFallback(EQF, start, start + 8 * 3600, b32('gateway outage')).transact({'from': COORD}))
fid = c.events.FallbackRequested().process_receipt(r)[0]['args']['fallbackID']
pf = pin(A, EQF, WPS, 1900, 2100, 300, now())   # within the thresholds left by T9
ok('T10a an unauthorized fallback window cannot be used', reverts(lambda: c.functions.recordFallbackPass(pf, fid).transact({'from': COORD})))
ok('T10b the gateway cannot authorize a fallback', reverts(lambda: c.functions.authorizeFallback(fid).transact({'from': GW})))
r2 = w3.eth.wait_for_transaction_receipt(c.functions.requestFallback(EQF, start, start + 3600, b32('x')).transact({'from': BOTH}))
fid2 = c.events.FallbackRequested().process_receipt(r2)[0]['args']['fallbackID']
ok('T10c the requesting coordinator cannot also authorize, even holding the certifier role', reverts(lambda: c.functions.authorizeFallback(fid2).transact({'from': BOTH})))
c.functions.authorizeFallback(fid).transact({'from': CERT}); tt(now() + 60)
c.functions.recordFallbackPass(pf, fid).transact({'from': COORD})
rf = c.functions.getPass(pf[0], 1).call()
ok('T10d a fallback pass is recorded by the coordinator, evaluated, and marked not ledger-verified', rf[13] and rf[15] is False and rf[16] == fid)
ok('T10e the gateway cannot write fallback passes', reverts(lambda: c.functions.recordFallbackPass(pin(A, EQF, WPS, 1700, 2000, 300, now()), fid).transact({'from': GW})))
ok('T10f a fallback pass at another station is rejected', reverts(lambda: c.functions.recordFallbackPass(pin(A, EQ, WPS, 1700, 2000, 300, now()), fid).transact({'from': COORD})))
ok('T10g a fallback pass outside the window is rejected', reverts(lambda: c.functions.recordFallbackPass(pin(A, EQF, WPS, 1700, 2000, 300, start + 9 * 3600), fid).transact({'from': COORD})))
ok('T10h a fallback window longer than 24 h is rejected', reverts(lambda: c.functions.requestFallback(EQF, start, start + 25 * 3600, b32('x')).transact({'from': COORD})))
ok('T10i joint counts its fallback passes', c.functions.getJoint(pf[0]).call()[4] == 1)

# ───────────── T11 credential validity routes ─────────────
ok('T11a three-year revalidation route accepted', not reverts(lambda: c.functions.registerWelder(b32('w3y'), now() + 3 * 365 * DAY).transact({'from': REG})))
ok('T11b validity beyond three years plus 30 days rejected', reverts(lambda: c.functions.registerWelder(b32('w4y'), now() + 4 * 365 * DAY).transact({'from': REG})))
ok('T11c confirmation of an unregistered welder rejected', reverts(lambda: c.functions.confirmWelder(b32('ghost')).transact({'from': REG})))

n_pass = sum(v for _, v in results)
print(f'\n{n_pass}/{len(results)} checks passed')
json.dump({'passed': n_pass, 'total': len(results), 'checks': results}, open(os.environ.get('RESULT_JSON', 'results_v12.json'), 'w'), indent=1)
raise SystemExit(0 if n_pass == len(results) else 1)
