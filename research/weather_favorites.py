exec(open('/tmp/sim.py').read().split("ok=[k for k,R")[0])
import random
def run(i,lo,hi,c,half=None,side='both',one=False,f=lambda r:True,coh=(.9,1.12)):
    T=[]
    for k,R in by.items():
        if not all(r[3][i] is not None for r in R) or not coh[0]<=sum(r[3][i] for r in R)<=coh[1]: continue
        if half and (R[0][0]<cut)!=(half=='older'): continue
        x=[]
        for r in R:
            if not f(r): continue
            for s,p,y in(('yes',r[3][i],r[4]),('no',1-r[3][i],1-r[4])):
                if side in('both',s) and lo<=p<hi: a=p+c; x.append((r[0],k,y-a-fee(a),a,y))
        if x: T+=[max(x,key=lambda t:t[3])] if one else x
    return T
for side in('both','yes','no'):
    for one in(False,True):
        for c in(.01,.02,.03): print(f'+9h .50-.65 {side:4s} one_per_event={one} cost {c} | older',stat(run(3,.5,.65,c,'older',side,one)),'| newer',stat(run(3,.5,.65,c,'newer',side,one)))
print()
for lo in(.45,.5,.55,.6,.65,.7,.75): print(f'+9h {lo:.2f}-{lo+.05:.2f} cost .01',stat(run(3,lo,lo+.05,.01,one=True)))
for ty,n in(('H','highs'),('L','lows')): print(n,stat(run(3,.5,.65,.01,one=True,f=lambda r:r[5]==ty)))
for u in 'CF': print('unit',u,stat(run(3,.5,.65,.01,one=True,f=lambda r:r[7]==u)))
m=sorted({r[0][:7] for r in rows})
for x in m: print(x,stat([t for t in run(3,.5,.65,.01,one=True) if t[0].startswith(x)]))
c=collections.Counter(); 
for t in run(3,.5,.65,.01,one=True): c[t[1][:-11]]+=t[2]
v=sorted(c.values()); print('cities positive',sum(x>0 for x in v),'of',len(v))
# how often would the best of 40 cells look this good if prices were exactly fair?
random.seed(1); T=run(3,.5,.65,.0,one=True); obs=stat(run(3,.5,.65,.0,one=True)); print('raw, no cost',obs)
