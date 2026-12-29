import copy
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from preview_property_identity_guard import source_floor,pair_reasons,apply_identity_guard

def ad(key, source="591", floor=None, title="測試甲", active=True):
    return {"id":key,"source":source,"road":"板橋區中山路二段","size":"25坪","price":"1000萬",
            "title":title,"active":active,"floorSourceMode":"591_warelist_structured","structuredFloor":floor}

def payload(a,b,status="company_match"):
    return {"propertyGroups":[{"groupId":"GROUP:door-key","primaryId":a["id"],"sources":[a["source"],b["source"]],
               "sourceListings":[a,b],"rawListingCount":2,"crossPlatformMerged":a["source"]!=b["source"]}],
            "comparisons":[{"groupId":"GROUP:door-key","status":status,"statusLabel":"庫存","matchInfo":{"companyFloors":[3]}}],
            "crossPlatformMergedGroupCount":int(a["source"]!=b["source"])}

class TestIdentity(unittest.TestCase):
    def test_total_not_subject_floor(self):
        self.assertEqual(source_floor(dict(source="樂屋網",floor="整棟/2樓")),(set(),2))
        self.assertEqual(source_floor(dict(source="樂屋網",floor="1~2/2樓")),({1,2},2))
        self.assertEqual(source_floor(ad("A",floor="3/7樓")),({3},7))
        self.assertEqual(source_floor(ad("A",floor=None)),(set(),None))
    def test_source_conflicts(self):
        self.assertIn("floor_conflict",pair_reasons(ad("A",floor="3/7樓"),ad("B",floor="4/7樓")))
        self.assertIn("total_floor_conflict",pair_reasons(ad("A",floor="1/3樓"),dict(ad("B",source="樂屋網"),floor="整棟/2樓")))
    def test_area_conflict_only_when_both_verified(self):
        a=dict(ad("A",floor="3/7樓"),verifiedMainArea=20,verifiedAttachedArea=1)
        b=dict(ad("B",floor="3/7樓"),verifiedMainArea=20.01,verifiedAttachedArea=1.01)
        self.assertEqual(pair_reasons(a,b),[])
        b["verifiedMainArea"]=20.1; b["verifiedAttachedArea"]=0
        self.assertIn("main_area_conflict",pair_reasons(a,b));self.assertIn("attached_area_conflict",pair_reasons(a,b))
        b.pop("verifiedMainArea");self.assertNotIn("main_area_conflict",pair_reasons(a,b))
    def test_weak_fingerprint_without_floor(self):
        a,b=ad("A",title="甲甲甲甲"),ad("B",title="乙乙乙乙")
        self.assertIn("weak_identity",pair_reasons(a,b))
        a["structuredFloor"]=b["structuredFloor"]="3/7樓"
        self.assertNotIn("weak_identity",pair_reasons(a,b))
    def test_review_preserves_id_and_history(self):
        a=ad("A",floor="1/3樓");b=dict(ad("B",source="樂屋網"),floor="整棟/2樓")
        p=payload(a,b);old=copy.deepcopy(p)
        apply_identity_guard(p,{},{});g=p["propertyGroups"][0]
        self.assertEqual(g["groupId"],old["propertyGroups"][0]["groupId"])
        self.assertEqual(g["sourceListings"],old["propertyGroups"][0]["sourceListings"])
        self.assertTrue(g["identityReviewRequired"])
        self.assertTrue(g["provisionalCrossPlatformGroup"])
        self.assertEqual(p["counts"]["company_match"],0)
        self.assertEqual(p["counts"]["review"],1)
        self.assertEqual(p["confirmedCrossPlatformMergedGroupCount"],0)
        self.assertEqual(p["comparisons"][0]["matchInfo"]["companyFloors"],[3])
    def test_inactive_history_does_not_trigger_review(self):
        p=payload(ad("A",floor="3/7樓"),ad("B",floor="5/7樓",active=False))
        apply_identity_guard(p,{},{});self.assertEqual(p["propertyIdentityGuard"]["reviewGroupCount"],0)
    def test_no_mask_unavailable(self):
        p=payload(ad("A",floor="3/7樓"),ad("B",floor="5/7樓"),"unavailable")
        with self.assertRaises(ValueError):apply_identity_guard(p,{},{})
    def test_official_same_group_not_weak_but_conflicts_still_review(self):
        a=dict(ad("A",source="5168",title="甲甲甲甲"),housepriceGroupSid="10",floorSourceMode="5168-app-detail")
        b=dict(ad("B",source="5168",title="乙乙乙乙"),housepriceGroupSid="10",floorSourceMode="5168-app-detail")
        self.assertNotIn("weak_identity",pair_reasons(a,b))
        a["structuredFloor"]="3/7樓";b["structuredFloor"]="4/7樓"
        self.assertIn("floor_conflict",pair_reasons(a,b))

if __name__=="__main__":unittest.main()
