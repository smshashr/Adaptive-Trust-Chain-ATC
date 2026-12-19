import json, time, statistics as S, sys
from web3 import Web3
from eth_account import Account
w3=Web3(Web3.HTTPProvider('http://127.0.0.1:8545', request_kwargs={'timeout':60}))
from web3.middleware import ExtraDataToPOAMiddleware
w3.middleware_onion.inject(ExtraDataToPOAMiddleware, layer=0)
ks=[Account.from_key(k) for k in json.load(open('qbft_test_accounts.json'))]
OWNER,GW,CERT,C2,C3=ks
j=json.load(open(__import__('os').environ.get('CONTRACT_JSON','v11.json'))); k=[x for x in j['contracts'] if x.endswith(':WeldComplianceASC')][0]
abi=j['contracts'][k]['abi']; abi=json.loads(abi) if isinstance(abi,str) else abi; bc='0x'+j['contracts'][k]['bin']
CID=w3.eth.chain_id; b=lambda s:Web3.keccak(text=s)
nonces={a.address:w3.eth.get_transaction_count(a.address) for a in ks}
def send(acct, txf, gas=1_500_000, wait=True):
    tx=txf.build_transaction({'from':acct.address,'nonce':nonces[acct.address],'gas':gas,'gasPrice':0,'chainId':CID})
    nonces[acct.address]+=1
    raw=acct.sign_transaction(tx).raw_transaction
    t0=time.perf_counter(); h=w3.eth.send_raw_transaction(raw)
    if not wait: return h,t0
    r=w3.eth.wait_for_transaction_receipt(h, timeout=120, poll_latency=0.05); return r, time.perf_counter()-t0
C=w3.eth.contract(abi=abi,bytecode=bc)
WPS=b('WPS-1')
r,_=send(OWNER,C.constructor(WPS,1000,2500,0,800,100),gas=6_000_000); assert r.status==1
c=w3.eth.contract(address=r.contractAddress,abi=abi)
for f in [c.functions.addGateway(GW.address),c.functions.addCertifier(CERT.address),c.functions.addCouncilMember(C2.address),c.functions.addCouncilMember(C3.address)]:
    assert send(OWNER,f)[0].status==1
now=w3.eth.get_block('latest').timestamp; W,EQ=b('w'),b('eq')
for f in [c.functions.registerWelder(W,now+3*365*86400),c.functions.confirmWelder(W),c.functions.setScope(W,WPS,True),c.functions.setCalibration(EQ,now+300*86400)]:
    assert send(OWNER,f)[0].status==1
res={'client':'Hyperledger Besu 25.10.0','validators':4,'blockperiodseconds':2,'host':'single host, 2 vCPU, all nodes on localhost'}
# 1) read latency of checkCompliance via eth_call
fn=c.functions.checkCompliance(W,EQ,WPS,1500,2000,300)
for _ in range(20): fn.call()
lat=[]
for _ in range(500):
    t0=time.perf_counter(); out=fn.call(); lat.append((time.perf_counter()-t0)*1000)
assert out[0] is True
lat.sort(); res['checkCompliance_eth_call_ms']={'n':500,'mean':round(S.mean(lat),2),'median':round(S.median(lat),2),'p95':round(lat[int(.95*500)-1],2),'p99':round(lat[int(.99*500)-1],2),'max':round(lat[-1],2)}
# 2) inclusion latency recordWeld / attachNDT (sequential)
rl=[]; gas=[]; ids=[]
for i in range(40):
    r,dt=send(GW,c.functions.recordWeld(W,EQ,WPS,1500,2000,300,b('B%d'%i),b'\0'*32),gas=500_000); assert r.status==1
    rl.append(dt*1000); gas.append(r.gasUsed)
    ids.append(c.events.WeldRecorded().process_receipt(r)[0]['args']['weldID'])
al=[]; ag=[]
for i in range(20):
    r,dt=send(CERT,c.functions.attachNDT(ids[i],b('ndt%d'%i),True,'bafy'+'x'*42),gas=300_000); assert r.status==1
    al.append(dt*1000); ag.append(r.gasUsed)
def st(v): v=sorted(v); return {'n':len(v),'mean':round(S.mean(v),1),'median':round(S.median(v),1),'p95':round(v[int(.95*len(v))-1],1),'max':round(v[-1],1)}
res['recordWeld_inclusion_ms']=st(rl); res['recordWeld_gas_median']=int(S.median(gas))
res['attachNDT_inclusion_ms']=st(al); res['attachNDT_gas_median']=int(S.median(ag))
# 3) throughput: burst of N recordWeld
N=int(sys.argv[1]) if len(sys.argv)>1 else 600
start_block=w3.eth.block_number
txs=[]
t0=time.perf_counter()
for i in range(N):
    h,_=send(GW,c.functions.recordWeld(W,EQ,WPS,1500,2000,300,b('T%d'%i),b'\0'*32),gas=500_000,wait=False); txs.append(h)
t_sub=time.perf_counter()-t0
last=w3.eth.wait_for_transaction_receipt(txs[-1],timeout=600,poll_latency=0.1)
t_all=time.perf_counter()-t0
ok=sum(w3.eth.get_transaction_receipt(h).status for h in txs)
blocks=[w3.eth.get_block(n) for n in range(start_block+1,last.blockNumber+1)]
counts=[len(bk.transactions) for bk in blocks if len(bk.transactions)]
span=blocks[-1].timestamp-[bk for bk in blocks if len(bk.transactions)][0].timestamp+2
res['throughput_burst']={'submitted':N,'succeeded':ok,'submit_seconds':round(t_sub,1),'wall_seconds_to_last_receipt':round(t_all,1),
  'blocks_with_tx':len(counts),'max_tx_per_block':max(counts),'mean_tx_per_nonempty_block':round(S.mean(counts),1),
  'tx_per_s_wall':round(ok/t_all,1),'tx_per_s_block_time':round(ok/span,1),'block_gas_limit':blocks[-1].gasLimit}
json.dump(res,open('qbft_results.json','w'),indent=1); print(json.dumps(res,indent=1))
