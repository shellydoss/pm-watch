import urllib.request, urllib.error, json
B="https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
for q in ["?dates=20261212","?dates=20261201-20261214","?dates=20261201-20261214&limit=1000","?dates=20261201-20261214&limit=300","?dates=20251201-20251231","?dates=20251201-20251231&limit=100","?dates=20250622-20250721","?limit=100&dates=20251101-20251130"]:
    try:
        r=urllib.request.urlopen(urllib.request.Request(B+q,headers={"User-Agent":"Mozilla/5.0"}),timeout=30)
        j=json.load(r); print(q,"OK",len(j.get("events",[])))
    except urllib.error.HTTPError as e:
        print(q,"ERR",e.code,e.read()[:150])
    except Exception as e: print(q,"EXC",str(e)[:100])
