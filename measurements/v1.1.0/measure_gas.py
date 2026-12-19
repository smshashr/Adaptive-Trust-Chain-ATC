import json, sys, statistics as S
from web3 import Web3, EthereumTesterProvider
w3=Web3(EthereumTesterProvider()); t=w3.provider.ethereum_tester; acc=w3.eth.accounts
OWNER,C2,C3,GW,CERT=acc[:5]; b=lambda s:Web3.keccak(text=s); DAY=86400
def run(path):
    j=json.load(open(path)); k=[x for x in j['contracts'] if x.endswith(':WeldComplianceASC')][0]
    abi=j['contracts'][k]['abi']; abi=json.loads(abi) if isinstance(abi,str) else abi
    bc='0x'+j['contracts'][k]['bin']; WPS=b('WPS-1')
    tx=w3.eth.contract(abi=abi,bytecode=bc).constructor(WPS,1000,2500,0,800,100).transact({'from':OWNER})
    rc=w3.eth.get_transaction_receipt(tx); c=w3.eth.contract(address=rc.contractAddress,abi=abi)
    g={'deploy':rc.gasUsed,'bytecode_bytes':(len(bc)-2)//2}
    def use(name,fn,frm=OWNER):
        r=w3.eth.wait_for_transaction_receipt(fn.transact({'from':frm})); g.setdefault(name,[]).append(r.gasUsed); return r
    c.functions.addGateway(GW).transact({'from':OWNER}); c.functions.addCertifier(CERT).transact({'from':OWNER})
    c.functions.addCouncilMember(C2).transact({'from':OWNER}); c.functions.addCouncilMember(C3).transact({'from':OWNER})
    now=w3.eth.get_block('latest').timestamp; W,EQ=b('w'),b('eq')
    use('registerWelder',c.functions.registerWelder(W,now+3*365*DAY)); use('confirmWelder',c.functions.confirmWelder(W))
    use('setScope',c.functions.setScope(W,WPS,True)); use('setCalibration',c.functions.setCalibration(EQ,now+300*DAY))
    ids=[]
    for i in range(10):
        r=use('recordWeld_compliant',c.functions.recordWeld(W,EQ,WPS,1500,2000,300,b('B%d'%i),b'\0'*32),GW)
    for i in range(10):
        use('recordWeld_noncompliant',c.functions.recordWeld(W,EQ,WPS,500,2000,300,b('N%d'%i),b'\0'*32),GW)
    wid=Web3.solidity_keccak(['bytes32','bytes32','uint256'],[W,EQ,0]) # may not match; fetch via event instead
    ev=c.events.WeldRecorded() if hasattr(c.events,'WeldRecorded') else None
    try:
        logs=ev.get_logs(from_block=0); wid=logs[0]['args']['weldID']
        use('attachNDT',c.functions.attachNDT(wid,b('ndt'),True,'bafy'+'x'*42),CERT)
    except Exception as e: g['attachNDT_err']=str(e)[:80]
    r=use('proposeThresholds',c.functions.proposeThresholds(WPS,1100,2500,0,800,100),C2)
    pid=c.events.GovernanceProposalSubmitted().process_receipt(r)[0]['args']['proposalID']
    use('signProposal_2nd',c.functions.signProposal(pid),C3)
    use('signProposal_3rd(exec)',c.functions.signProposal(pid),OWNER)
    g['checkCompliance_estimate']=c.functions.checkCompliance(W,EQ,WPS,1500,2000,300).estimate_gas()
    return {k:(int(S.median(v)) if isinstance(v,list) else v) for k,v in g.items()}
out={'optimized':run('v11.json'),'unoptimized':run('v11_noopt.json')}
json.dump(out,open('gas_results.json','w'),indent=1); print(json.dumps(out,indent=1))
