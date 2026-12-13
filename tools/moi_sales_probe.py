import csv, io, pathlib, time, urllib.request, zipfile, sys, hashlib

out = pathlib.Path('results')
out.mkdir(exist_ok=True)

def fetch(q):
    url = f'https://plvr.land.moi.gov.tw/DownloadSeason?season={q}&type=zip&fileName=lvr_landcsv.zip'
    with urllib.request.urlopen(url, timeout=90) as response:
        data = response.read()
    print(q, len(data), data[:4], flush=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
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
    if not rows or any(len(r)!=len(header) for r in rows):
        raise ValueError('empty or malformed Banqiao rows')
    with (out / (q+'.csv')).open('w', encoding='utf-8-sig', newline='') as f:
        csv.writer(f).writerows([header]+rows)
    print(q, 'Banqiao', len(rows), flush=True)
    return len(rows), hashlib.sha256(raw).hexdigest()

if __name__ == '__main__':
    fetch('112S1')
