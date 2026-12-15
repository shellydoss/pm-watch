import base64,gzip,json,math,collections,statistics as S
z=[l.split(' ',2) for l in open('/tmp/out.txt') if l.startswith('Z64')]; z.sort(key=lambda x:int(x[1]))
D=json.loads(gzip.decompress(base64.b64decode(''.join(x[2].strip() for x in z)))); json.dump(D,open('/tmp/wx.json','w'))
print(len(D),'events',len({e['c'] for e in D}),'cities',min(e['d'] for e in D),max(e['d'] for e in D),collections.Counter(e['t'] for e in D))
cdf=lambda x:.5*(1+math.erf(x/2**.5))
D.sort(key=lambda e:e['d'])
days=sorted({e['d'] for e in D}); cut=days[len(days)//2]
# truth in °C from winning bucket (middle of bucket; tails use edge)
for e in D:
    w=next(b for b in e['b'] if b[2]==1); lo,hi=w[0],w[1]; x=(lo+hi)/2 if lo is not None and hi is not None else (hi if lo is None else lo)
    e['y']=(x-32)*5/9 if e['u']=='F' else x; e['m']=sum(e['f'].values())/len(e['f'])
hist=collections.defaultdict(list); G=collections.defaultdict(list); rows=[]
from itertools import groupby
MOD=['ecmwf_ifs025','gfs_seamless','icon_seamless','gem_seamless','jma_seamless','ukmo_seamless']
for d,g in groupby(D,key=lambda e:e['d']):
    g=list(g)
    for e in g:
        # only errors from markets resolved at least 2 days earlier
        H=[(dd,er) for dd,er in hist[(e['c'],e['t'])] if (__import__('datetime').date.fromisoformat(d)-__import__('datetime').date.fromisoformat(dd)).days>=2][-30:]
        if len(H)<8: continue
        # weights by model inverse mse
        ms=[m for m in e['f'] if sum(m in er for _,er in H)>=8]
        if len(ms)<3: continue
        bias={m:S.mean(er[m] for _,er in H if m in er) for m in ms}; mse={m:S.mean((er[m]-bias[m])**2 for _,er in H if m in er)+.15 for m in ms}
        W={m:1/mse[m] for m in ms}; sw=sum(W.values()); n=len(H)
        mu=sum(W[m]*(e['f'][m]-bias[m]*n/(n+3)) for m in ms)/sw
        res=[sum(W[m]*(er[m]-bias[m]) for m in ms if m in er)/sum(W[m] for m in ms if m in er) for _,er in H if any(m in er for m in ms)]
        sd=math.sqrt((sum(r*r for r in res)+6*1.0)/(len(res)+6)+.1); spread=S.pstdev([e['f'][m]-bias[m] for m in ms]); sd=math.sqrt(sd*sd*.8+.5*spread*spread)
        k=9/5 if e['u']=='F' else 1; M=mu*k+(32 if k>1 else 0); s=sd*k
        for b in e['b']:
            if len(b)<6 or not b[5]: continue
            p=(1 if b[1] is None else cdf((b[1]+.5-M)/s))-(0 if b[0] is None else cdf((b[0]-.5-M)/s))
            rows.append((d,e['c']+e['t']+d,p,b[5],b[2],e['t'],e['c'],e['u'],b[4]))
    for e in g: hist[(e['c'],e['t'])].append((e['d'],{m:v-e['y'] for m,v in e['f'].items()}))
print('rows',len(rows),'events',len({r[1] for r in rows}))
json.dump(rows,open('/tmp/rows.json','w'))
L=lambda p,y:-(math.log(max(p,.002)) if y else math.log(max(1-p,.002)))
for i,nm in enumerate(('-6h','midnight','+6h','+9h')):
    for half in ('train','test'):
        R=[r for r in rows if r[3][i] is not None and ((r[0]<cut)==(half=='train'))]
        if not R: continue
        out=[]
        for w in (0,.1,.2,.3,.5,1): out.append(f"w{w}:{S.mean(L(w*r[2]+(1-w)*r[3][i],r[4]) for r in R):.4f}")
        print('LOGLOSS',nm,half,len(R),' '.join(out),'(w=0 is the market alone)')
