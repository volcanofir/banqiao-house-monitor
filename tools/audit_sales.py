import csv, datetime as dt, json, urllib.request, pathlib, collections, re, unicodedata
P=pathlib.Path
out=P('audit')
out.mkdir(exist_ok=True)
def read(p):
    with p.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))
rows=read(P('source/banqiao_sales.csv'))
print('FIELDS',list(rows[0]))
base='https://data.ntpc.gov.tw/api/datasets/d40e091a-0b82-4755-8e9a-534365254501/json?page={}&size=1000'
def page(i):
    return json.load(urllib.request.urlopen(base.format(i),timeout=35))
try:
    sample=page(0)
    print('NTPC',len(sample),list(sample[0]))
except Exception as e:
    print(repr(e))
def save(name,fields,items):
    with (out/(name+'.csv')).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow(fields)
        w.writerows(items)
C=collections.Counter
pub=C()
tr=C()
months=C()
dates=C()
flags=C()
issues=[]
ids={}
def num(x):
    try: return float(x)
    except: return 0
def norm(x):
    return unicodedata.normalize('NFKC',str(x or '')).strip()
def date(x):
    x=norm(x)
    return dt.date(int(x[:-4])+1911,int(x[-4:-2]),int(x[-2:]))
def year(q):
    return int(q[:3]) if 'S' in q else int(q[:4])-1911
raw=[]
for p in P('source').glob('*.csv'):
    if p.stem not in ('summary','banqiao_sales'):
        raw.extend((p.stem,r['編號']) for r in read(p))
print('SOURCE_DIFF',C(raw)==C((r['公布期別'],r['編號']) for r in rows),len(raw))
for r in rows:
    q=r['公布期別']
    pub[year(q)]+=1
    key=norm(r['編號'])
    target=r['交易標的']
    addr=norm(r['土地位置建物門牌'])
    issue=[]
    if not key or key in ids: issue.append('編號空白或重複')
    ids[key]=r
    if r['鄉鎮市區'].strip()!='板橋區': issue.append('行政區不符')
    if not addr: issue.append('位置空白')
    if '建物' in target and '號' not in addr: issue.append('含建物未見號')
    try:
        d=date(r['交易年月日'])
        tr[d.year-1911]+=1
        months[d.strftime('%Y-%m')]+=1
        dates[d]+=1
        if d>dt.date(2026,12,11): issue.append('未來交易日')
    except ValueError: issue.append('日期無效')
    if num(r['總價元'])<=0: issue.append('總價缺或非正')
    if '建物' in target:
        if num(r['建物移轉總面積平方公尺'])<=0: issue.append('建物面積缺或非正')
        if num(r['單價元平方公尺'])<=0: issue.append('建物單價缺或非正')
    if num(r['車位總價元'])>num(r['總價元']): issue.append('車位超總價')
    if issue:
        flags.update(issue)
        issues.append([key,q,target,addr,r['交易年月日'],r['總價元'],r['建物移轉總面積平方公尺'],r['單價元平方公尺'],'、'.join(issue)])
save('issues',['編號','公布期','標的','位置','交易日','總價','面積','單價','待查'],issues)
print('FLAGS',flags,len(issues),'DATES',min(dates),max(dates))
print('PUB',sorted(pub.items()),'TR',sorted(tr.items()))
ms=[f'{i//12}-{i%12+1:02d}' for i in range(2012*12+7,2027*12)]
save('months',['交易月份','筆數'],[(m,months[m]) for m in ms])
print('LOW',sorted((months[m],m) for m in ms)[:6])
ds=sorted(d for d in dates if d>=dt.date(2012,8,1))
print('GAPS',sorted(((b-a).days-1,str(a),str(b)) for a,b in zip(ds,ds[1:]))[-5:])
print('TARGET',C(r['交易標的'] for r in rows))
print('SPECIAL', [x for x in issues if x[-1] not in ('建物單價缺或非正','含建物未見號')])
print('ADDR', [x[3] for x in issues if '未見號' in x[-1]])
save('annual',['民國年','公布筆數','交易筆數'],[[y,pub[y],tr[y]] for y in range(96,116)]+[['日期無效',0,flags['日期無效']]])
def get(path):
    return json.load(urllib.request.urlopen('https://data.ntpc.gov.tw'+path,timeout=60))
sources={110: '54106a91-711a-435f-aa74-600c904ff629', 115: 'd40e091a-0b82-4755-8e9a-534365254501', 102: '9fbfe5c2-eba6-4ee7-9341-d7b84f95ea1a', 103: '3dd85bcf-6067-4a4c-b30c-c0b04369ce4e', 104: 'd3016401-8548-46c7-a7bd-98a5636b3f9c', 105: '323c9cc6-33aa-4385-aeb8-4a900ba88984', 106: 'a04104e0-9887-418c-b683-c1ac3398f20f', 107: '2b2208c9-e2de-4b2b-8c7e-c69459af14be', 108: 'db45a0ca-c407-4618-8791-8dcb4984b492', 109: '6ff1a0b1-18e3-4b26-9aa6-e5767103cb9d', 111: '19c71481-c090-4c29-8424-10228bf1e5fd'}
sources[101]='662f54a2-53a5-4406-b684-348ac9154511'
import io
from concurrent.futures import ThreadPoolExecutor
def fetchcity(pair):
    y,uid=pair
    for trial in range(3):
        try:
            buf=urllib.request.urlopen(f'https://data.ntpc.gov.tw/api/datasets/{uid}/csv/file',timeout=70).read()
            data=csv.reader(io.StringIO(buf.decode('utf-8-sig')))
            h=next(data)
            print('HEADER',y,len(h),h[:1],h[7:8],h[21:22],h[27:28])
            return y,[row for row in data if len(row)>=28 and norm(row[0])=='板橋區']
        except Exception as e: print('ERROR',y,repr(e))
    return y,[]
with ThreadPoolExecutor(3) as pool:
    batches=dict(pool.map(fetchcity,sorted(sources.items())))
def field(x):return re.sub('[^0-9]','',norm(x)).lstrip('0')
city={}
dif=[]
stats=[]
for y,batch in batches.items():
    seen=set()
    c=C()
    for row in batch:
        k=norm(row[27])
        if not k or k in seen:continue
        seen.add(k)
        city[k]=y
        m=ids.get(k)
        why=[]
        if not m:why.append('僅市府')
        else:
            if field(row[7])!=field(m['交易年月日']):why.append('日期')
            if num(norm(row[21]).replace(',',''))!=num(m['總價元']):why.append('總價')
        c.update(why)
        if why:dif.append([y,k,row[2],row[7],row[21],'/'.join(why),m and m['交易年月日'],m and m['總價元']])
    stats.append([y,len(batch),len(seen),len(seen&ids.keys()),c['僅市府'],c['日期'],c['總價']])
print('STATS',stats)
print('CHECK',len(city),len(city.keys()&ids.keys()),C(x[5] for x in dif),dif[:2])
print('MISSING',C(year(ids[k]['公布期別']) for k in ids.keys()-city.keys()))
save('city_stats',['市府年度(115為現行檔)','列數','不同編號','內政部匹配','僅市府','日期異','總價異'],stats)
save('city_diff',['市府資料集','編號','位置','市府日期','市府總價','差異','內政部日期','內政部總價'],dif)
save('moi_only',['編號','公布期別','交易日期','總價'],[[k,ids[k]['公布期別'],ids[k]['交易年月日'],ids[k]['總價元']] for k in sorted(ids.keys()-city.keys())])

print('PRICES',[x[3:] for x in dif if x[0]==110 and x[5]=='總價'][:10])
print('REST',[x[3:] for x in dif if x[0]!=110 and x[5]!='僅市府'][:12])
print('103GAP',C(ids[k]['公布期別'] for k in ids.keys()-city.keys() if ids[k]['公布期別'].startswith('103')))
print('BYQ',C(ids[k]['公布期別'] for k in ids.keys()-city.keys()))
print('REPEAT',C((y,len(batch)-len({norm(r[27]) for r in batch}),len(batch)-len({tuple(r) for r in batch})) for y,batch in batches.items() if y in (103,115)))
