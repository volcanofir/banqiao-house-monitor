"""Preview-only property identity review gate. Preserve existing group/door IDs.

A group is a useful provisional view of ads, not proof all ads are one unit.
Use only current observations and explicitly supplied source fields. Never
auto-confirm company stock or a cross-platform merge when evidence conflicts.
"""
from collections import Counter
from itertools import combinations
from difflib import SequenceMatcher
import re

import audit_scheme_a_ambiguity as audit


def normalized(value):
    return re.sub(r"[^\w\u4e00-\u9fff]", "", str(value or "").lower().replace("臺","台"))


def source_floor(row):
    """Subject floors and total floors are separate. 整棟/2樓 is NOT a 2F unit."""
    mode = row.get("floorSourceMode")
    if row.get("source") == "樂屋網":
        value = row.get("floor")
    elif mode in ("591_warelist_structured", "sinyi_official_filterObject_api",
                   "sinyi_official_public_ssr", "5168-app-detail"):
        value = row.get("structuredFloor") or row.get("floor")
        if row.get("source") != "591" and row.get("floor") and "/" in str(row["floor"]):
            value = row["floor"]
    else:
        return set(), None
    text = re.sub(r"\s+", "", str(value or "")).replace("～","~").replace("-","~")
    full = re.fullmatch(r"(\d{1,2})(?:~(\d{1,2}))?/(\d{1,2})樓?", text)
    total = None
    if full:
        lo, hi, total = int(full[1]), int(full[2] or full[1]), int(full[3])
        if 1 <= lo <= hi <= total <= 99 and hi-lo<=10:
            return set(range(lo,hi+1)),total
        return set(),None
    whole = re.fullmatch(r"(?:整棟|整層|B\d+)/(\d{1,2})樓?",text,re.I)
    if whole:
        return set(),int(whole[1])
    raw_total = str(row.get("structuredTotalFloor") or "")
    if re.fullmatch(r"\d{1,2}樓?",raw_total):
        total = int(raw_total.removesuffix("樓"))
        if not 1 <= total <= 99: total = None
    single = re.fullmatch(r"(\d{1,2})(?:~(\d{1,2}))?樓?",text)
    if single:
        lo,hi=int(single[1]),int(single[2] or single[1])
        if 1<=lo<=hi<=99 and hi-lo<=10 and (total is None or hi<=total):
            return set(range(lo,hi+1)),total
    return set(),total


def positive(value, zero=False):
    if isinstance(value,bool): return None
    try: n=float(value)
    except (ValueError,TypeError): return None
    return n if (n>=0 if zero else n>0) and n<10000 else None


def explicit_community(row):
    raw=row.get("structuredCommunity") or row.get("sinyiCommName")
    x=normalized(raw)
    return x if len(x)>=3 and x not in {"無社區","無資料","未提供","不詳","其他社區","板橋區"} else ""


def pair_reasons(a,b):
    # Same source official 5168 group key is positive evidence, never a conflict override.
    same_sid=(a.get("source")==b.get("source")=="5168" and a.get("housepriceGroupSid")
              and a.get("housepriceGroupSid")==b.get("housepriceGroupSid"))
    af,at=source_floor(a);bf,bt=source_floor(b)
    reasons=[]
    if af and bf and af.isdisjoint(bf): reasons.append("floor_conflict")
    if at and bt and at!=bt: reasons.append("total_floor_conflict")
    for field,zero,reason in (("verifiedMainArea",False,"main_area_conflict"),
                               ("verifiedAttachedArea",True,"attached_area_conflict")):
        u,v=positive(a.get(field),zero),positive(b.get(field),zero)
        # Compare only supplied measurements; tolerate two hundredths for source rounding.
        if u is not None and v is not None and abs(u-v)>0.0200001: reasons.append(reason)
    ca,cb=explicit_community(a),explicit_community(b)
    if ca and cb and ca!=cb and ca not in cb and cb not in ca:
        reasons.append("community_uncertain")
    aa,ba,ap,bp=audit.area_of(a),audit.area_of(b),audit.price_of(a),audit.price_of(b)
    if (None not in (aa,ba,ap,bp) and abs(aa-ba)<=0.0500001 and abs(ap-bp)<=1
            and not (af and bf) and not same_sid):
        tr=SequenceMatcher(None,audit.norm(a.get("title")),audit.norm(b.get("title"))).ratio()
        shared=audit.tokens(a.get("title")) & audit.tokens(b.get("title"))
        if tr<.18 and max((len(t) for t in shared),default=0)<3:
            reasons.append("weak_identity")
    return reasons


def add_source_fields(row, source_rows):
    x=dict(row)
    src=source_rows.get((x.get("source"),str(x.get("id"))),{})
    if x.get("source")=="樂屋網":
        x["floor"]=src.get("floor",x.get("floor"))
        x["verifiedMainArea"]=src.get("mainArea")
    elif x.get("source")=="5168":
        x["verifiedMainArea"]=src.get("mainArea")
        x["verifiedAttachedArea"]=src.get("attachedArea")
    return x


def source_index(rakuya,houseprice):
    return {**{("樂屋網","樂屋:"+str(r["listingId"])):r for r in rakuya.get("listings",[])},
            **{("5168","5168:"+str(r["listingId"])):r for r in houseprice.get("listings",[])}}


def apply_identity_guard(payload,rakuya,houseprice):
    """Keep group keys, advertising and historical records; only change review classification."""
    rows=source_index(rakuya,houseprice)
    cmp={x["groupId"]:x for x in payload.get("comparisons",[])}
    counts=Counter(); reviewed=[]; downgraded=0; previously_merged=0
    for group in payload.get("propertyGroups",[]):
        gid=group["groupId"]
        if gid not in cmp: raise ValueError("Missing comparison for group identity guard")
        active=[]; seen=set()
        for row in audit.raw_members(group):
            key=(row.get("source"),row.get("id"))
            if not row.get("active",True) or not key[1] or key in seen: continue
            active.append(add_source_fields(row,rows));seen.add(key)
        reasons=Counter(); examples=[]
        for a,b in combinations(active,2):
            current=pair_reasons(a,b)
            if not current: continue
            reasons.update(current)
            if len(examples)<12:
                examples.append({"aId":a["id"],"bId":b["id"],"reasons":current})
        if not reasons: continue
        counts.update(reasons)
        evidence={"groupId":gid,"activeListingCount":len(active),"reasonCounts":dict(reasons),"examples":examples}
        group["identityReviewRequired"]=True
        group["identityReviewEvidence"]=evidence
        # Existing group/primary key (and its manually confirmed door key) stays intact.
        # A provisional group is NOT counted as a confirmed cross-platform merge.
        if group.get("crossPlatformMerged"):
            previously_merged+=1
            group["provisionalCrossPlatformGroup"]=True
        c=cmp[gid]
        if c.get("status")=="unavailable":
            raise ValueError("Company evidence unavailable; do not mask source failure")
        if c.get("status")!="review": downgraded+=1
        c["identityPreviousStatus"]=c.get("status")
        c["status"]="review";c["statusLabel"]="待確認"
        c["propertyIdentityGuardReview"]=True
        c["identityReviewEvidence"]=evidence
        detail="同戶證據不足或樓層／主附坪數／社區不一致，保留原群組及門牌紀錄，暫不判定庫存或未接回"
        c["reason"]=(str(c.get("reason") or "").strip("；")+"；"+detail).strip("；")
        info=c.setdefault("matchInfo",{})
        info["reason"]=(str(info.get("reason") or "").strip("；")+"；"+detail).strip("；")
        reviewed.append(evidence)
    statuses=Counter(c.get("status") for c in cmp.values())
    payload["counts"]={k:statuses[k] for k in ("company_match","review","missing","unavailable")}
    payload["confirmedCrossPlatformMergedGroupCount"]=sum(bool(g.get("crossPlatformMerged")) and not g.get("identityReviewRequired") for g in payload["propertyGroups"])
    payload["propertyIdentityGuard"]={"enabled":True,"reviewGroupCount":len(reviewed),
        "downgradedCount":downgraded,"provisionalCrossPlatformGroupCount":previously_merged,
        "reasonCounts":dict(counts),"groups":reviewed,"rule":"active exact source evidence only; uncertain existing groups remain provisional, never confirm company status; retain original group and door keys"}
    return payload
