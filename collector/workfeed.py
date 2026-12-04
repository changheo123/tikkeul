# 피클(자동 응모)이 HTML을 읽지 않고 가져가는 작업 피드.
# 수집·태깅·중복 제거는 전부 규칙이다. LLM을 호출하지 않는다.
import datetime as dt

from .common import deadline_passed
from .enrich import enrich
from . import notices as N
from . import worktags as W

SCHEMA_VERSION = "1.4"
TZ = "+09:00"
DAY_WINDOW = 30
# 1.3: 포인트·실물(생활용품·식품·화장품·굿즈)을 더한다. 할인쿠폰·응모권·식사권·체험단은 넣지 않는다.
PRACTICAL = ("gifticon", "giftcard", "electronics", "points", "household", "food", "beauty", "goods")


def _stamp(e):
    """(first_seen, updated_at). 시각이 없으면 등록일의 0시."""
    first = e.get("addedAt")
    if not first and e.get("firstSeen"):
        first = f"{e['firstSeen']}T00:00:00{TZ}"
    updated = e.get("updatedAt") or first
    return first, updated


def _day_of(stamp):
    return stamp[:10] if stamp else None


def _ready(e):
    e = dict(e)
    for k in ("tags", "needs", "steps", "reasons"):
        if not isinstance(e.get(k), list):
            e[k] = []
    return e


def listed(e, today, now=None):
    """진행 중이고 주소가 있으며, 한국 시각 기준 마감 전."""
    if e.get("status") != "active":
        return False
    if not str(e.get("url") or "").startswith("http"):
        return False
    if deadline_passed(e.get("end"), e.get("endTime"), today, now):
        return False
    return True


def item(e, today, notice_text="", resolve=None, now=None):
    text = W.blob(e, notice_text)
    entry, kind, form_id, notice = W.direct_entry(e, resolve=resolve, extra_text=notice_text)
    cat, sub, value, basis = W.prize_tag(e)
    first, updated = _stamp(e)
    plat = W.entry_platform(e)
    login = W.requires_login(e, text)
    ident = W.requires_identity(text, plat)
    site = W.requires_site_account(e, text, login)
    region = W.region_restriction(e, text)
    visit = W.requires_visit(e)
    bad = W.ineligible(e, text, today)
    if deadline_passed(e.get("end"), e.get("endTime"), today, now):
        if "ended" not in bad["reasons"]:
            bad = {"blocked": True, "reasons": ["ended", *bad["reasons"]]}
    srcs = W.sources_of(e)
    status = "ended" if e.get("status") == "ended" or deadline_passed(e.get("end"), e.get("endTime"), today, now) else "active"
    return {
        "id": e["id"],
        "first_seen": first,
        "updated_at": updated,
        "title": e.get("title"),
        "organizer": e.get("org"),
        "status": status,
        "notice_url": notice,
        "entry_url": entry,
        "entry_kind": kind,
        "form_id": form_id,
        "sources": srcs,
        "requires_login": login,
        "requires_site_account": site,
        "requires_identity_verification": ident,
        "region_restriction": region,
        "requires_visit": visit,
        "ineligible": bad,
        "mission": W.mission(e, text, today),
        "prize": {
            "name": W.prize_name(e, cat),
            "category": cat,
            "subtype": sub,
            "value_krw": value,
            "value_basis": basis,
            "winners": e.get("count"),
            "raw": e.get("prize"),
        },
    }


def needs_naver(row):
    """네이버 폼·블로그이거나, 로그인 플랫폼·미션 단계에 naver가 있으면 true.
    구글 폼이어도 글이 네이버 로그인을 요구하면 true다."""
    if row.get("entry_kind") in ("naver_form", "blog"):
        return True
    if "naver" in ((row.get("requires_login") or {}).get("platforms") or []):
        return True
    for step in ((row.get("mission") or {}).get("steps") or []):
        plat = step.get("platform") or ""
        if plat == "naver" or plat.startswith("naver"):
            return True
    return False


def _by_entry_kind(rows):
    counts = {k: 0 for k in ("naver_form", "google_form", "youtube", "x", "instagram", "other_form", "blog", "null")}
    for r in rows:
        k = r.get("entry_kind")
        counts[k if k in counts else "null"] += 1
    return counts


def compact(row):
    """피클이 먼저 읽는 짧은 항목. 본문·출처 목록은 feed/work.json에 있다."""
    mission = row.get("mission") or {}
    steps = []
    for s in mission.get("steps") or []:
        steps.append({k: s.get(k) for k in ("order", "action", "platform", "keyword", "answer")})
    login = row.get("requires_login") or {}
    site = row.get("requires_site_account") or {}
    ident = row.get("requires_identity_verification") or {}
    region = row.get("region_restriction") or {}
    visit = row.get("requires_visit") or {}
    prize = row.get("prize") or {}
    return {
        "id": row["id"],
        "title": row.get("title"),
        "entry_url": row.get("entry_url"),
        "entry_kind": row.get("entry_kind"),
        "needs_naver": needs_naver(row),
        "form_id": row.get("form_id"),
        "notice_url": row.get("notice_url"),
        "deadline": mission.get("deadline"),
        "deadline_time_known": mission.get("deadline_time_known"),
        "prize": {k: prize.get(k) for k in ("name", "category", "subtype", "value_krw", "value_basis")},
        "requires_login": {"required": login.get("required"), "platforms": login.get("platforms") or [], "basis": login.get("basis")},
        "site_account": site.get("required"),
        "requires_identity_verification": {"required": ident.get("required"), "methods": ident.get("methods") or [], "basis": ident.get("basis")},
        "region": region.get("restricted"),
        "region_restriction": {"restricted": region.get("restricted"), "regions": region.get("regions") or []},
        "requires_visit": {"required": visit.get("required")},
        "mission": {"steps": steps},
    }


def _sort_practical(rows):
    """마감이 가까운 순, 같은 날이면 금액이 큰 순. 마감·금액이 없으면 뒤로."""
    def key(r):
        dl = r.get("deadline") or "9999-99-99"
        val = (r.get("prize") or {}).get("value_krw")
        return (dl, 0 if isinstance(val, int) else 1, -(val or 0), r["id"])
    return sorted(rows, key=key)


def _sort_new(rows):
    return sorted(rows, key=lambda r: (r.get("first_seen") or "", r.get("updated_at") or "", r["id"]), reverse=True)


def _basis(rows, key):
    b = {"stated": 0, "inferred": 0, "unknown": 0}
    for r in rows:
        v = (r.get(key) or {}).get("basis")
        b[v if v in b else "unknown"] += 1
    return b


def _counts(rows):
    def bucket(key, field="required"):
        b = {"true": 0, "false": 0, "null": 0}
        for r in rows:
            v = (r.get(key) or {}).get(field)
            b["true" if v is True else "false" if v is False else "null"] += 1
        return b

    reasons, cats, subs = {}, {}, {}
    blocked = 0
    for r in rows:
        if r["ineligible"]["blocked"]:
            blocked += 1
        for reason in r["ineligible"]["reasons"]:
            reasons[reason] = reasons.get(reason, 0) + 1
        cat = r["prize"]["category"]
        cats[cat] = cats.get(cat, 0) + 1
        if cat == "gifticon" and r["prize"]["subtype"]:
            sub = r["prize"]["subtype"]
            subs[sub] = subs.get(sub, 0) + 1
    return {
        "active": len(rows),
        "with_entry_url": sum(1 for r in rows if r.get("entry_url")),
        "login": bucket("requires_login"),
        "site_account": bucket("requires_site_account"),
        "identity": bucket("requires_identity_verification"),
        "region": bucket("region_restriction", "restricted"),
        "visit": bucket("requires_visit"),
        "login_basis": _basis(rows, "requires_login"),
        "site_account_basis": _basis(rows, "requires_site_account"),
        "identity_basis": _basis(rows, "requires_identity_verification"),
        "ineligible": {"blocked": blocked, "by_reason": reasons},
        "category": cats,
        "gifticon_subtype": subs,
    }


def _eligible(row):
    """응모 주소가 있고, 유료·종료·현장 방문이 아닌 실용 경품.
    거주지 제한은 빼지 않고 표시만 한다. 전국만 보려면 practical_nationwide."""
    if not row.get("entry_url") or row["ineligible"]["blocked"]:
        return False
    if (row.get("requires_visit") or {}).get("required") is True:
        return False
    return row["prize"]["category"] in PRACTICAL


def _flat_count(rows, key):
    """짧은 항목의 true/false/null. key는 불리언이거나 {required|restricted}."""
    b = {"true": 0, "false": 0, "null": 0}
    for r in rows:
        v = r.get(key)
        if isinstance(v, dict):
            v = v.get("required", v.get("restricted"))
        b["true" if v is True else "false" if v is False else "null"] += 1
    return b


def build(events, site, today, generated_at, notice_store=None, resolve=None, now=None):
    """events: db['events'] 원본(dict). 진행 중만 작업 피드에 싣고, 바뀐 날은 종료·병합 포함.
    반환: ({상대경로: 내용}, 집계). today는 YYYY-MM-DD 또는 date."""
    if isinstance(today, dt.datetime):
        today = today.date().isoformat()
    elif isinstance(today, dt.date):
        today = today.isoformat()
    else:
        today = str(today)[:10]
    rows = {}
    changed = {}
    for e in events.values():
        if e.get("status") == "merged":
            first, updated = _stamp(e)
            day = _day_of(updated) or _day_of(first)
            if day:
                changed.setdefault(day, []).append({
                    "id": e["id"], "status": "merged", "merged_into": e.get("excluded"),
                    "first_seen": first, "updated_at": updated,
                })
            continue
        if e.get("status") not in ("active", "ended"):
            continue
        if not str(e.get("url") or "").startswith("http"):
            continue
        notice = ""
        if notice_store is not None:
            text, _meta = N.text_for(notice_store, e)
            notice = text or ""
        flag = e.get("is_restricted")
        enriched = enrich(_ready(e))
        # enrich는 불확실(None)을 false로 바꾸므로, 작업 피드에는 원래 값을 남긴다
        enriched["is_restricted"] = True if flag is True else False if flag is False else None
        row = item(enriched, today, notice, resolve=resolve, now=now)
        day = _day_of(row.get("updated_at")) or _day_of(row.get("first_seen"))
        if day:
            changed.setdefault(day, []).append(row)
        # 시각까지 지나 이번 빌드에서 끝난 글은 오늘 changed에도 실어, 날짜 파일만 보는 쪽이 빼도록 한다
        if row["status"] == "ended" and e.get("status") != "ended" and day != today:
            changed.setdefault(today, []).append(row)
        if row["status"] != "active":
            continue
        rows[row["id"]] = row
    ordered = _sort_new(rows.values())
    head = {
        "schema": "tikkeul.work", "schema_version": SCHEMA_VERSION,
        "generated_at": generated_at, "timezone": "Asia/Seoul", "site": site,
        "ordered_by": "first_seen_desc",
        "docs_url": site + "feed/work/README.md",
        "cursor": generated_at,
        "cursor_date": (generated_at or "")[:10],
        "incremental": "cursor의 날짜(cursor_date) changed 파일부터 다시 받는다. updated_at이 저장한 cursor보다 늦은 항목만 반영한다.",
    }
    out = {"feed/work.json": head | {"count": len(ordered), "events": ordered}}
    practical = {}
    for cat in PRACTICAL:
        picked = [r for r in ordered if r["prize"]["category"] == cat and _eligible(r)]
        practical[cat] = picked
        out[f"feed/work/{cat}.json"] = head | {"filter": cat, "count": len(picked), "events": picked}
    union = []
    seen = set()
    for cat in PRACTICAL:
        for r in practical[cat]:
            if r["id"] not in seen:
                seen.add(r["id"])
                union.append(compact(r))
    union = _sort_practical(union)
    out["feed/work/practical.json"] = head | {
        "ordered_by": "deadline_asc_value_desc",
        "shape": "compact",
        "detail": site + "feed/work.json",
        "filter": list(PRACTICAL), "count": len(union),
        "by_entry_kind": _by_entry_kind(union),
        "events": union,
    }
    # 거주지 제한은 practical.json에 남기고 region으로 표시한다. 전국만 쓰는 쪽은 이 파일을 본다.
    nationwide = [r for r in union if r.get("region") is not True]
    out["feed/work/practical_nationwide.json"] = head | {
        "ordered_by": "deadline_asc_value_desc",
        "shape": "compact",
        "detail": site + "feed/work.json",
        "filter": list(PRACTICAL) + ["nationwide"],
        "count": len(nationwide),
        "by_entry_kind": _by_entry_kind(nationwide),
        "events": nationwide,
    }
    practical_counts = {
        "events": len(union),
        "login": _flat_count(union, "requires_login"),
        "site_account": _flat_count(union, "site_account"),
        "region": _flat_count(union, "region"),
        "nationwide": len(nationwide),
        "by_category": {cat: len(practical[cat]) for cat in PRACTICAL},
        "by_entry_kind": _by_entry_kind(union),
        "needs_naver": sum(1 for r in union if r.get("needs_naver")),
    }

    start = dt.date.fromisoformat(today) - dt.timedelta(days=DAY_WINDOW - 1)
    days, changes = [], []
    for i in range(DAY_WINDOW):
        d = (start + dt.timedelta(days=i)).isoformat()
        born = _sort_new([r for r in rows.values() if _day_of(r.get("first_seen")) == d])
        out[f"feed/work/days/{d}.json"] = head | {"date": d, "count": len(born), "events": born}
        days.append({"date": d, "count": len(born), "url": f"{site}feed/work/days/{d}.json"})
        edited = _sort_new(changed.get(d, []))
        out[f"feed/work/changed/{d}.json"] = head | {"date": d, "count": len(edited), "events": edited}
        changes.append({"date": d, "count": len(edited), "url": f"{site}feed/work/changed/{d}.json"})
    latest = max((r.get("updated_at") or "" for r in ordered), default=None) or None
    out["feed/work/index.json"] = head | {
        "latest_updated_at": latest,
        "counts": _counts(ordered) | {"practical": practical_counts},
        "files": {
            "all": site + "feed/work.json",
            "practical": site + "feed/work/practical.json",
            "practical_nationwide": site + "feed/work/practical_nationwide.json",
            "gifticon": site + "feed/work/gifticon.json",
            "giftcard": site + "feed/work/giftcard.json",
            "electronics": site + "feed/work/electronics.json",
            "points": site + "feed/work/points.json",
            "household": site + "feed/work/household.json",
            "food": site + "feed/work/food.json",
            "beauty": site + "feed/work/beauty.json",
            "goods": site + "feed/work/goods.json",
            "days": days[::-1],
            "changed": changes[::-1],
        },
    }
    out["feed/work/schema.json"] = SCHEMA
    stats = _counts(ordered) | {"practical": len(union), "practical_nationwide": len(nationwide), "practical_counts": practical_counts, "files": len(out)}
    return out, stats


_S = {"type": ["string", "null"]}
_B = {"type": ["boolean", "null"]}
_I = {"type": ["integer", "null"]}
SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": "tikkeul.work/" + SCHEMA_VERSION,
    "title": "티끌모아 티끌 작업 피드",
    "description": "자동 응모 에이전트용. null은 확인 안 됨. 1.x에서는 필드를 추가만 한다.",
    "type": "object",
    "required": ["schema", "schema_version", "generated_at", "ordered_by"],
    "properties": {
        "schema": {"const": "tikkeul.work"},
        "schema_version": {"const": SCHEMA_VERSION},
        "generated_at": {"type": "string"},
        "cursor": {"type": "string", "description": "이 파일을 만든 시각(+09:00). cursor_date의 changed 파일부터 다시 받고, updated_at이 이 시각보다 늦은 것만 반영한다"},
        "cursor_date": {"type": "string"},
        "ordered_by": {"enum": ["first_seen_desc", "deadline_asc_value_desc"]},
        "shape": {"enum": ["compact"]},
        "count": {"type": "integer"},
        "by_entry_kind": {"type": "object", "description": "1.4. practical.json·practical_nationwide.json 머리의 응모 채널 건수"},
        "events": {"type": "array", "items": {"$ref": "#/$defs/event"}},
    },
    "$defs": {"event": {
        "type": "object",
        "required": ["id", "first_seen", "updated_at", "status", "notice_url", "entry_url", "requires_login",
                     "requires_identity_verification", "region_restriction", "ineligible", "mission", "prize"],
        "properties": {
            "id": {"type": "string"},
            "first_seen": _S, "updated_at": _S,
            "title": _S, "organizer": _S,
            "status": {"enum": ["active", "ended", "merged"]},
            "notice_url": _S,
            "entry_url": {**_S, "description": "확정된 폼·게시물 주소. 안내 페이지뿐이면 null"},
            "entry_kind": {"enum": ["google_form", "naver_form", "other_form", "youtube", "instagram", "x", "blog", None]},
            "needs_naver": {"type": "boolean", "description": "1.4. 짧은 항목. 네이버 폼·블로그이거나 로그인·미션에 naver가 있으면 true"},
            "form_id": {**_S, "description": "google:ID, naver:ID, youtube:ID 처럼 정규화된 응모 키"},
            "sources": {"type": "array"},
            "requires_login": {"type": "object", "description": "세션 플랫폼(naver google youtube instagram x kakao). 1.2에서도 유지"},
            "requires_site_account": {"type": "object", "description": "이벤트 사이트 자체 회원. 세션만 필요하면 required false"},
            "requires_identity_verification": {"type": "object"},
            "region_restriction": {"type": "object"},
            "site_account": _B,
            "region": _B,
            "ineligible": {"type": "object"},
            "mission": {"type": "object"},
            "prize": {"type": "object", "properties": {
                "name": _S,
                "category": {"enum": ["gifticon", "giftcard", "electronics", "points", "household", "food", "beauty", "goods", "other"]},
                "subtype": {"enum": ["coffee", "convenience", "chicken", "other", "audio", "pc", "phone", "tablet", "watch", "console", None]},
                "value_krw": _I, "value_basis": {"enum": ["stated", "catalog", None]}, "winners": _I, "raw": _S,
            }},
        },
    }},
}
