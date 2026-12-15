import base64,gzip,json,math,collections,bisect
z=[l.split(' ',2) for l in open('/tmp/out.txt') if l.startswith('Z64')]; z.sort(key=lambda x:int(x[1]))
D=json.loads(gzip.decompress(base64.b64decode(''.join(x[2].strip() for x in z)))); json.dump(D,open('/tmp/kp.json','w'))
N=481
def ser(p):
    P=[None]*N;B=[None]*N;A=[None]*N
    t=[x[0] for x in p['p']]; k=[x[0] for x in p['kc']]
    for i in range(N):
        s=-28800+60*i
        j=bisect.bisect_right(t,s)-1; P[i]=p['p'][j][1] if j>=0 else None
        j=bisect.bisect_right(k,s)-1
        if j>=0: B[i],A[i]=p['kc'][j][1],p['kc'][j][2]
    return P,B,A
G=[]
for p in D:
    P,B,A=ser(p); M=[(b+a)/2 if b is not None and a-b<=.03 and b>0 else None for b,a in zip(B,A)]; G.append((p,P,B,A,M))
def reg(X,Y,g):   # OLS no intercept, 2 vars, clustered by game
    n=len(Y); a=sum(x[0]*x[0] for x in X); b=sum(x[0]*x[1] for x in X); c=sum(x[1]*x[1] for x in X); d=a*c-b*b
    u=sum(x[0]*y for x,y in zip(X,Y)); v=sum(x[1]*y for x,y in zip(X,Y)); b0=(c*u-b*v)/d; b1=(a*v-b*u)/d
    S=collections.defaultdict(lambda:[0,0])
    for x,y,k in zip(X,Y,g): e=y-b0*x[0]-b1*x[1]; S[k][0]+=x[0]*e; S[k][1]+=x[1]*e
    m00=sum(s[0]**2 for s in S.values()); m01=sum(s[0]*s[1] for s in S.values()); m11=sum(s[1]**2 for s in S.values())
    V0=(c*c*m00-2*b*c*m01+b*b*m11)/d/d; V1=(b*b*m00-2*a*b*m01+a*a*m11)/d/d
    return b0,b0/V0**.5,b1,b1/V1**.5,n
for s in('all','cbb','nba','nhl','nfl'):
    for past,fut in((2,5),(5,10),(10,30)):
        o=[]
        for who in('poly','kalshi'):
            X,Y,g=[],[],[]
            for gi,(p,P,B,A,M) in enumerate(G):
                if s!='all' and p['s']!=s: continue
                own,oth=(P,M) if who=='poly' else (M,P)
                for i in range(past,N-fut,max(1,fut//2)):
                    v=(own[i-past],own[i],own[i+fut],oth[i-past],oth[i])
                    if None in v: continue
                    dk=v[4]-v[3]; do=v[1]-v[0]
                    if dk==0 and do==0: continue
                    X.append((dk,do)); Y.append(v[2]-v[1]); g.append(gi)
            if len(Y)>50: r=reg(X,Y,g); o.append(f"{who} future on other's past move {r[0]:+.3f} (t={r[1]:+.1f}), own past {r[2]:+.3f} (t={r[3]:+.1f}) n={r[4]}")
        print('LEAD',s,past,fut,' | '.join(o))
# gap
gap=[abs(M[i]-P[i]) for p,P,B,A,M in G for i in range(0,N,10) if M[i] and P[i]]; gap.sort(); print('GAP |kalshi-poly| median',round(gap[len(gap)//2],4),'p90',round(gap[int(.9*len(gap))],4),'p99',round(gap[int(.99*len(gap))],4),'>=2c',sum(x>=.0199 for x in gap)/len(gap))
fee=lambda p:.05*p*(1-p)
def st(T):
    if len(T)<5: return f'n={len(T)}'
    n=len(T); m=sum(T)/n; sd=(sum((x-m)**2 for x in T)/(n-1))**.5; return f'n={n} {100*m:+.2f}c (t={m/(sd/n**.5) if sd else 0:+.1f})'
# trade once per game: first time kalshi mid minus poly >= x; buy poly 'delay' minutes later at mid+half cent
for dl in(0,2,5):
  for x in(.01,.015,.02,.03,.04):
    for s in('all','cbb','nba','nhl'):
        if s!='all' and (x!=.02 or dl): continue
        clv,net,res=[],[],[]
        for p,P,B,A,M in G:
            if s!='all' and p['s']!=s: continue
            for i in range(0,N-15):
                if M[i] is None or P[i] is None: continue
                e=M[i]-P[i]
                if abs(e)>=x-1e-9 and .08<P[i]<.92:
                    j=i+dl; sg=1 if e>0 else -1; q=P[j] if sg>0 else 1-P[j]; c=P[-1] if sg>0 else 1-P[-1]; w=p['win'] if sg>0 else 1-p['win']
                    clv.append(c-q); net.append(c-q-.005-fee(q)); res.append(w-q-.005-fee(q)); break
        print(f'GAPTRADE {s} gap>={x} delay {dl}m | move to close {st(clv)} | after spread+fee {st(net)} | actual result {st(res)}')
# move trade: kalshi moved >= x in last 5 min, poly moved less than half of that
for x in(.01,.02,.03):
    for dl in(0,2):
        clv,net=[],[]
        for p,P,B,A,M in G:
            i=5
            while i<N-15:
                if None not in(M[i],M[i-5],P[i],P[i-5]):
                    d=M[i]-M[i-5]; pd=P[i]-P[i-5]
                    if abs(d)>=x-1e-9 and pd*(1 if d>0 else -1)<abs(d)/2 and .08<P[i]<.92:
                        j=i+dl; q=P[j] if d>0 else 1-P[j]; c=P[-1] if d>0 else 1-P[-1]; clv.append(c-q); net.append(c-q-.005-fee(q)); i+=60; continue
                i+=1
        print(f'MOVETRADE kalshi {x} in 5m, poly lagging, delay {dl}m | move to close {st(clv)} | after spread+fee {st(net)}')
# cross-venue arbitrage with both fees
hit=collections.Counter(); best=[]
for p,P,B,A,M in G:
    b=-9
    for i in range(N):
        if P[i] is None or A[i] is None: continue
        pa,pn=P[i]+.005,1-P[i]+.005; ka,kn=A[i],1-B[i]; kf=lambda q:.07*q*(1-q)
        for a,k in((pa,kn),(pn,ka)): b=max(b,1-a-k-fee(a)-kf(k))
    best.append(b); hit['games']+=1; hit['arb>0']+=b>0; hit['arb>1c']+=b>.01
print('ARB',dict(hit),'median best',round(sorted(best)[len(best)//2],4))
