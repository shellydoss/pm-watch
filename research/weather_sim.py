import json,math,collections,statistics as S
D=json.load(open('/tmp/wx.json')); rows=[tuple(r) for r in json.load(open('/tmp/rows.json'))]
days=sorted({r[0] for r in rows}); alld=sorted({e['d'] for e in D}); cut=alld[len(alld)//2]
evvol={e['c']+e['t']+e['d']:sum(b[4] for b in e['b']) for e in D}
fee=lambda p:.01*p*(1-p)
by=collections.defaultdict(list)
for r in rows: by[r[1]].append(r)
def stat(T):
    if not T: return 'n=0'
    n=len(T); pnl=sum(t[2] for t in T); cost=sum(t[3] for t in T); m=pnl/n
    g=collections.defaultdict(float)
    for t in T: g[t[0]]+=t[2]-m     # cluster by calendar day (weather errors are shared)
    se=math.sqrt(sum(v*v for v in g.values()))/n
    return f"n={n:5d} avg={100*m:+6.2f}c t={m/se if se else 0:+5.1f} ROI={100*pnl/cost:+6.1f}% win={sum(t[4] for t in T)/n:.0%}"
def sim(i,w,c,th,half,f=lambda r:True,side='both',norm=True,best=True):
    T=[]
    for k,R in by.items():
        R=[r for r in R if r[3][i] is not None]
        if not R or ((R[0][0]<cut)!=(half=='older')): continue
        tot=sum(r[3][i] for r in R); pt=sum(r[2] for r in R)
        if not(.8<=tot<=1.25): continue            # prices must be coherent, otherwise the 'mid' is not a real price
        cand=[]
        for r in R:
            if not f(r): continue
            mid=r[3][i]; q=w*r[2]+(1-w)*mid/(tot/ max(pt,.5) if norm else 1)
            a=mid+c
            if .03<a<.97 and side!='no' and q-a-fee(a)>th: cand.append((q-a-fee(a),(r[0],k,r[4]-a-fee(a),a,r[4])))
            b=1-mid+c
            if .03<b<.97 and side!='yes' and 1-q-b-fee(b)>th: cand.append((1-q-b-fee(b),(r[0],k,(1-r[4])-b-fee(b),b,1-r[4])))
        if cand: T+= [max(cand)[1]] if best else [x[1] for x in cand]
    return stat(T)
ok=[k for k,R in by.items() if all(r[3][1] is not None for r in R) and .8<=sum(r[3][1] for r in R)<=1.25]
print('cut',cut,'events with coherent midnight prices',len(ok),'of',len(by))
for i,nm in ((0,'-6h'),(1,'midnight'),(2,'+6h')):
    for c in (.005,.01,.02,.03,.05):
        print(f'{nm:9s} cost {c:.3f} w=.5 th=.04 | older',sim(i,.5,c,.04,'older'),'| newer',sim(i,.5,c,.04,'newer'))
print()
for side in('yes','no'):
    for c in(.01,.03): print('midnight',side,c,'| older',sim(1,.5,c,.04,'older',side=side),'| newer',sim(1,.5,c,.04,'newer',side=side))
for th in(.02,.06,.08,.12): print('midnight th',th,'cost .02 | older',sim(1,.5,.02,th,'older'),'| newer',sim(1,.5,.02,th,'newer'))
for ty in 'HL': print('type',ty,'| older',sim(1,.5,.02,.04,'older',f=lambda r:r[5]==ty),'| newer',sim(1,.5,.02,.04,'newer',f=lambda r:r[5]==ty))
v=sorted(evvol.values()); q=[v[len(v)*x//4] for x in(1,2,3)]; print('event volume quartiles',q)
for lo,hi in((0,q[0]),(q[0],q[1]),(q[1],q[2]),(q[2],9e9)): print('volume',lo,hi,'| older',sim(1,.5,.02,.04,'older',f=lambda r:lo<=evvol[r[1]]<hi),'| newer',sim(1,.5,.02,.04,'newer',f=lambda r:lo<=evvol[r[1]]<hi))
# sanity: no-forecast strategy with same machinery (w=0) and shuffled forecasts
print('no forecast',sim(1,0,.02,.0,'newer'))
L=lambda p,y:-(math.log(max(p,.002)) if y else math.log(max(1-p,.002)))
for half in('older','newer'):
    R=[(r,sum(x[3][1] for x in by[r[1]])) for k in ok for r in by[k] if (r[0]<cut)==(half=='older')]
    print('LOGLOSS coherent only',half,len(R),[f"w{w}:{S.mean(L(w*r[2]+(1-w)*r[3][1]/t,r[4]) for r,t in R):.4f}" for w in(0,.2,.35,.5,.7,1)])
print('\nCALIBRATION, coherent prices only, buy at mid+cost')
B=((.03,.06),(.06,.1),(.1,.2),(.2,.35),(.35,.5),(.5,.65),(.65,.8),(.8,.9),(.9,.94),(.94,.97))
for i,nm in((0,'-6h'),(1,'midnight'),(2,'+6h'),(3,'+9h')):
    co=[r for k,R in by.items() if all(r[3][i] is not None for r in R) and .9<=sum(r[3][i] for r in R)<=1.12 for r in R]
    print(nm,'rows',len(co))
    for lo,hi in B:
        o=[]
        for half in('older','newer'):
            T=[]
            for r in co:
                if (r[0]<cut)!=(half=='older'): continue
                for p,y in((r[3][i],r[4]),(1-r[3][i],1-r[4])):
                    if lo<=p<hi: a=p+.01; T.append((r[0],r[1],y-a-fee(a),a,y))
            o.append(stat(T))
        print(f'  {lo:.2f}-{hi:.2f} cost .01 | older {o[0]} | newer {o[1]}')
