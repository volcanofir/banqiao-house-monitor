"""Fail-closed proof for official Yongching DOM zero-result searches."""
import re
from urllib.parse import unquote, urlsplit


def _matches_url(url, road, scope):
    try:
        u = urlsplit(url or "")
        keyword = road.removeprefix("板橋區")
        return (u.scheme == "https" and u.hostname == "buy.yungching.com.tw"
                and unquote(u.path).rstrip("/") == f"/list/{scope}_c/{keyword}_kw")
    except (TypeError, ValueError):
        return False


def valid_zero_evidence(evidence, road, scope):
    if not isinstance(evidence, dict) or not _matches_url(evidence.get("url"), road, scope):
        return False
    if evidence.get("http") not in (200, 404) or evidence.get("navigationError"):
        return False
    text = str(evidence.get("resultText") or "")
    empty = str(evidence.get("emptyText") or "")
    return bool(
        evidence.get("resultVisible") is True
        and evidence.get("emptyVisible") is True
        and "永慶" in str(evidence.get("title") or "")
        and re.search(r"全部\s*[（(]\s*0\s*[）)]", text)
        and "暫無符合物件" in empty
        and type(evidence.get("exactAddressCount")) is int
        and evidence["exactAddressCount"] == 0
        and evidence.get("nextEnabled") is False
        and not evidence.get("blocked")
    )


def verified_empty_dom(status, road):
    """Two separately navigated official scopes plus exact address/pager evidence."""
    if not isinstance(status, dict):
        return False
    primary = status.get("primaryZeroEvidence") or {}
    confirm = status.get("confirmationZeroEvidence") or {}
    return bool(
        status.get("emptyVerificationMode") == "official_dom_double_zero_v1"
        and status.get("confirmationUsed") is True
        and status.get("count") == 0
        and status.get("paginationCompleteAllPages") is True
        and status.get("paginationExpected") is False
        and status.get("rawExactAddressTextCount") == 0
        and status.get("primaryHttp") == primary.get("http")
        and status.get("confirmationHttp") == confirm.get("http")
        and status.get("mainHttp") == confirm.get("http")
        and valid_zero_evidence(primary, road, "新北市-板橋區")
        and valid_zero_evidence(confirm, road, "新北市-")
    )
