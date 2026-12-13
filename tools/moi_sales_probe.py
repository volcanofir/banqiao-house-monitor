import csv, io, pathlib, time, urllib.request, zipfile, sys, hashlib

out = pathlib.Path('results')
out.mkdir(exist_ok=True)

def fetch(q):
    url = f'https://plvr.land.moi.gov.tw/DownloadSeason?season={q}&type=zip&fileName=lvr_landcsv.zip'
    if q.isdigit():
        url = f"https://plvr.land.moi.gov.tw/DownloadHistory?fileName={q}&type=history"
    with urllib.request.urlopen(url, timeout=90) as response:
        data = response.read()
    if q == '20261211' and not data.startswith(b'PK'):
        with urllib.request.urlopen('https://plvr.land.moi.gov.tw/Download?fileName=lvr_landcsv.zip&type=zip', timeout=90) as response:
            data = response.read()
        digest = hashlib.sha256(data).hexdigest()
        print('CURRENT', digest)
        if digest != 'bb915bf39a42644bd50c4475757eb99a328248775ec3790619fbce0be56945f7':
            raise ValueError('unverified current edition')
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if q in ('101S1','101S2') and not any(s.lower().endswith('f_lvr_land_a.csv') for s in z.namelist()):
            print(q, 'No New Taipei file', z.namelist()[:10])
            return 0, 'no_city_file'
        name, = [s for s in z.namelist() if s.split('/')[-1].lower() == 'f_lvr_land_a.csv']
        raw = z.read(name)
    try:
        body = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        body = raw.decode('cp950')
    reader = csv.reader(io.StringIO(body, newline=''))
    header = [x.strip() for x in next(reader)]
    district = header.index('鄉鎮市區')
    rows = [r for r in reader if r and r[district].strip() == '板橋區']
    print(q, "New Taipei lines", len(body.splitlines()))
    if (not rows and q > "101S3") or any(len(r)!=len(header) for r in rows):
        raise ValueError('empty or malformed Banqiao rows')
    with (out / (q+'.csv')).open('w', encoding='utf-8-sig', newline='') as f:
        csv.writer(f).writerows([header]+rows)
    print(q, 'Banqiao', len(rows), flush=True)
    return len(rows), hashlib.sha256(raw).hexdigest()

if __name__ == '__main__':
    from concurrent.futures import ThreadPoolExecutor
    def process(q):
        for attempt in range(3):
            try:
                return q, *fetch(q)
            except Exception as e:
                print(q, repr(e))
                if attempt == 2 or isinstance(e, (ValueError, zipfile.BadZipFile)):
                    return q, 0, repr(e)
                time.sleep(4)
    quarters = [f'{i//4}S{i%4+1}' for i in range(404,463)]
    quarters += [f"2026{m}{d}" for m in (10,11,12) for d in ("01","11","21") if (m,d)<=(12,"11")]
    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(process, quarters))
    with (out/'summary.csv').open('w', newline='') as f:
        csv.writer(f).writerows([['season','rows','sha256_or_error'], *results])
    seen = {}
    for q,n,h in results:
        if n and h in seen:
            raise ValueError((q,seen[h]))
        seen[h] = q
    fields = []
    records = []
    ids = set()
    for q,n,h in results:
        if not n:
            continue
        with (out/(q+'.csv')).open(encoding='utf-8-sig', newline='') as f:
            reader = csv.DictReader(f)
            for field in reader.fieldnames:
                if field not in fields:
                    fields.append(field)
            for row in reader:
                records.append(dict(row,公布期別=q))
                if row.get('編號'):
                    ids.add(row['編號'])
    print('UNIQUE IDS',len(ids),'ROWS',len(records))
    with (out/'banqiao_sales.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer = csv.DictWriter(f, ['公布期別']+fields)
        writer.writeheader()
        writer.writerows(records)
    print('TOTAL', sum(n for q,n,h in results))
    if any(not n for q,n,h in results if q > '101S3' or (len(h)!=64 and h!='no_city_file')):
        sys.exit(1)
