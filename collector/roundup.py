# 네이버 검색(src nv)만으로 들어온 글. 실제 경품명이 없고, 블로그·카페 글 자체가 아닌
# 직통 응모(폼·인스타·X·유튜브·공식 페이지)도 없으면 이벤트가 아니다.
# 다른 출처가 sources·via에 있으면 유지한다. 이미 들어 온 글도 매 실행 다시 판정한다.
import re

from . import forms
from .common import deadline_passed, now_kst
from .enrich import prize_items

REASON = "경품·직통 응모 없음"
# 이전 판정 사유. 폼이 생기면 이것도 되돌린다.
REASONS = {REASON, "정보성 글"}
# 블로그·카페 글 자체는 응모 주소가 아니다
_BLOG = re.compile(r"(?:blog|post)\.naver\.com|cafe\.naver\.com|tistory\.com|brunch\.co\.kr", re.I)
_IG = re.compile(r"instagram\.com/(?:p|reel|tv)/[\w\-]+", re.I)
_X = re.compile(r"(?:x|twitter)\.com/[\w]+/status/\d+", re.I)
_YT = re.compile(r"youtube\.com/(?:watch\?|shorts/)|youtu\.be/[\w\-]+", re.I)
# 여러 행사를 묶어 안내하는 제목. '퀴즈 2개 맞히고'·'정리수납'은 넣지 않는다.
INFO_TITLE = re.compile(
    r"총정리|총집합|완벽\s*정리|"
    r"(?:이벤트|혜택|할인|정보|일정|방법|신청|팝업|세일|공연|전시).{0,12}정리|"
    r"(?:이벤트|경품|퀴즈|설문|혜택|행사|공연|전시)\s*모음|"
    r"할인\s*안내|혜택\s*안내|"
    r"경품\s*이벤트\s*\d+\s*건|"
    r"(?:이벤트|응모|신청)\s*\d+\s*(?:건|개|곳|선)|"
    r"(?:퀴즈|설문)\s*\d+\s*(?:곳|선)|"
    r"오늘의\s*이벤트|이벤트\s*정보|"
    r"달력\s*배부.{0,40}(?:\d+\s*곳|받을까)"
)


def informational_title(title):
    return bool(INFO_TITLE.search(title or ""))


def _parts(e):
    parts = []
    for u in (e.get("form_url"), e.get("entry_url"), e.get("candidate_url"), e.get("url"), *(e.get("formLinks") or [])):
        if u:
            parts.append(u)
    raw = (e.get("rawText") or "")[:1500]
    if raw:
        parts.append(raw)
    return parts


def has_form(e):
    """구글폼·네이버폼이 글·주소 가운데 있으면 직통 응모로 남긴다."""
    direct, short = forms.candidates("\n".join(_parts(e)))
    if direct:
        return True
    return any("forms.gle/" in u or "form.naver.com/" in u for u in short)


def has_direct_entry(e):
    """블로그 글이 아닌 응모 위치. 검증이 나중에 붙인 entry_url은 세지 않는다.
    모음 글이 다른 행사 게시물을 공식 공지처럼 받는 경우가 있기 때문이다."""
    urls = [u for u in (e.get("url"), *(e.get("formLinks") or [])) if u]
    urls += re.findall(r"https?://[^\s\"'<>)]+", (e.get("rawText") or "")[:1500])
    for u in urls:
        if _IG.search(u) or _X.search(u) or _YT.search(u):
            return True
    url = e.get("url") or ""
    return bool(url.startswith("http") and not _BLOG.search(url))


def via_sources(alias):
    """별칭(다른 출처 id → 대표 id)에서 대표 이벤트별 출처 코드."""
    out = {}
    for aid, oid in (alias or {}).items():
        src = str(aid).split("-", 1)[0]
        if src:
            out.setdefault(oid, set()).add(src)
    return out


def other_source(e, via=None):
    """네이버 검색 말고 다른 출처가 이 이벤트를 확인했다."""
    for row in e.get("sources") or []:
        if row.get("src") and row.get("src") != "nv":
            return True
    if via and (set(via.get(e.get("id"), ())) - {"nv"}):
        return True
    return False


def is_informational(e, via=None):
    """네이버 검색 글이고, 실제 경품명도 직통 응모도 없고, 다른 출처도 없다.
    card가 제목으로 채워진 것은 경품명이 아니다. prize·prizeAll만 본다."""
    if e.get("src") != "nv" or other_source(e, via):
        return False
    if prize_items(e) or has_form(e) or has_direct_entry(e):
        return False
    return True


def reject_incoming(ev):
    """수집 직후 버릴 글. 단축 주소는 풀어 본 뒤 다시 판정하도록 일단 남긴다."""
    if not is_informational(ev):
        return False
    for u in ev.get("formLinks") or []:
        if forms.SHORT_HOST.match((u or "").split("?")[0]):
            return False
    return True


def keep_form(e):
    """등급을 내리기 전에, 검증이 찾아 둔 폼 주소는 form_url에 남긴다."""
    if e.get("form_url"):
        return
    for u in (e.get("entry_url"), e.get("candidate_url")):
        got = forms.is_form(u or "")
        if got:
            e["form_url"] = got
            return


def _cap(e):
    """정보성 글이 A·B를 주지 못하게 한다. 폼 주소는 지두지 않는다."""
    if e.get("verification_grade") not in ("A", "B"):
        return False
    keep_form(e)
    e["verification_grade"] = "C"
    e["verification_status"] = "unverified"
    e["verification_reason"] = "정보성 모음 글이라 응모 링크로 확정하지 않음"
    e["entry_url"] = None
    e["candidate_url"] = None
    e["verified_at"] = None
    return True


def exclude_informational(db, today, now=None, alias=None):
    """매 실행. 경품·직통 응모·다른 출처가 없는 네이버 검색 글은 제외한다.
    조건이 생기면 되돌린다. 총정리처럼 정보성 제목인 글은 남아도 등급 A·B를 주지 않는다."""
    now = now or now_kst()
    via = via_sources(alias)
    res = {"excluded": 0, "restored": 0, "capped": 0}
    for e in db["events"].values():
        st = e.get("status")
        if st in ("rejected", "removed", "merged"):
            continue
        drop = is_informational(e, via)
        if drop and st in ("active", "ended"):
            e["status"] = "excluded"
            e["excluded"] = REASON
            e["updatedAt"] = now.isoformat(timespec="seconds")
            res["excluded"] += 1
            continue
        if st == "excluded" and e.get("excluded") in REASONS and not drop:
            e["status"] = "ended" if deadline_passed(e.get("end"), e.get("endTime"), today, now) else "active"
            e.pop("excluded", None)
            e["updatedAt"] = now.isoformat(timespec="seconds")
            res["restored"] += 1
        if e.get("src") == "nv" and informational_title(e.get("title")) and e.get("status") == "active" and _cap(e):
            res["capped"] += 1
    return res
