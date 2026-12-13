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
spec=get('/api/v1/openapi/units/1110000')
for path,info in spec['paths'].items():
    title=info['get']['summary']
    if '買賣' in title and path.endswith('/json') and (('板橋' in title) or ('區' not in title and len(title)<32)): print('TITLE',title,path)
city={}
diff=[]
def collect(pair):
    y,uid=pair
    batch=[]
    for i in range(20):
        for t in range(3):
            try:
                part=get(f'/api/datasets/{uid.lower()}/json?page={i}&size=1000')
                if not isinstance(part,list): raise ValueError(str(part)[:80])
                break
            except Exception as e:
                if t==2:
                    print('FAIL',y,i,repr(e))
                    return y,[]
        batch.extend(part)
        if len(part)<1000:break
    return y,batch
from concurrent.futures import ThreadPoolExecutor
with ThreadPoolExecutor(3) as pool:
    for y,batch in pool.map(collect,sorted(sources.items())):
        if not batch:continue
        print('CITY',y,len(batch),len(set(norm(r.get('rps27')) for r in batch)),list(batch[0])[:3],str(batch[0].get('rps07_yyymmddroc')))
        for r in batch:
            k=norm(r.get('rps27'))
            if not k:continue
            city[k]=y
            m=ids.get(k)
            d=r.get('rps07_yyymmddroc',r.get('rps07'))
            a=r.get('rps21_amountsunitdollars',r.get('rps21'))
            if not m:reason='僅市府'
            elif num(d)!=num(m['交易年月日']) or num(a)!=num(m['總價元']):reason='日期或總價不同'
            else:continue
            diff.append([k,y,d,a,reason,m and m['交易年月日'],m and m['總價元']])
print('CHECK',len(city),len(city.keys()&ids.keys()),C(x[4] for x in diff),diff[:2])
print('MISSING',C(year(ids[k]['公布期別']) for k in ids.keys()-city.keys()))
save('city_diff',['編號','市府資料集','市府日期','市府總價','差異','內政部日期','內政部總價'],diff)
save('moi_only',['編號','公布期別','交易日期','總價'],[[k,ids[k]['公布期別'],ids[k]['交易年月日'],ids[k]['總價元']] for k in sorted(ids.keys()-city.keys())])
