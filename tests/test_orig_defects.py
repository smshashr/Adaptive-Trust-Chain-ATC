"""Behavioural checks on contract v1.0.0 (archive release 1.0.0). D1-D6 are the discrepancies reported in
the article (Section 4.3, Supplementary Table S4); L1 is the owner-key quorum issue that contract v1.1.0 still had."""
import json
from web3 import Web3, EthereumTesterProvider
from web3.exceptions import ContractLogicError
from eth_tester.exceptions import TransactionFailed
w3 = Web3(EthereumTesterProvider()); tester = w3.provider.ethereum_tester
acc = w3.eth.accounts; OWNER, C2, C3, X = acc[0], acc[1], acc[2], acc[3]
j = json.load(open(__import__('os').environ.get('CONTRACT_JSON','orig.json'))); key=[k for k in j['contracts'] if k.endswith(':WeldComplianceASC')][0]
abi = j['contracts'][key]['abi']; abi = json.loads(abi) if isinstance(abi,str) else abi
tx = w3.eth.contract(abi=abi, bytecode='0x'+j['contracts'][key]['bin']).constructor(1000,2500,0,800,100).transact({'from':OWNER})
c = w3.eth.contract(address=w3.eth.get_transaction_receipt(tx).contractAddress, abi=abi)
b32 = lambda s: Web3.keccak(text=s); DAY=86400
def reverts(fn):
    try: fn(); return False
    except (ContractLogicError, TransactionFailed, ValueError): return True
now = lambda: w3.eth.get_block('latest').timestamp
W, EQ = b32('w'), b32('eq')
c.functions.registerWelder(W, now()+300*DAY).transact({'from':OWNER}); c.functions.setCalibration(EQ, True).transact({'from':OWNER})
res = {}
# D1: caller-supplied compliance flag is stored without re-evaluation
c.functions.recordWeld(W, EQ, 100, 9000, 9000, b32('b'), True).transact({'from':OWNER})   # preheat far below minimum, interpass/humidity far above
wid = Web3.solidity_keccak(['bytes32','bytes32','uint256'], [W, EQ, 0])
chk = c.functions.checkCompliance(W, EQ, 100, 9000, 9000).call()
res['D1 recordWeld stores caller flag: parameters fail checkCompliance but passport.compliant is TRUE'] = (chk[0] is False) and c.functions.getPassport(wid).call()[10] is True
# D2: denial event always reports PREHEAT, whatever the real reason
rc = w3.eth.wait_for_transaction_receipt(c.functions.recordWeld(W, EQ, 1500, 9000, 100, b32('b'), False).transact({'from':OWNER}))
ev = c.events.ComplianceDenied().process_receipt(rc)[0]['args']['failureReason'].rstrip(b'\x00')
res['D2 ComplianceDenied reason is always PREHEAT_BELOW_MIN (interpass was the real cause)'] = (ev == b'PREHEAT_BELOW_MIN') and c.functions.checkCompliance(W, EQ, 1500, 9000, 100).call()[1].rstrip(b'\x00') == b'INTERPASS_ABOVE_MAX'
# D3: a credential registrar (GSI/SLV role) can write weld records; there is no gateway role
res['D3 recordWeld is gated by the registrar role, not by a gateway identity'] = not reverts(lambda: c.functions.recordWeld(W, EQ, 1500, 2000, 100, b32('b'), True).transact({'from':OWNER}))
# D4: three-year ISO 9606-1 revalidation route is rejected
res['D4 registerWelder rejects a three-year expiry (2-year cap)'] = reverts(lambda: c.functions.registerWelder(b32('w3y'), now()+3*365*DAY).transact({'from':OWNER}))
# D5: thresholds are global, and neither six-monthly confirmation nor qualification scope is checked
names = {f.get('name') for f in abi}
cc = [f for f in abi if f.get('name') == 'checkCompliance'][0]
res['D5 thresholds are global (no WPS parameter in checkCompliance); no confirmation or scope function'] = (
    'wpsID' not in [i['name'] for i in cc['inputs']] and not ({'confirmWelder', 'setScope'} & names))
# D6: calibration is a Boolean flag that nothing expires
c.functions.setCalibration(EQ, True).transact({'from':OWNER})
tester.time_travel(now() + 10*365*DAY); tester.mine_block()
sc = [f for f in abi if f.get('name') == 'setCalibration'][0]
res['D6 calibration is a Boolean flag: still accepted ten years after it was set'] = (
    sc['inputs'][1]['type'] == 'bool' and c.functions.calibrationRegistry(EQ).call() is True)
# L1 (also present in contract v1.1.0): the owner key controls council membership, so one party
# controlling the owner key and three addresses can pass the 3-signature quorum alone
c.functions.addCouncilMember(C2).transact({'from':OWNER}); c.functions.addCouncilMember(C3).transact({'from':OWNER})
rc = w3.eth.wait_for_transaction_receipt(c.functions.proposeThresholdUpdate(b'minPreheatTemp'.ljust(32,b'\0'), 1).transact({'from':OWNER}))
pid = c.events.GovernanceProposalSubmitted().process_receipt(rc)[0]['args']['proposalID']
c.functions.signProposal(pid).transact({'from':C2}); c.functions.signProposal(pid).transact({'from':C3})
res['L1 owner-controlled addresses alone change a threshold through the 3-signature quorum'] = c.functions.thresholds().call()[0] == 1
for k,v in res.items(): print(('CONFIRMED ' if v else 'not reproduced ')+k)
json.dump(res, open(__import__('os').environ.get('RESULT_JSON','results_orig.json'),'w'), indent=1)
