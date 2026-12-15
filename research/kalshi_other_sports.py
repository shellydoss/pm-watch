import io,contextlib
src=open('/tmp/lead.py').read().replace('/tmp/kp.json','/tmp/kp3.json').split("for s in('all','cbb'")[0]
exec(src)
fee=lambda p:.05*p*(1-p)
def st(T):
    if len(T)<5: return f'n={len(T)}'
    n=len(T); m=sum(T)/n; sd=(sum((x-m)**2 for x in T)/(n-1))**.5; return f'n={n:3d} {100*m:+.2f}c (t={m/(sd/n**.5) if sd else 0:+.1f})'
S=('wcbb','esports','soccer','mma')
for s in S:
    x=[abs(M[i]-P[i]) for p,P,B,A,M in G if p['s']==s for i in range(0,N,10) if M[i] and P[i]]; w=[A[i]-B[i] for p,P,B,A,M in G if p['s']==s for i in range(0,N,10) if A[i] is not None]
    x.sort(); w.sort(); print('GAP',s,'games',sum(p['s']==s for p,*_ in G),'median',round(x[len(x)//2],3),'p90',round(x[int(.9*len(x))],3),'>=3c',f"{sum(v>=.03 for v in x)/len(x):.1%}",'kalshi spread median',round(w[len(w)//2],3))
    X,Y,g,X2,Y2,g2=[],[],[],[],[],[]
    for gi,(p,P,B,A,M) in enumerate(G):
        if p['s']!=s: continue
        for i in range(5,N-10,5):
            v=(P[i-5],P[i],P[i+10],M[i-5],M[i],M[i+10])
            if None in v or (v[1]==v[0] and v[4]==v[3]): continue
            X.append((v[4]-v[3],v[1]-v[0])); Y.append(v[2]-v[1]); g.append(gi); X2.append((v[1]-v[0],v[4]-v[3])); Y2.append(v[5]-v[4])
    r=reg(X,Y,g); q=reg(X2,Y2,g); print('  LEAD poly follows kalshi',round(r[0],3),f't={r[1]:+.1f}','| kalshi follows poly',round(q[0],3),f't={q[1]:+.1f}','n',r[4])
def trades(x,ok,hs=.01):
    R=[]
    for p,P,B,A,M in G:
        if not ok(p): continue
        for i in range(10,N-5):
            if None in(M[i],P[i],P[i+1],M[i-1],M[i+1],P[i-1],P[i-5]) or not .15<P[i]<.85: continue
            d=M[i]-P[i]
            if abs(d)<x-1e-9 or abs(M[i-1]-P[i-1])<x-1e-9 or abs(P[i]-P[i-5])>.0051 or abs(M[i+1]-P[i+1])<x-1e-9: continue
            f=lambda v:v if d>0 else 1-v; q=f(P[i+1]); c=f(P[-1]); R.append((p,i-480,q,c-q,c-q-hs-fee(q),f(p['win'])-q-hs-fee(q),f(M[-1])-q if M[-1] else None,f(M[i])-q)); break
    return R
for s in S+('all',):
    for x in(.02,.03,.04,.06):
        R=trades(x,lambda p:s=='all' or p['s']==s); print(f'{s} gap>={x} held 2 min | poly move {st([r[3] for r in R])} | net of 1c+fee {st([r[4] for r in R])} | result net {st([r[5] for r in R])} | kalshi close vs entry {st([r[6] for r in R if r[6] is not None])}')
R=trades(.04,lambda p:True)
for r in sorted(R,key=lambda r:r[1])[:45]: print(r[0]['s'],r[0]['slug'][:42],'min',r[1],'entry',round(r[2],3),'gap',round(r[7],3),'poly move',round(r[3],3),'won' if r[5]>0 else 'lost','vol',round(r[0]['pv']))
