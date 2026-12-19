"""
Exhaustive state-space check of the ASI-PLC compliance-bit logic (Algorithm 2).
Every combination of abstract inputs is enumerated from every reachable state, so the
results hold for the whole abstraction, not for samples.

Abstraction
  state  = (HardLock, SoftLock)
  inputs = heartbeat ok, HMAC ok, signature ok, nonce class, payload compliant,
           council reset requested, council signature ok, council-token nonce fresh,
           payload age within T_MAX_AGE (and not dated ahead of the PLC clock by more than the skew bound),
           payload bound to the local equipmentID / logged-in welderRef / selected wpsID,
           unchanged payload still within its reuse bound (PLC cycle counter since the last new nonce)
  nonce class = 'new'    (nonce > LastNonce)
                'repeat' (nonce = LastNonce and payload hash = LastPayloadHash: the same payload read again)
                'replay' (nonce < LastNonce, or nonce = LastNonce with different content)

Versions
  V0 as first published:            no age or binding check; any nonce <= LastNonce latches a Hard Lock
  V1 first revision (Steps 3b, 3c):  age and binding checks; any nonce <= LastNonce latches a Hard Lock
  V2 second revision (Step 4 split): an identical re-read is not a replay; it is accepted only within the
                                     reuse bound and never latches a lock; older nonces and same-nonce
                                     payloads with different content still latch a Hard Lock
"""
from itertools import product

NAMES = ["hb", "hmac", "sig", "nonce", "compliant", "reset", "adm_sig", "adm_nonce", "age_ok", "bind_ok", "reuse_ok"]
INPUTS = [dict(zip(NAMES, v)) for v in product([0, 1], [0, 1], [0, 1], ["new", "repeat", "replay"],
                                                 [0, 1], [0, 1], [0, 1], [0, 1], [0, 1], [0, 1], [0, 1])]

def step(state, d, version):
    hard, soft = state
    if not d["hb"]:                                    # Step 2: heartbeat
        return (hard, 1), 0
    soft = 0
    if not (d["hmac"] and d["sig"]):                   # Step 3: integrity -> Hard Lock
        return (1, soft), 0
    if version >= 1 and not d["age_ok"]:               # Step 3b: too old or dated ahead -> reject, no lock
        return (hard, soft), 0
    if version >= 1 and not d["bind_ok"]:              # Step 3c: other station / welder / WPS -> reject, no lock
        return (hard, soft), 0
    if version <= 1:                                   # Step 4 (V0, V1): nonce <= LastNonce -> Hard Lock
        if d["nonce"] != "new":
            return (1, soft), 0
    else:                                              # Step 4 (V2)
        if d["nonce"] == "replay":
            return (1, soft), 0
        if d["nonce"] == "repeat" and not d["reuse_ok"]:
            return (hard, soft), 0                     # unchanged payload past its reuse bound: withhold, no lock
    if hard:                                           # Step 5: council reset
        if d["reset"] and d["adm_sig"] and d["adm_nonce"]:
            hard = 0
        else:
            return (hard, soft), 0
    return (hard, soft), int(d["compliant"])           # Step 6

def check(version):
    res = {"transitions": 0, "violations": []}
    init = [(0, 0), (1, 0)]                            # HardLock restored from non-volatile memory or clear
    seen, frontier = set(init), list(init)
    while frontier:
        s = frontier.pop()
        for d in INPUTS:
            s2, bit = step(s, d, version)
            res["transitions"] += 1
            if s2 not in seen:
                seen.add(s2); frontier.append(s2)
            v = lambda name: res["violations"].append((name, s, d))
            # I1 safety: bit => heartbeat, both signatures, an acceptable nonce, compliant payload, no Hard Lock after the step
            if bit and not (d["hb"] and d["hmac"] and d["sig"] and d["nonce"] != "replay" and d["compliant"] and s2[0] == 0):
                v("I1")
            # I2 persistence: Hard Lock before the step and no valid reset => bit FALSE
            if s[0] and not (d["reset"] and d["adm_sig"] and d["adm_nonce"]) and bit:
                v("I2")
            # I3 detection: heartbeat ok and bad signature => Hard Lock latched
            if d["hb"] and not (d["hmac"] and d["sig"]) and s2[0] != 1:
                v("I3")
            if version >= 1:
                # I4 freshness and binding: bit => payload within its age and bound to this station, welder, procedure
                if bit and not (d["age_ok"] and d["bind_ok"]):
                    v("I4")
            if version >= 2:
                # I5 bounded reuse: an unchanged payload permits only within its reuse bound
                if bit and d["nonce"] == "repeat" and not d["reuse_ok"]:
                    v("I5")
                # I6 no nuisance lock: an authentic, unchanged payload read again never latches a Hard Lock
                if d["hb"] and d["hmac"] and d["sig"] and d["nonce"] == "repeat" and s[0] == 0 and s2[0] == 1:
                    v("I6")
                # I7 replay detection: an authentic, fresh, bound payload with an older nonce latches a Hard Lock
                if d["hb"] and d["hmac"] and d["sig"] and d["age_ok"] and d["bind_ok"] and d["nonce"] == "replay" and s2[0] != 1:
                    v("I7")
    res["states"] = sorted(seen)
    return res

LABEL = {0: "V0 as first published", 1: "V1 first revision (Steps 3b, 3c)", 2: "V2 second revision (Step 4 split, reuse bound)"}
summary = {}
for ver in (0, 1, 2):
    r = check(ver)
    kinds = sorted({x[0] for x in r["violations"]})
    summary[ver] = (r["transitions"], kinds)
    print(f"\n=== {LABEL[ver]} ===")
    print("reachable states (HardLock, SoftLock):", r["states"])
    print("transitions checked:", r["transitions"])
    print("invariant violations:", kinds if kinds else "none")

def run(d_over, version, state=(0, 0)):
    d = dict(hb=1, hmac=1, sig=1, nonce="new", compliant=1, reset=0, adm_sig=0, adm_nonce=0, age_ok=1, bind_ok=1, reuse_ok=1)
    d.update(d_over)
    return step(state, d, version)

print("\n=== Findings ===")
print("F1 stale but validly signed payload accepted:   V0", bool(run({"age_ok": 0}, 0)[1]), "| V1", bool(run({"age_ok": 0}, 1)[1]))
print("F2 one bad-HMAC packet from a clean state latches a Hard Lock:", bool(run({"hmac": 0}, 2)[0][0]))
reach, frontier, can = {(1, 0)}, [(1, 0)], False
while frontier:
    s = frontier.pop()
    for d in INPUTS:
        if d["adm_sig"] == 0:                           # council signature unavailable
            s2, bit = step(s, d, 2); can |= bool(bit)
            if s2 not in reach: reach.add(s2); frontier.append(s2)
print("F3 from a Hard Lock with the council key unavailable, the bit can become TRUE again:", can)
print("F4 payload bound to another station/welder/WPS accepted: V0", bool(run({"bind_ok": 0}, 0)[1]), "| V1", bool(run({"bind_ok": 0}, 1)[1]))
print("F5 authentic unchanged payload read twice latches a Hard Lock: V0", bool(run({"nonce": "repeat"}, 0)[0][0]),
      "| V1", bool(run({"nonce": "repeat"}, 1)[0][0]), "| V2", bool(run({"nonce": "repeat"}, 2)[0][0]))
print("   V2: unchanged payload within its reuse bound permits:", bool(run({"nonce": "repeat"}, 2)[1]),
      "| past the bound permits:", bool(run({"nonce": "repeat", "reuse_ok": 0}, 2)[1]),
      "| locks:", bool(run({"nonce": "repeat", "reuse_ok": 0}, 2)[0][0]))
