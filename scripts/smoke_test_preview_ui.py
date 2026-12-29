"""Browser smoke test for the complete Preview UI.

The gate covers canonical sale data, current-change filtering, rental switching/new-label
rules, off-market history and stale-source suppression. A Preview that fails any of these
checks must not be promoted.
"""

import json
import re
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

PORT = 8765
ROOT = Path("docs")
URL = f"http://127.0.0.1:{PORT}/preview/"
SOURCE_DATA = ROOT / "data" / "listings.json"
GAP_DATA = ROOT / "preview" / "company-gap.json"
RENTAL_DATA = ROOT / "preview" / "rental-data.json"
RAKUYA_DATA = ROOT / "preview" / "rakuya-seven-roads.json"
AUG24_BASELINE = datetime.fromisoformat("2026-08-24T16:00:00+00:00")


def wait_server():
    deadline = time.time() + 10
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(URL, timeout=1) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.2)
    raise RuntimeError("Preview local HTTP server did not become ready")


def number(text):
    m = re.search(r"\d+", str(text or ""))
    return int(m.group(0)) if m else None


def parse_stamp(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def expected_rental_new(payload):
    configured = parse_stamp(payload.get("newListingBaselineAt")) or AUG24_BASELINE
    baseline = max(configured, AUG24_BASELINE)
    days = int(payload.get("newListingWindowDays") or 3)
    now = datetime.now(timezone.utc)
    count = 0
    for row in payload.get("listings") or []:
        first = parse_stamp((row or {}).get("firstSeenAt"))
        if first is None or first < baseline:
            continue
        age = (now - first).total_seconds()
        if 0 <= age < days * 86400:
            count += 1
    return count


def main():
    required = [
        ROOT / "preview" / "index.html",
        GAP_DATA,
        ROOT / "preview" / "scheme-a-verification.json",
        SOURCE_DATA,
        RENTAL_DATA,
        RAKUYA_DATA,
    ]
    missing = [str(p) for p in required if not p.exists()]
    if missing:
        raise RuntimeError(f"Preview smoke prerequisites missing: {missing}")

    gap_payload = json.loads(GAP_DATA.read_text(encoding="utf-8"))
    source_payload = json.loads((ROOT / "preview" / "preview-monitor-state.json").read_text(encoding="utf-8"))
    rental_payload = json.loads(RENTAL_DATA.read_text(encoding="utf-8"))
    rakuya_payload = json.loads(RAKUYA_DATA.read_text(encoding="utf-8"))
    offmarket_count = int(gap_payload.get("recentOffMarketCount") or 0)
    rental_count = len(rental_payload.get("listings") or [])
    raw_rental_new_count = expected_rental_new(rental_payload)
    assert gap_payload.get("recentOffMarketRetentionDays") == 10
    assert offmarket_count == len(gap_payload.get("recentOffMarketGroups") or [])
    assert rental_payload.get("market") == "rent"
    assert int((rental_payload.get("counts") or {}).get("total") or 0) == rental_count
    assert gap_payload.get("rakuyaIntegrated") is True
    assert (gap_payload.get("rakuyaSnapshot") or {}).get("complete") is True
    assert rakuya_payload.get("complete") is True
    assert int((gap_payload.get("rakuyaGrouping") or {}).get("inputCount") or -1) == int(rakuya_payload.get("uniqueListingCount") or -2)

    server = subprocess.Popen(
        [sys.executable, "-m", "http.server", str(PORT), "--bind", "127.0.0.1", "--directory", str(ROOT)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        wait_server()
        console_errors = []
        page_errors = []
        failed_requests = []

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--disable-dev-shm-usage"])
            page = browser.new_page(viewport={"width": 390, "height": 844}, locale="zh-TW")

            def on_console(msg):
                if msg.type != "error":
                    return
                text = msg.text or ""
                if text.startswith("Failed to load resource"):
                    return
                console_errors.append(text)

            page.on("console", on_console)
            page.on("pageerror", lambda exc: page_errors.append(str(exc)))
            page.on("requestfailed", lambda req: failed_requests.append(f"{req.method} {req.url}: {req.failure}"))

            response = page.goto(URL, wait_until="networkidle", timeout=30000)
            assert response is not None and response.status == 200
            page.wait_for_function("document.querySelector('#mGroups')?.textContent !== '-'", timeout=15000)

            updated = page.locator("#updated").inner_text()
            if "比對資料同步中" in updated:
                diag = page.evaluate("""() => ({
                    dataUpdatedAt: DATA?.updatedAt,
                    gapSourceDataUpdatedAt: GAP?.sourceDataUpdatedAt,
                    verifySourceDataUpdatedAt: VERIFY?.sourceDataUpdatedAt,
                    gapCompanySnapshotCapturedAt: GAP?.companySnapshotCapturedAt,
                    verifySnapshotCapturedAt: VERIFY?.snapshotCapturedAt,
                    gapGeneratedAt: GAP?.generatedAt,
                    verifyCompanyGapGeneratedAt: VERIFY?.companyGapGeneratedAt,
                    verifyIntegrityVersion: VERIFY?.integrityVersion,
                    verifyCanonicalPublisher: VERIFY?.canonicalPublisher,
                    verifyValid: VERIFY?.valid,
                    verifyScheme: VERIFY?.scheme,
                    gapCompanyListingCount: GAP?.companyListingCount,
                    verifyCompanyListingCount: VERIFY?.companyListingCount,
                    gapPropertyGroupCount: GAP?.propertyGroupCount,
                    verifyPropertyGroupCount: VERIFY?.propertyGroupCount,
                    gapRawListingCount: GAP?.rawListingCount,
                    verifyRawListingCount: VERIFY?.rawListingCount,
                    gapComparisonCount: (GAP?.comparisons||[]).length,
                    verifyComparisonCount: VERIFY?.comparisonCount,
                    gapCounts: GAP?.counts,
                    verifyCounts: VERIFY?.counts,
                    sinyiComplete: VERIFY?.sinyiFloorEnrichment?.complete,
                    verificationMatches: verificationMatches(DATA,GAP,VERIFY)
                })""")
                raise AssertionError(f"Preview integrity runtime mismatch: {json.dumps(diag, ensure_ascii=False)}")
            assert "讀取失敗" not in updated, updated
            assert "完整性驗證未通過" not in updated, updated
            assert "委託比對：" in updated, updated
            assert page.locator("#updated br").count() == 1

            for selector in ("#mRoads", "#mGroups", "#mNew", "#mMerged", "#cStock", "#cReview", "#cMissing", "#cUnavailable"):
                text = page.locator(selector).inner_text().strip()
                assert text not in ("", "-"), (selector, text)
                assert number(text) is not None, (selector, text)

            assert number(page.locator("#cUnavailable").inner_text()) == offmarket_count
            assert page.locator("#sources .source-card").count() == 4
            # Four sale platforms must show raw source IDs and grouped homes
            # with comparable units (never 591 estimated homes as raw IDs).
            page.wait_for_function(
                "() => ['591','信義房屋','樂屋網','5168'].every(n => Object.prototype.hasOwnProperty.call(liveSourceReports,n))",
                timeout=15000,
            )
            source_metrics = page.evaluate("""() => {
                const groups=GAP.propertyGroups||[];
                return ['591','信義房屋','樂屋網','5168'].map(name => ({
                    ids: liveSourceReports[name]?.count,
                    homes:groups.filter(g=>(g.sources||[]).includes(name)).length,
                    error:!!liveSourceReports[name]?.error,
                    ok:liveSourceReports[name]?.ok===true,
                    updatedAt:liveSourceReports[name]?.at
                }));
            }""")
            for i, metrics in enumerate(source_metrics):
                assert not metrics["error"], (i,metrics)
                card_text = page.locator("#sources .source-card").nth(i).inner_text()
                assert f"刊登 ID {metrics['ids']} 筆" in card_text, (i,card_text,metrics)
                assert f"最近整併 {metrics['homes']} 戶" in card_text, (i,card_text,metrics)
                assert "最近成功檢查：" in card_text, (i,card_text)
            sinyi_status = page.evaluate("""() => {
                const real=liveSourceReports['信義房屋'], run=DATA.runs['信義房屋'];
                const now=Date.now();
                try {
                    DATA.runs['信義房屋']={...run,status:'ok',checkedAt:new Date(now).toISOString()};
                    liveSourceReports['信義房屋']={...real,ok:true,at:new Date(now-5*3600000).toISOString()};
                    applyLiveSourceReports();
                    const card=document.querySelectorAll('#sources .source-card')[1];
                    return [card.querySelector('.badge').textContent,
                            card.textContent.includes('清單採用的檢查時間'),
                            card.textContent.includes('獨立來源待更新')];
                } finally {
                    DATA.runs['信義房屋']=run;
                    liveSourceReports['信義房屋']=real;
                    applyLiveSourceReports();
                }
            }""")
            assert sinyi_status == ["資料過期", True, True], sinyi_status
            known_591=json.loads((ROOT / "591-preview" / "snapshot.json").read_text(encoding="utf-8"))
            assert source_metrics[0]["ids"] == known_591["counts"]["totalListings"]
            # Verified 591 wareList must not be mislabeled abnormal by the UI parser.
            assert known_591["source"] == "591_public_warelist_initial_state"
            assert source_metrics[0]["ok"] is True, source_metrics[0]
            assert page.evaluate("verificationMatches(DATA,GAP,VERIFY)") is True
            # Simulate the 591 source remaining untouched for five hours:
            # stale data must be disclosed instead of displaying a false "正常".
            stale_badge = page.evaluate("""() => {
                const last=Date.parse(liveSourceReports['591']?.at||DATA?.runs?.['591']?.checkedAt||'');
                if (!Number.isFinite(last)) throw new Error('591 checkedAt missing');
                const originalNow=Date.now;
                try {
                    Date.now=()=>last+5*60*60*1000;
                    render();
                    return document.querySelector('#sources .source-card:first-child .badge')?.textContent;
                } finally {
                    Date.now=originalNow;
                    render();
                }
            }""")
            assert stale_badge == "資料過期", stale_badge
            assert page.locator('.source-tab[data-source="rakuya"]').count() == 1
            assert page.locator('.source-tab[data-source="houseprice"]').count() == 1
            assert page.locator("#rakuyaPanel").count() == 0
            assert page.evaluate("GAP && GAP.rakuyaIntegrated === true") is True
            assert page.evaluate("GAP && GAP.housepriceIntegrated === true") is True
            rakuya_group_count = int(page.evaluate("(GAP.propertyGroups||[]).filter(g=>(g.sources||[]).includes('樂屋網')).length") or 0)
            houseprice_group_count = int(page.evaluate("(GAP.propertyGroups||[]).filter(g=>(g.sources||[]).includes('5168')).length") or 0)
            assert rakuya_group_count > 0
            assert houseprice_group_count > 0
            page.locator('.source-tab[data-source="rakuya"]').click()
            assert "active" in (page.locator('.source-tab[data-source="rakuya"]').get_attribute("class") or "")
            assert page.locator("#groups .item").count() == rakuya_group_count
            assert page.locator('#groups .item .pill').filter(has_text="樂屋網").count() >= 1
            page.locator('.source-tab[data-source="houseprice"]').click()
            assert "active" in (page.locator('.source-tab[data-source="houseprice"]').get_attribute("class") or "")
            assert page.locator("#groups .item").count() == houseprice_group_count
            assert page.locator('#groups .item .pill').filter(has_text="5168").count() >= 1
            page.locator('.source-tab[data-source="all"]').click()
            assert page.locator("#groups .road-group").count() >= 1
            assert page.locator(".market-btn").count() == 2
            assert page.evaluate("VERIFY && VERIFY.valid === true") is True
            assert page.evaluate("verificationMatches(DATA, GAP, VERIFY)") is True
            identity = page.evaluate("""() => {
                const flagged=(GAP.propertyGroups||[]).filter(g=>g.identityReviewRequired);
                return {count:flagged.length,
                    expected:GAP.propertyIdentityGuard?.reviewGroupCount,
                    allReview:flagged.every(g=>cmp(g)?.status==='review'),
                    allExplain:flagged.every(g=>candidateLine(g).includes('同戶待確認：樓層')),
                    badgeCount:[...document.querySelectorAll('#groups .item .pill')].filter(e=>e.textContent==='同戶待確認').length,
                    manifest:VERIFY.propertyIdentityGuard?.reviewGroupCount};
            }""")
            assert identity["count"] == identity["expected"] == identity["manifest"], identity
            assert identity["allReview"] and identity["allExplain"], identity
            assert identity["badgeCount"] == identity["count"], identity

            assert page.evaluate("typeof groupChangeInfo === 'function'") is True
            assert page.evaluate("typeof currentChangedGroups === 'function'") is True
            assert page.locator('#state option[value="changed"]').count() == 1
            assert page.locator('#state option[value="changed"]').inner_text() == "本次異動"

            # A price change on a nested ad must not be attributed to its parent.
            price_case = page.evaluate("""() => {
                const at=new Date(monitorRunMs()).toISOString();
                const change=(id,price,old)=>({id,effectivePrice:price,
                  priceHistory:[{at:'2026-01-01',price:old},{at,price}]});
                const other=change('test:other',1488,1480);
                const main={id:'test:main',effectivePrice:1480,mergedListings:[other]};
                const g={primaryId:main.id,effectivePrice:1480,sourceListings:[main]};
                const info=groupChangeInfo(g);
                const line=changePriceLine(g);
                other.effectivePrice=1470;
                const mismatch=groupChangeInfo(g).changed;
                main.mergedListings=[change('test:other',1470,1510)];
                main.priceHistory=change(main.id,1480,1460).priceHistory;
                const both=groupChangeInfo(g);
                return [info.priceChange,info.priceChanges.length,info.changed,info.range,
                        line.includes('其他刊登 test:other'),mismatch,
                        both.priceChange?.id,both.priceChanges.some(p=>p.delta<0)];
            }""")
            assert price_case == [None, 1, True, [1480, 1488], True, False, "test:main", True], price_case
            assert (ROOT / "preview" / "index.html").read_text(encoding="utf-8").count(
                ".compare-card strong.metric-filter-link,.metric strong.metric-filter-link{") == 1

            current_changed = int(page.evaluate("currentChangedGroups().length") or 0)
            page.select_option("#state", "changed")
            assert page.locator("#groups .item").count() == current_changed
            assert page.locator('#groups .item[data-change="1"]').count() == current_changed
            if current_changed:
                change_text = page.locator("#groups").text_content() or ""
                assert any(label in change_text for label in ("本次新進", "降價", "漲價", "本次下架")), change_text
            page.select_option("#state", "all")

            sale_new_count = int(page.evaluate("(GAP.propertyGroups||[]).filter(isNew).length") or 0)
            assert number(page.locator("#mNew").inner_text()) == sale_new_count
            page.locator('.source-tab[data-source="591"]').click()
            page.select_option("#companyState", "missing")
            page.locator("#mNew").click()
            assert page.locator("#state").input_value() == "new"
            assert page.locator("#companyState").input_value() == "all"
            assert "active" in (page.locator('.source-tab[data-source="all"]').get_attribute("class") or "")
            assert page.locator("#groups .item").count() == sale_new_count
            if sale_new_count:
                new_case_badges = page.locator('#groups .item .pill').filter(has_text="新進案件")
                assert new_case_badges.count() == sale_new_count, (new_case_badges.count(), sale_new_count)
            page.select_option("#state", "all")

            page.locator('.source-tab[data-source="591"]').click()
            assert "active" in (page.locator('.source-tab[data-source="591"]').get_attribute("class") or "")
            page.select_option("#sort", "priceDesc")
            page.select_option("#companyState", "missing")
            page.select_option("#companyState", "all")
            page.locator('.source-tab[data-source="all"]').click()

            page.select_option("#state", "removed")
            if offmarket_count:
                page.wait_for_function("document.querySelectorAll('#groups .item').length > 0", timeout=5000)
                items = page.locator("#groups .item")
                assert items.count() == offmarket_count
                removed_texts = [(items.nth(i).text_content() or "") for i in range(items.count())]
                assert all("下架：" in text for text in removed_texts), removed_texts
                offmarket_badges = page.locator('#groups .item .pill').filter(has_text="已下架")
                assert offmarket_badges.count() == offmarket_count, offmarket_badges.count()
                assert page.evaluate(
                    "(GAP.recentOffMarketGroups||[]).every(g => g.offMarket===true && g.active===false && !!g.removedAt)"
                ) is True
            else:
                assert page.locator("#groups .road-group").count() == 0
            page.select_option("#state", "all")

            page.locator('.market-btn[data-market="rent"]').click()
            # Rental data is fetched asynchronously. Wait for the actual
            # verified rental render instead of reading the sale header just
            # after switching tabs (a race on slower GitHub runners).
            try:
                page.wait_for_function(
                    "() => MARKET_MODE==='rent' && RENT?.market==='rent' && document.querySelector('#updated')?.textContent.includes('租屋資料最近更新')",
                    timeout=15000,
                )
            except Exception:
                print("Rental switch diagnostics:", page.evaluate("""() => ({
                    market:MARKET_MODE, rentalUpdatedAt:RENT?.updatedAt,
                    rentalRows:RENT?.listings?.length,
                    updated:document.querySelector('#updated')?.textContent,
                    listTitle:document.querySelector('#listTitle')?.textContent,
                    sourceCards:document.querySelectorAll('#sources .source-card').length
                })"""), "pageErrors:",page_errors,"requestFailures:",failed_requests,flush=True)
                raise
            assert page.locator("#companyPanel").evaluate("el => getComputedStyle(el).display") == "none"
            assert page.locator("#companyState").evaluate("el => getComputedStyle(el).display") == "none"
            assert page.locator("#state").evaluate("el => getComputedStyle(el).display") != "none"
            assert page.locator("#state option").count() == 2
            assert page.locator("#state option").nth(0).inner_text() == "全部案件"
            assert page.locator("#state option").nth(1).inner_text() == "新案"
            # Every source row belongs to exactly one card, including conflicts.
            assert page.evaluate("RENT.listings.filter(rentalIsNew).length") == raw_rental_new_count
            partitions = page.evaluate("""() => {
                const ids=new Map(RENT.listings.map((x,i)=>[x,i]));
                return rentalGroups(RENT.listings).map(g=>g.members.map(m=>ids.get(m)));
            }""")
            assert sorted(i for part in partitions for i in part) == list(range(rental_count))
            rental_groups = []
            for part in partitions:
                members = [rental_payload["listings"][i] for i in part]
                if len(members) > 1:
                    for key in ("url", "road", "address", "rent"):
                        assert members[0][key] and len({x[key] for x in members}) == 1, members
                    sizes = [float(x["size"]) for x in members]
                    assert min(sizes) > 0 and max(sizes) - min(sizes) <= 0.01000001
                    floors = {re.sub(r"[Ff樓\s]", "", x["floor"]) for x in members if x.get("floor")}
                    assert len(floors) <= 1
                first = min((parse_stamp(x.get("firstSeenAt")) for x in members if parse_stamp(x.get("firstSeenAt"))), default=None)
                rental_groups.append({"firstSeenAt": first.isoformat() if first else None})
            rental_group_count = len(partitions)
            rental_new_count = expected_rental_new(dict(rental_payload, listings=rental_groups))
            assert number(page.locator("#mMerged").inner_text()) == rental_count
            assert number(page.locator("#mGroups").inner_text()) == rental_group_count
            assert page.locator("#groups .rent-item").count() == rental_group_count
            assert page.locator("#groups .rent-item .merge-row").count() == sum(len(p) for p in partitions if len(p)>1)
            rental_case = page.evaluate("""() => {
                const a={url:'https://rent.591.com.tw/1234',source:'591',address:'A',road:'B',
                    floor:'3F/5F',size:20,rent:16000,firstSeenAt:'2026-10-15'};
                const b={...a,source:'5168',floor:'3/5樓',firstSeenAt:'2026-10-01'};
                const pair=rentalGroups([a,b]);
                const conflicts=['rent','size','floor','address'].map(k=>
                  rentalGroups([a,{...b,[k]:k==='floor'?'2/5樓':'1'}]).filter(x=>x.conflict).length);
                return [pair.length,pair[0].firstSeenAt,...conflicts,
                        rentalGroups([a,{...b,url:''}]).length];
            }""")
            assert rental_case == [1, "2026-10-01", 2, 2, 2, 2, 2], rental_case
            assert number(page.locator("#mNew").inner_text()) == rental_new_count
            assert page.evaluate("typeof rentalIsNew === 'function'") is True
            assert page.locator("#sources .source-card").count() == 4
            rental_updated = page.locator("#updated").inner_text()
            assert "租屋資料最近更新" in rental_updated
            assert "新案以本監控首次抓到時間計算" in rental_updated
            assert "標籤保留" in rental_updated
            assert page.locator("#updated br").count() == 1
            assert "租金" in page.locator("#sort option").nth(1).inner_text()
            if rental_count:
                assert page.locator("#groups .rent-item").count() >= 1
            new_badges = page.locator('#groups .rent-item .pill').filter(has_text="新案")
            assert new_badges.count() == rental_new_count, (new_badges.count(), rental_new_count)

            page.select_option("#state", "new")
            assert page.locator("#groups .rent-item").count() == rental_new_count
            assert page.locator('#groups .rent-item .pill').filter(has_text="新案").count() == rental_new_count
            page.select_option("#state", "all")
            assert page.locator("#groups .rent-item").count() == rental_group_count

            for tab, name in (("sinyi", "信義房屋"), ("rakuya", "樂屋網"), ("houseprice", "5168"), ("591", "591")):
                page.locator(f'.source-tab[data-source="{tab}"]').click()
                expected = sum(any(rental_payload["listings"][i]["source"] == name for i in p) for p in partitions)
                assert page.locator("#groups .rent-item").count() == expected, name
            page.select_option("#sort", "priceAsc")

            page.locator('.market-btn[data-market="sale"]').click()
            page.wait_for_function("MARKET_MODE === 'sale' && document.querySelector('#companyPanel')?.style.display !== 'none'", timeout=5000)
            assert page.evaluate("verificationMatches(DATA, GAP, VERIFY)") is True
            assert "售價" in page.locator("#sort option").nth(1).inner_text()
            assert "委託比對：" in page.locator("#updated").inner_text()
            assert page.locator("#updated br").count() == 1
            assert page.locator("#state option").count() == 5
            assert page.locator("#state option").nth(0).inner_text() == "全部上架狀態"
            assert page.locator("#state option").nth(3).inner_text() == "本次異動"
            assert page.locator("#state option").nth(4).inner_text() == "已下架"

            # Only test the outer road details; cards contain their own nested details.
            page.locator('button[data-mode="roads"]').click()
            road_groups = page.locator("#groups > details.road-group")
            if road_groups.count() >= 2:
                road_groups.nth(0).locator(":scope > summary").click()
                assert road_groups.nth(0).get_attribute("open") is not None
                road_groups.nth(1).locator(":scope > summary").click()
                page.wait_for_function(
                    "() => { const g=document.querySelectorAll('#groups > details.road-group'); return g.length < 2 || (g[1].open && !g[0].open); }",
                    timeout=3000,
                )
                assert road_groups.nth(1).get_attribute("open") is not None
                assert road_groups.nth(0).get_attribute("open") is None

            assert not page_errors, page_errors
            meaningful_failed = [x for x in failed_requests if not any(k in x for k in ("favicon", "icon-safe"))]
            assert not meaningful_failed, meaningful_failed
            assert not console_errors, console_errors

            stale_page = browser.new_page(viewport={"width": 390, "height": 844}, locale="zh-TW")
            stale_errors = []
            stale_page.on("pageerror", lambda exc: stale_errors.append(str(exc)))
            source_payload = json.loads((ROOT / "preview" / "preview-monitor-state.json").read_text(encoding="utf-8"))
            source_payload["updatedAt"] = "2099-01-01T00:00:00+00:00"

            def serve_newer_source(route):
                route.fulfill(
                    status=200,
                    content_type="application/json; charset=utf-8",
                    body=json.dumps(source_payload, ensure_ascii=False),
                )

            stale_page.route("**/preview/preview-monitor-state.json*", serve_newer_source)
            stale_response = stale_page.goto(URL, wait_until="networkidle", timeout=30000)
            assert stale_response is not None and stale_response.status == 200
            stale_page.wait_for_function(
                "document.querySelector('#updated')?.textContent.includes('公司比對資料同步中')",
                timeout=15000,
            )
            assert "案件清單暫停顯示" in stale_page.locator("#groups").inner_text()
            for selector in ("#mGroups", "#mNew", "#mMerged", "#cStock", "#cReview", "#cMissing", "#cUnavailable"):
                assert stale_page.locator(selector).inner_text().strip() == "—", selector
            assert stale_page.locator("#groups .road-group").count() == 0
            assert not stale_errors, stale_errors
            stale_page.close()

            browser.close()

        print(
            f"Preview UI smoke test passed: sale integrity, {rakuya_group_count} integrated Rakuya group(s), {sale_new_count} clickable sale new group(s), "
            f"{current_changed} current-change group(s), {offmarket_count} off-market group(s), {rental_count} rental listing(s) in {rental_group_count} groups, "
            f"{rental_new_count} rental new badge/filter result(s), four rental source cards, two-line update notes, "
            "single-open road accordion, market switching and stale-source suppression"
        )
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()


if __name__ == "__main__":
    main()
