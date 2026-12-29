"""Run the scheme A ambiguity audit with preserved, verified source floors.

An advertising title or address cannot override authoritative 591/Sinyi/5168
floors. This audit reports suspected weak merges; it does not split homes.
"""

from collections import Counter, defaultdict

import audit_scheme_a_ambiguity as base
import compare_yungching_preview_v4 as matching

ORIGINAL_LISTING_FLOORS = base.listing_floors


def structured_listing_floors(x, company=False):
    if not x:
        return set()
    if company:
        raw = x.get("floor")
        if raw not in (None, ""):
            parsed = base.floors(raw)
            if parsed:
                return parsed
        return ORIGINAL_LISTING_FLOORS(x, company=True)

    verified = matching.verified_listing_floor_tokens(x)
    if verified:
        return verified
    # Unknown source floors remain unknown; do not infer from price or area.
    return ORIGINAL_LISTING_FLOORS(x, company=False)


def apply_company_recompute_guard(payload):
    """Quarantine unsupported auto-matches BEFORE independent audit and publication.

    No replacement candidate is chosen here. The same audit still runs on saved
    output afterwards and must pass its existing strict invariants.
    """
    groups = {x.get("groupId"): x for x in payload.get("propertyGroups") or []}
    company_by_road = defaultdict(list)
    for company in payload.get("companyListings") or []:
        company_by_road[company.get("road")].append(company)
    cases = []
    examined = 0
    original_floor_parser = base.listing_floors
    try:
        base.listing_floors = structured_listing_floors
        for row in payload.get("comparisons") or []:
            if row.get("status") != "company_match":
                continue
            examined += 1
            group = groups.get(row.get("groupId"))
            if group is None:
                # Missing groups are structural data corruption, not safe review.
                raise RuntimeError(f"automatic comparison has no group: {row.get('groupId')}")
            ranked = base.rank_company_candidates(group, company_by_road.get(group.get("road"), []))
            chosen_id = str((row.get("companyCandidate") or {}).get("id") or "")
            chosen = next((r for r in ranked if str(r[2].get("id") or "") == chosen_id), None)
            strong = [r for r in ranked if base.is_strong(r[0], r[3])]
            reasons = []
            if not ranked or not chosen or str(ranked[0][2].get("id") or "") != chosen_id:
                reasons.append("independent_rank_mismatch")
            if not chosen or not base.is_strong(chosen[0], chosen[3]):
                reasons.append("independent_evidence_not_strong")
            if len(strong) >= 2 and strong[0][0] - strong[1][0] <= 2:
                reasons.append("independent_strong_near_tie")
            if not reasons:
                continue
            record = {
                "groupId": row.get("groupId"),
                "chosenId": chosen_id,
                "chosenScore": chosen[0] if chosen else None,
                "chosenEvidence": chosen[3] if chosen else None,
                "recomputedTopId": ranked[0][2].get("id") if ranked else None,
                "topScore": ranked[0][0] if ranked else None,
                "reasons": reasons,
            }
            # Preserve candidate evidence for manual review, never auto-switch.
            row["status"] = "review"
            row["statusLabel"] = "待確認"
            row["companyRecomputeGuardReview"] = True
            row["companyRecomputeEvidence"] = record
            row["reason"] = (str(row.get("reason") or "").strip("；") +
                "；獨立樓層/坪數與候選複核未通過，禁止自動計入庫存，改列待確認").strip("；")
            cases.append(record)
    finally:
        base.listing_floors = original_floor_parser
    counts = Counter(str(x.get("status") or "unavailable") for x in payload.get("comparisons") or [])
    payload["counts"] = {k: counts.get(k, 0) for k in ("company_match", "review", "missing", "unavailable")}
    payload["companyRecomputeGuard"] = {
        "enabled": True, "examinedCompanyMatchCount": examined,
        "downgradedCount": len(cases), "groups": cases,
        "rule": "independent scoring must confirm the same strong top candidate without a strong near-tie; otherwise review, never choose an alternative",
    }
    return payload

def main():
    base.listing_floors = structured_listing_floors
    base.main()


if __name__ == "__main__":
    main()
