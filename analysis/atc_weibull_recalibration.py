"""
Relative-risk reformulation of the compliance model + EGIG-anchored absolute scale.
Common shape beta => hazard ratio RR=(eta_c/eta_n)^beta is constant, and for small
probabilities the relative reduction depends only on PCR and RR (not on t or beta).
"""
import math

def rel_reduction(pcr_lo, pcr_hi, rr):
    return 1 - (pcr_hi + (1-pcr_hi)*rr) / (pcr_lo + (1-pcr_lo)*rr)

print("Relative reduction in weld-population failure probability, PCR_high = 0.97 (small-probability regime)")
rrs = [2,5,10,25,100]
print("PCR_low | " + " | ".join(f"RR={r:>3}" for r in rrs))
for lo in (0.5,0.6,0.7,0.75,0.8,0.9):
    print(f"  {lo:.2f}  | " + " | ".join(f"{rel_reduction(lo,0.97,r)*100:6.1f}" for r in rrs))

print("\nSame, PCR_low = 0.60, varying PCR_high")
print("PCR_high | " + " | ".join(f"RR={r:>3}" for r in rrs))
for hi in (0.90,0.95,0.97,0.99):
    print(f"  {hi:.2f}   | " + " | ".join(f"{rel_reduction(0.6,hi,r)*100:6.1f}" for r in rrs))

# Absolute scale anchored to EGIG (illustrative, upper bound: all construction/material incidents attributed to girth welds)
rate_km = 0.021/1000                 # incidents per km-year
welds_per_km = 1000/12               # 12 m pipe joints
rate_weld = rate_km/welds_per_km     # per weld-year
beta = 2.5
P30 = 1-math.exp(-rate_weld*30)
eta_c = 30/((-math.log(1-P30))**(1/beta))
print(f"\nEGIG-anchored compliant population: {rate_weld:.2e} per weld-year; P_c(30y)={P30:.2e}; eta_c={eta_c:,.0f} y (beta=2.5)")
print("Published eta_c=50 y gives P_c(30y)=%.1f%%, i.e. %.1e x the EGIG-anchored value" % (100*(1-math.exp(-(30/50)**beta)), (1-math.exp(-(30/50)**beta))/P30))

for rr in (5,25,100):
    eta_n = eta_c/(rr**(1/beta))
    def Pn(t): return 1-math.exp(-(t/eta_n)**beta)
    def Pc(t): return 1-math.exp(-(t/eta_c)**beta)
    def mix(t,p): return p*Pc(t)+(1-p)*Pn(t)
    print(f"RR={rr:>3}: eta_n={eta_n:,.0f} y | P_fail(30y) PCR0.60={mix(30,.6):.2e}, PCR0.97={mix(30,.97):.2e}, exact reduction={(1-mix(30,.97)/mix(30,.6))*100:.1f}% (approx {rel_reduction(.6,.97,rr)*100:.1f}%)")

# Published parameters expressed as RR
print("\nPublished eta_c=50, eta_n=8, beta=2.5 corresponds to RR=%.0f" % ((50/8)**2.5))

# Monte Carlo negative-case bounds
for n in (70,79):
    print(f"zero failures in {n} negative cases: rule-of-three {3/n*100:.1f}%, exact 95% upper bound {(1-0.05**(1/n))*100:.1f}%")
