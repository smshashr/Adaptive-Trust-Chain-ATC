#!/bin/bash
cd "$(dirname "$0")"
# Requires besu-25.10.0 (Java 21) unpacked here and networkFiles/ generated with:
#   besu operator generate-blockchain-config --config-file=qbftConfigFile.json --to=networkFiles --private-key-file-name=key
# The five accounts in qbft_test_accounts.json are throwaway test keys prefunded in qbftConfigFile.json.
B=./besu-25.10.0/bin/besu
export BESU_OPTS="-Xmx700m"
i=0
for k in networkFiles/keys/*; do
  d=node$i; rm -rf $d; mkdir -p $d/data; cp $k/key $d/data/key
  i=$((i+1))
done
common="--genesis-file=networkFiles/genesis.json --min-gas-price=0 --host-allowlist=* --profile=ENTERPRISE --sync-mode=FULL --data-storage-format=FOREST"
nohup $B --data-path=node0/data $common --p2p-port=30303 --rpc-http-enabled --rpc-http-port=8545 --rpc-http-api=ETH,NET,QBFT,TXPOOL,WEB3 > node0.log 2>&1 &
sleep 25
ENODE=$(curl -s -X POST --data '{"jsonrpc":"2.0","method":"net_enode","params":[],"id":1}' -H 'Content-Type: application/json' localhost:8545 | python3 -c "import sys,json;print(json.load(sys.stdin)['result'])")
echo "enode $ENODE"
for j in 1 2 3; do
  nohup $B --data-path=node$j/data $common --bootnodes=$ENODE --p2p-port=$((30303+j)) --rpc-http-enabled --rpc-http-port=$((8545+j)) --rpc-http-api=ETH,NET,QBFT > node$j.log 2>&1 &
done
