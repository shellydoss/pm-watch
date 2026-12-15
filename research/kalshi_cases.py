src=open('/tmp/lead2.py').read().split("for kind in('gap','move'):")[0]
import io,contextlib
with contextlib.redirect_stdout(io.StringIO()): exec(src)
R=trades(.04,'gap',0); c=collections.Counter()
look={(p['slug'],p['t'],p['line']):(P,B,A,M) for p,P,B,A,M in G}
for p,q,cl,w,kc,t in sorted(R,key=lambda r:r[5]):
    P,B,A,M=look[(p['slug'],p['t'],p['line'])]; i=t+480
    kj=abs(M[i]-M[i-10]) if M[i-10] else None
    b=1
    while i+b<N and abs(P[i+b]-M[i+b] if M[i+b] else 9)>=.03: b+=1
    typ='poly blip' if (kj or 0)<.02 else 'kalshi moved'; c[typ]+=1
    print(f"{p['slug'][:34]:34s} {p['t']:6s}{p['line']:6} t{t:5d} poly {[round(x,3) for x in P[i-3:i+6] if x]} kalshi {[round(x,3) for x in M[i-3:i+4] if x]} gap lasted {b}m {typ}")
print(c)
# true lag only: Polymarket price unchanged for 5 min and Kalshi has moved toward the gap
for x in(.02,.025,.03,.04):
    for dl in(0,1,2):
        done=set();T=[]
        for i in range(10,N-15):
            for p,P,B,A,M in G:
                k=(p['slug'],p['t'])
                if k in done or None in(M[i],P[i],P[i+dl],M[i-10],P[i-5]) or not .2<P[i]<.8: continue
                d=M[i]-P[i]
                if abs(d)<x-1e-9 or abs(P[i]-P[i-5])>.0051: continue
                done.add(k); s=lambda v:v if d>0 else 1-v; q=s(P[i+dl]); T.append((p['slug'],s(P[-1])-q-.01-fee(q),s(P[-1])-q))
        print(f'TRUE LAG gap>={x} delay {dl}m | move {st([(a,c) for a,b,c in T])} | net of 1c+fee {st([(a,b) for a,b,c in T])}')
