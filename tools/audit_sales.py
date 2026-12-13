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
from concurrent.futures import ThreadPoolExecutor
import zipfile,io,xml.etree.ElementTree as ET
def xmlcheck(q):
    if 'S' in q:
        url=f'https://plvr.land.moi.gov.tw/DownloadSeason?fileName=lvr_landxml.zip&season={q}&type=zip'
    elif q=='20261211':
        url='https://plvr.land.moi.gov.tw/Download?fileName=lvr_landxml.zip&type=zip'
    else:
        url=f'https://plvr.land.moi.gov.tw/DownloadHistory?fileName={q}&type=history'
    for i in range(2):
        try:
            data=urllib.request.urlopen(url,timeout=90).read()
            z=zipfile.ZipFile(io.BytesIO(data))
            rawxml=z.read(next(s for s in z.namelist() if s.lower().endswith('f_lvr_land_a.xml')))
            root=ET.fromstring(rawxml)
            if q in ('101S4','112S1','20261211'): print('STRUCT',q,str(ET.tostring(root[0],encoding='unicode'))[:250])
            group=[e for e in root if '板橋區' in [t.text for t in e] or '板橋區' in e.attrib.values()]
            keys=C(r['編號'] for r in rows if r['公布期別']==q)
            check=C(s for e in group for s in [t.text for t in e]+list(e.attrib.values()) if s in keys)
            return q,len(keys),len(group),sum((keys-check).values()),keys==check and len(group)==len(keys)
        except Exception as e:
            print('XMLERR',q,repr(e))
    return q,0,0,0,False
with ThreadPoolExecutor(3) as pool:
    xmlresults=list(pool.map(xmlcheck,sorted(set(r['公布期別'] for r in rows))))
print('XML',len(xmlresults),[i for i in xmlresults if not i[-1]][:10])
save('xml',['公布期','CSV筆數','XML筆數','CSV未匹配','一致'],xmlresults)
