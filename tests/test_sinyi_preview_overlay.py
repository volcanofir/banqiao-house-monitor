"""Safety regression for the independent Sinyi Preview overlay."""
import copy
import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from sinyi_preview_floor_enrich import overlay_verified_sinyi
from check_preview_source_freshness import SINYI_ROADS

SOURCE = "信義房屋"
OLD = "2026-12-10T03:30:00+00:00"
NEW = "2026-12-10T03:45:00+00:00"
NOW = datetime.fromisoformat("2026-12-10T03:46:00+00:00")
ROAD = "板橋區中山路二段"


def row(hid, price=1000, stamp=NEW):
    return dict(id=SOURCE + ":" + hid, houseId=hid, source=SOURCE,
                road=ROAD, price=f"{price}萬", size="25坪",
                sinyiApiSource="filterObject.php", sinyiApiVerifiedAt=stamp,
                sinyiIsOff=False, postTime=None, structuredFloor="3")


def feed(rows, stamp=NEW):
    return dict(source=SOURCE, previewOnly=True, complete=True,
                noOffmarketDecision=True, noAutomaticNewPropertyDecision=True,
                updatedAt=stamp, uniqueListingCount=len(rows),
                roadCounts=[dict(road=r, count=sum(x["road"] == r for x in rows))
                            for r in sorted(SINYI_ROADS)],
                runs={SOURCE: dict(status="ok", checkedAt=stamp, totalCount=len(rows))},
                listings=rows)


def canonical():
    a = row("A", 1000, OLD)
    a.update(active=True, firstSeenAt="2026-01-01T00:00:00+00:00",
             lastSeenAt=OLD, postTime="2026-01-01T00:00:00+00:00",
             sourcePublishedAt="2026-01-01T00:00:00+00:00",
             priceHistory=[dict(price=1000, at=OLD)])
    b = row("B", 2000, OLD)
    b.update(active=True, lastSeenAt=OLD)
    c = row("C", 3000, OLD)
    c.update(active=False, removedAt=OLD)
    return dict(updatedAt=OLD, runs={SOURCE: dict(status="ok", checkedAt=OLD),
                "591": dict(status="error")},
                listings=[a, b, c, dict(id="591:1", source="591", active=True)])


class OverlayTest(unittest.TestCase):
    def test_independent_even_if_591_failed_preserves_history(self):
        state = canonical()
        original = copy.deepcopy(state)
        result = overlay_verified_sinyi(state, feed([row("A", 950), row("D")]), now=NOW)
        self.assertEqual(state, original)
        self.assertEqual(result["updatedAt"], OLD)
        self.assertEqual(result["runs"]["591"]["status"], "error")
        self.assertEqual(result["runs"][SOURCE]["checkedAt"], NEW)
        self.assertEqual(result["runs"][SOURCE]["newCount"], 0)
        self.assertEqual(result["runs"][SOURCE]["removedCount"], 0)
        rows = {x["id"]: x for x in result["listings"]}
        a, b, c, d = [rows[SOURCE + ":" + x] for x in "ABCD"]
        self.assertEqual(a["firstSeenAt"], original["listings"][0]["firstSeenAt"])
        self.assertEqual(a["postTime"], original["listings"][0]["postTime"])
        self.assertEqual(a["priceChangeAmount"], 50)
        self.assertEqual(len(a["priceHistory"]), 2)
        self.assertFalse(b["active"])
        self.assertIsNone(b["removedAt"])
        self.assertEqual(c["removedAt"], OLD)
        self.assertIsNone(d["newAt"])
        self.assertEqual(rows["591:1"], original["listings"][-1])
        repeat = overlay_verified_sinyi(state, feed([row("A", 950), row("D")]),
                                       previous=result, now=NOW)
        self.assertEqual(repeat["listings"], result["listings"])

    def test_incomplete_duplicate_stale_or_older_never_replace(self):
        state = canonical()
        incomplete = feed([row("A")])
        incomplete["complete"] = False
        old = feed([row("A", stamp=OLD)], OLD)
        bad = feed([row("A"), row("A")])
        for snapshot in (None, incomplete, old, bad):
            self.assertEqual(overlay_verified_sinyi(state, snapshot, now=NOW), state)
        self.assertEqual(overlay_verified_sinyi(state, feed([row("A")]),
                         now=datetime.fromisoformat("2026-12-10T08:00:00+00:00")), state)

    def test_real_repository_snapshot(self):
        root = Path(__file__).resolve().parents[1]
        snapshot = json.loads((root / "docs/preview/sinyi-source.json").read_text(encoding="utf-8"))
        state = json.loads((root / "docs/data/listings.json").read_text(encoding="utf-8"))
        # Force the test to exercise the overlay even if canonical is newer.
        state["runs"][SOURCE]["checkedAt"] = "2000-01-01T00:00:00+00:00"
        now = datetime.fromisoformat(snapshot["updatedAt"].replace("Z", "+00:00"))
        original = copy.deepcopy(state)
        result = overlay_verified_sinyi(state, snapshot, now=now)
        self.assertEqual(state, original)
        self.assertEqual(result["updatedAt"], original["updatedAt"])
        self.assertEqual(result["runs"][SOURCE]["checkedAt"], snapshot["updatedAt"])
        self.assertEqual({x["id"] for x in result["listings"] if x.get("source") == SOURCE and x.get("active", True)},
                         {x["id"] for x in snapshot["listings"]})


if __name__ == "__main__":
    unittest.main()
