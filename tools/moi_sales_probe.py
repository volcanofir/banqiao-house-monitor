import csv, io, pathlib, time, urllib.request, zipfile, sys, hashlib

out = pathlib.Path('results')
out.mkdir(exist_ok=True)

def fetch(q):
    url = f'https://plvr.land.moi.gov.tw/DownloadSeason?season={q}&type=zip&fileName=lvr_landcsv.zip'
    if q.isdigit():
        url = f"https://plvr.land.moi.gov.tw/DownloadHistory?fileName={q}&type=history"
    with urllib.request.urlopen(url, timeout=90) as response:
        data = response.read()
    print(q, len(data), data[:4], flush=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        print(q, [x for x in z.namelist() if "f_lvr_land_a" in x.lower()][:6])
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
    quarters = [f'{i//4}S{i%4+1}' for i in range(404,407)]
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
    print('TOTAL', sum(n for q,n,h in results))
    if any(not n for q,n,h in results if q > '101S3' or len(h)!=64):
        sys.exit(1)
