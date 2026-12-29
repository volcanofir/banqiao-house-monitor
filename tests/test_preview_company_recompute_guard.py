"""Regression: source-verified floors take precedence over advertising titles."""
import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
import audit_scheme_a_ambiguity as audit
import audit_scheme_a_ambiguity_v2 as guard
import compare_yungching_preview_v5 as v5
import compare_yungching_preview_v6 as v6
import compare_yungching_preview_v7 as v7
import compare_yungching_preview_v8 as v8

ROAD = "板橋區中山路二段"


def source(floor="7/10樓", title="板橋中山路二段電梯四房"):
    return {"id":"591:fixture","source":"591","road":ROAD,"size":"46.11坪","price":"1600萬",
            "title":title,"structuredFloor":floor,"floorSourceMode":"591_warelist_structured"}


def company(cid="YC:a", floor="4/7樓", price=2280):
    return {"id":cid,"road":ROAD,"title":"板橋中山路二段電梯四房",
            "area":46.05,"price":price,"floor":floor}


def payload(row, candidates, chosen="YC:a", status="company_match"):
    return {"propertyGroups":[{"groupId":"GROUP:fixture","road":ROAD,"sourceListings":[row]}],
            "companyListings":candidates,
            "comparisons":[{"groupId":"GROUP:fixture","status":status,"companyCandidate":{"id":chosen}}]}


class VerifiedFloorTests(unittest.TestCase):
    def test_structured_591_floor_beats_promotional_title(self):
        row=source(title="板橋中山路二段4樓電梯四房")
        with patch.object(v5,"floors_from_text",v7.safe_floor_numbers),patch.object(v5,"listing_floors",v6.structured_listing_floors):
            score,info=v5.company_score(row,company())
        self.assertEqual(score,-99)
        self.assertEqual(info["externalFloors"],[7])
        self.assertEqual(info["companyFloors"],[4])
        self.assertEqual(info["floorRelation"],"conflict")
        self.assertEqual(v8.safe_listing_floor_tokens_with_structured(row),{7})

    def test_compacted_member_keeps_verified_floor(self):
        row=source(title="4樓電梯四房")
        child=source()
        row.pop("structuredFloor"); row.pop("floorSourceMode")
        child.pop("source")
        row["mergedListings"]=[child]
        self.assertEqual(v6.structured_listing_floors(row),{7})
        self.assertEqual(v8.safe_listing_floor_tokens_with_structured(row),{7})

    def test_official_floor_ignores_glued_text(self):
        yc=company()
        yc["title"]="4樓"; yc["text"]="主32.333/3樓"
        with patch.object(v5,"floors_from_text",v7.safe_floor_numbers):
            self.assertEqual(v6.structured_listing_floors(yc,company=True),{4})


class IndependentReviewTests(unittest.TestCase):
    def test_hard_reject_top_is_review_even_if_same_id(self):
        p=payload(source(),[company()])
        guard.apply_company_recompute_guard(p)
        c=p["comparisons"][0]
        self.assertEqual(c["status"],"review")
        self.assertEqual(c["companyCandidate"]["id"],"YC:a")
        self.assertEqual(c["companyRecomputeEvidence"]["chosenScore"],-99)
        self.assertEqual(p["counts"]["company_match"],0)
        self.assertEqual(p["counts"]["review"],1)

    def test_rank_disagreement_does_not_auto_switch(self):
        p=payload(source(),[company(),company("YC:b","7/10樓",1600)])
        guard.apply_company_recompute_guard(p)
        c=p["comparisons"][0]
        self.assertEqual(c["status"],"review")
        self.assertEqual(c["companyCandidate"]["id"],"YC:a")
        self.assertEqual(c["companyRecomputeEvidence"]["recomputedTopId"],"YC:b")
        self.assertIn("independent_rank_mismatch",c["companyRecomputeEvidence"]["reasons"])

    def test_unique_strong_candidate_unchanged(self):
        p=payload(source(),[company("YC:a","7/10樓",1600),company("YC:b","4/7樓",1600)])
        old=copy.deepcopy(p["comparisons"])
        orig=audit.listing_floors
        guard.apply_company_recompute_guard(p)
        self.assertEqual(p["comparisons"],old)
        self.assertEqual(p["companyRecomputeGuard"]["downgradedCount"],0)
        self.assertIs(audit.listing_floors,orig)

    def test_two_strong_near_tie_goes_to_review(self):
        p=payload(source(),[company("YC:a","7/10樓",1600),company("YC:b","7/10樓",1600)])
        guard.apply_company_recompute_guard(p)
        self.assertEqual(p["comparisons"][0]["status"],"review")
        self.assertIn("independent_strong_near_tie",p["comparisons"][0]["companyRecomputeEvidence"]["reasons"])

    def test_preexisting_review_not_modified(self):
        p=payload(source(),[company()],status="review")
        old=copy.deepcopy(p["comparisons"])
        guard.apply_company_recompute_guard(p)
        self.assertEqual(p["comparisons"],old)
        self.assertEqual(p["companyRecomputeGuard"]["downgradedCount"],0)


if __name__=="__main__":
    unittest.main()
