import base64,gzip,json,math,collections,bisect
z=[l.split(' ',2) for l in open('/tmp/out.txt') if l.startswith('Z64')]; z.sort(key=lambda x:int(x[1]))
D=json.loads(gzip.decompress(base64.b64decode(''.join(x[2].strip() for x in z)))); json.dump(D,open('/tmp/kp2.json','w'))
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
for s in('all','cbb','nba','nhl'):
    for past,fut in((2,5),(5,10),(10,30)):
        o=[]
        for who in('poly','kalshi'):
            X,Y,g=[],[],[]
            for p,P,B,A,M in G:
                if s!='all' and p['s']!=s: continue
                own,oth=(P,M) if who=='poly' else (M,P)
                for i in range(past,N-fut,max(1,fut//2)):
                    v=(own[i-past],own[i],own[i+fut],oth[i-past],oth[i])
                    if None in v: continue
                    dk=v[4]-v[3]; do=v[1]-v[0]
                    if dk==0 and do==0: continue
                    X.append((dk,do)); Y.append(v[2]-v[1]); g.append(p['slug'])
            if len(Y)>50: r=reg(X,Y,g); o.append(f"{who} future on other's past move {r[0]:+.3f} (t={r[1]:+.1f}), own past {r[2]:+.3f} (t={r[3]:+.1f}) n={r[4]}")
        print('LEAD',s,past,fut,' | '.join(o))
# gap
gap=[abs(M[i]-P[i]) for p,P,B,A,M in G for i in range(0,N,10) if M[i] and P[i]]; gap.sort(); print('GAP |kalshi-poly| median',round(gap[len(gap)//2],4),'p90',round(gap[int(.9*len(gap))],4),'p99',round(gap[int(.99*len(gap))],4),'>=2c',sum(x>=.0199 for x in gap)/len(gap))
fee=lambda p:.05*p*(1-p)
def st(T):
    if len(T)<5: return f'n={len(T)}'
    n=len(T); m=sum(T)/n; sd=(sum((x-m)**2 for x in T)/(n-1))**.5; return f'n={n} {100*m:+.2f}c (t={m/(sd/n**.5) if sd else 0:+.1f})'

fee=lambda p:.05*p*(1-p)
def st(T):      # T: (game, value), clustered by game
    if len(T)<8: return f'n={len(T)}'
    n=len(T); m=sum(v for _,v in T)/n; c=collections.defaultdict(float)
    for k,v in T: c[k]+=v-m
    se=sum(v*v for v in c.values())**.5/n; return f'n={n:4d} {100*m:+.2f}c (t={m/se if se else 0:+.1f})'
tm=sorted(p['st'] for p,*_ in G); mid=tm[len(tm)//2]
def trades(x,kind,dl,flt=lambda p:True,rev=False):
    done=set(); R=[]
    for i in range(10,N-15):
        for p,P,B,A,M in G:
            k=(p['slug'],p['t'])
            if k in done or not flt(p) or None in(M[i],P[i],P[i+dl]) or not .2<P[i]<.8: continue
            if kind=='gap': d=M[i]-P[i]; ok=abs(d)>=x-1e-9
            else:
                if None in(M[i-10],P[i-10]): continue
                d=M[i]-M[i-10]; pd=(P[i]-P[i-10])*(1 if d>0 else -1); ok=abs(d)>=x-1e-9 and pd<abs(d)/2 and (M[i]-P[i])*(1 if d>0 else -1)>0
            if not ok: continue
            done.add(k); sg=d>0; s=lambda v:v if sg else 1-v; q=s(P[i+dl]); R.append((p,q,s(P[-1]),s(p['win']),s(M[-1]) if M[-1] else None,i-480))
    return R
def show(nm,R):
    f=lambda g,h=None:st([(r[0]['slug'],g(r)) for r in R if h is None or (r[0]['st']<mid)==h])
    net=lambda r:r[2]-r[1]-.01-fee(r[1])
    print(f"{nm} | move {f(lambda r:r[2]-r[1])} | net of 1c+fee {f(net)} older {f(net,True)} newer {f(net,False)} | result net {f(lambda r:r[3]-r[1]-.01-fee(r[1]))}")
for kind in('gap','move'):
    for x in(.015,.02,.03,.04,.05):
        for dl in(0,2): show(f'{kind}>={x} delay {dl}m',trades(x,kind,dl))
for s in('cbb','nba','nhl'):
    for t in('spread','total'): show(f'gap>=0.03 {s} {t}',trades(.03,'gap',0,lambda p:p['s']==s and p['t']==t))
