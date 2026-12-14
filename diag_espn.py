import urllib.request, urllib.error, json, gzip
B="https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
def go(q):
    try:
        r=urllib.request.urlopen(urllib.request.Request(B+q,headers={"User-Agent":"Mozilla/5.0"}),timeout=30)
        print(q,"OK",len(json.load(r).get("events",[])))
    except urllib.error.HTTPError as e:
        b=e.read()
        try: b=gzip.decompress(b)
        except Exception: pass
        print(q,"ERR",e.code,b[:200])
for q in ["?dates=20261211-20261212","?dates=20261208-20261214","?dates=20261201-20261207","?dates=20261212-20261213","?dates=2026-12-12","?dates=20260101-20260131&limit=1000"]:
    go(q)
print("day sweep")
import time
t=time.time()
for d in range(1,11): go("?dates=202611%02d"%d)
print("secs",time.time()-t)
