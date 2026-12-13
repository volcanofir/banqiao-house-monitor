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
config=get('/api/v1/openapi/swagger/config')
print('CONFIG',str(config)[:400])
sources={110:'54106A91-711A-435F-AA74-600C904FF629',115:'d40e091a-0b82-4755-8e9a-534365254501'}
for entry in config.get('urls',[config]):
    if len(config.get('urls',[]))>3 and not re.search('地政|不動產|實價',str(entry)):continue
    print('ENTRY',entry)
    spec=get(entry['url'].replace('https://data.ntpc.gov.tw',''))
    for path,info in spec['paths'].items():
        s=str(info)
        if '板橋區' in s and '買賣案件' in s:
            print('MATCH',path,s[:160])
            y=re.search(r'(1\d\d)年',s)
            oid=re.search('[A-Fa-f0-9-]{36}',path)
            if y and oid:sources[int(y[1])]=oid[0]
print('SOURCES',sources)
