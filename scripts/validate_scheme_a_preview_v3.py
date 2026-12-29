"""Scheme A v3 release gate: v2 integrity + source freshness + Sinyi floors + near-tie safety."""

import json
from pathlib import Path

import validate_scheme_a_preview_v2 as v2

GAP = Path("docs/preview/company-gap.json")
SINYI_STATS = Path("docs/preview/sinyi-floor-enrichment.json")
SOURCE_DATA = Path("docs/data/listings.json")
UI_SOURCE = Path("docs/preview/preview-monitor-state.json")


def main():
    v2.main()
    p = json.loads(GAP.read_text(encoding="utf-8"))
    stats = json.loads(SINYI_STATS.read_text(encoding="utf-8"))
    source = json.loads(SOURCE_DATA.read_text(encoding="utf-8"))

    assert p.get("mode") == "preview_only_591_sinyi_rakuya_5168_grouping_then_company_v11", p.get("mode")
    assert p.get("rakuyaIntegrated") is True, p.get("rakuyaIntegrated")
    assert p.get("housepriceIntegrated") is True, p.get("housepriceIntegrated")
    rk = p.get("rakuyaSnapshot") or {}
    assert rk.get("complete") is True, rk
    assert int(rk.get("totalCount") or 0) > 0, rk
    grouping = p.get("rakuyaGrouping") or {}
    assert int(grouping.get("inputCount") or 0) == int(rk.get("uniqueListingCount") or 0), (grouping, rk)
    hp = p.get("housepriceSnapshot") or {}
    assert hp.get("complete") is True, hp
    assert int(hp.get("totalCount") or 0) > 0, hp
    hp_grouping = p.get("housepriceGrouping") or {}
    assert int(hp_grouping.get("inputCount") or 0) == int(hp.get("uniqueListingCount") or 0), (hp_grouping, hp)
    assert p.get("sinyiStructuredFloorMatching") is True, p.get("sinyiStructuredFloorMatching")
    # Same Preview UI state + same comparator; no 591 edits to canonical history.
    overlaid = json.loads(UI_SOURCE.read_text(encoding="utf-8"))
    w = p.get("preview591Warelist") or {}
    ui_w = (overlaid.get("previewSources") or {}).get("591") or {}
    assert w.get("mode") == "warelist_preview" and w.get("complete") is True, w
    assert ui_w.get("updatedAt") == w.get("updatedAt"), (ui_w, w)
    assert overlaid.get("updatedAt") == source.get("updatedAt")
    assert w.get("missingIdIsNotDelisting") is True and w.get("newIdIsNotNewProperty") is True
    assert sum(x.get("source") == "591" for x in overlaid.get("listings") or []) > 0


    # The visible monitor data and the company comparison must come from the same
    # source snapshot. This prevents a valid-but-stale company-gap from being shown
    # alongside a newer 591/Sinyi monitor commit.
    source_updated = source.get("updatedAt")
    gap_source_updated = p.get("sourceDataUpdatedAt")
    assert source_updated and gap_source_updated, (source_updated, gap_source_updated)
    assert source_updated == gap_source_updated, (source_updated, gap_source_updated)

    embedded = p.get("sinyiFloorEnrichment") or {}
    assert stats.get("complete") is True, stats
    assert embedded.get("complete") is True, embedded
    for key in ("activeSinyiCount", "matchedOfficialCount", "appliedCount"):
        assert int(stats.get(key) or 0) == int(embedded.get(key) or 0), (key, stats.get(key), embedded.get(key))
    sinyi_overlay = (overlaid.get("previewSources") or {}).get("信義房屋")
    if sinyi_overlay:
        run = (overlaid.get("runs") or {}).get("信義房屋") or {}
        assert run.get("checkedAt") == sinyi_overlay["updatedAt"] == stats.get("sourceRunCheckedAt") == embedded.get("sourceRunCheckedAt")
        observed_ids = {x["id"] for x in overlaid.get("listings", []) if x.get("source") == "信義房屋" and x.get("active", True)}
        independent = json.loads(Path("docs/preview/sinyi-source.json").read_text(encoding="utf-8"))
        assert independent.get("updatedAt") == sinyi_overlay["updatedAt"], "Sinyi feed changed during build"
        assert observed_ids == {x["id"] for x in independent["listings"]}
        assert len(observed_ids) == sinyi_overlay["uniqueListingCount"]
    active = int(stats.get("activeSinyiCount") or 0)
    matched = int(stats.get("matchedOfficialCount") or 0)
    applied = int(stats.get("appliedCount") or 0)
    assert active > 0, stats
    assert active == matched == applied, stats
    assert not (stats.get("missingActiveIds") or []), stats.get("missingActiveIds")
    assert all((x or {}).get("allHttp200") is True for x in (stats.get("roadStatus") or {}).values()), stats.get("roadStatus")

    identity = p.get("propertyIdentityGuard") or {}
    assert identity.get("enabled") is True, identity
    flagged = {g["groupId"] for g in p["propertyGroups"] if g.get("identityReviewRequired")}
    reviewed = {r["groupId"] for r in p["comparisons"] if r.get("propertyIdentityGuardReview") and r.get("status")=="review"}
    assert flagged == reviewed == {g["groupId"] for g in identity["groups"]}
    assert len(flagged) == identity["reviewGroupCount"]
    assert all(g.get("provisionalCrossPlatformGroup") is True for g in p["propertyGroups"] if g["groupId"] in flagged and g.get("crossPlatformMerged"))
    assert p["confirmedCrossPlatformMergedGroupCount"] == sum(bool(g.get("crossPlatformMerged")) and g["groupId"] not in flagged for g in p["propertyGroups"])
    guard = p.get("companyNearTieGuard") or {}
    assert guard.get("enabled") is True, guard
    assert int(guard.get("remainingAutoNearTieCount") or 0) == 0, guard

    review_guard_rows = 0
    for row in p.get("comparisons") or []:
        if row.get("companyNearTieStrong") is True:
            assert row.get("status") == "review", row
            assert row.get("companyNearTieGuardReview") is True, row
            candidates = row.get("companyNearTieCandidates") or []
            assert len(candidates) >= 2, row
            assert str(candidates[0].get("id")) != str(candidates[1].get("id")), row
            review_guard_rows += 1
        assert not (row.get("status") == "company_match" and row.get("companyNearTieStrong") is True), row

    assert review_guard_rows == int(guard.get("downgradedCount") or 0), (review_guard_rows, guard)

    print(json.dumps({
        "scheme": "A",
        "validator": "v3-source-freshness-sinyi-floor-neartie",
        "sourceDataUpdatedAt": source_updated,
        "sinyiActive": active,
        "sinyiOfficialMatched": matched,
        "sinyiWithStructuredFloor": stats.get("withStructuredFloorValueCount"),
        "nearTieDowngraded": guard.get("downgradedCount"),
        "rakuyaInput": (p.get("rakuyaGrouping") or {}).get("inputCount"),
        "rakuyaRegrouped": (p.get("rakuyaGrouping") or {}).get("regroupedCount"),
        "rakuyaAttached": (p.get("rakuyaGrouping") or {}).get("attachedToExistingGroupCount"),
        "housepriceInput": (p.get("housepriceGrouping") or {}).get("inputCount"),
        "housepriceRegrouped": (p.get("housepriceGrouping") or {}).get("regroupedCount"),
        "housepriceAttached": (p.get("housepriceGrouping") or {}).get("attachedToExistingGroupCount"),
        "remainingAutoNearTie": guard.get("remainingAutoNearTieCount"),
        "valid": True,
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
