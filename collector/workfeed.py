# 피클(자동 응모)이 HTML을 읽지 않고 가져가는 작업 피드.
# 수집·태깅·중복 제거는 전부 규칙이다. LLM을 호출하지 않는다.
import datetime as dt

from .enrich import enrich, prize_items
from . import notices as N
from . import worktags as W

SCHEMA_VERSION = "1.0"
TZ = "+09:00"
DAY_WINDOW = 30
PRACTICAL = ("gifticon", "giftcard", "electronics")


def _stamp(e):
    """(first_seen, updated_at). 시각이 없으면 등록일의 0시."""
    first = e.get("addedAt")
    if not first and e.get("firstSeen"):
        first = f"{e['firstSeen']}T00:00:00{TZ}"
    updated = e.get("updatedAt") or first
    return first, updated


def _day_of(stamp):
    return stamp[:10] if stamp else None


def item(e, today, notice_text=""):
    text = W.blob(e, notice_text)
    entry, kind, form_id, notice = W.direct_entry(e)
    cat, sub, value, basis = W.prize_tag(e)
    items = prize_items(e)
    first, updated = _stamp(e)
    login = W.requires_login(e, text)
    ident = W.requires_identity(text)
    region = W.region_restriction(e)
    bad = W.ineligible(e, text, today)
    srcs = W.sources_of(e)
    return {
        "id": e["id"],
        "first_seen": first,
        "updated_at": updated,
        "title": e.get("title"),
        "organizer": e.get("org"),
        "status": "ended" if e.get("status") == "ended" or (e.get("end") and e["end"] < today) else "active",
        "notice_url": notice,
        "entry_url": entry,
        "entry_kind": kind,
        "form_id": form_id,
        "sources": srcs,
        "requires_login": login,
        "requires_identity_verification": ident,
        "region_restriction": region,
        "ineligible": bad,
        "mission": W.mission(e, text, today),
        "prize": {
            "name": items[0] if items else (e.get("prize") or None),
            "category": cat,
            "subtype": sub,
            "value_krw": value,
            "value_basis": basis,
            "winners": e.get("count"),
            "raw": e.get("prize"),
        },
    }


def _sort_new(rows):
    return sorted(rows, key=lambda r: (r.get("first_seen") or "", r.get("updated_at") or "", r["id"]), reverse=True)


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
        "identity": bucket("requires_identity_verification"),
        "region": bucket("region_restriction", "restricted"),
        "ineligible": {"blocked": blocked, "by_reason": reasons},
        "category": cats,
        "gifticon_subtype": subs,
    }


def build(events, site, today, generated_at, notice_store=None):
    """events: db['events'] 원본(dict). 진행 중만 작업 피드에 싣고, 바뀐 날은 종료 포함.
    반환: ({상대경로: 내용}, 집계)."""
    rows = {}
    changed = {}
    for e in events.values():
        if e.get("status") not in ("active", "ended"):
            continue
        if not str(e.get("url") or "").startswith("http"):
            continue
        notice = ""
        if notice_store is not None:
            text, _meta = N.text_for(notice_store, e)
            notice = text or ""
        flag = e.get("is_restricted")
        try:
            enriched = enrich(e)
        except Exception:
            continue
        # enrich는 불확실(None)을 false로 바꾸므로, 작업 피드에는 원래 값을 남긴다
        enriched["is_restricted"] = True if flag is True else False if flag is False else None
        row = item(enriched, today, notice)
        day = _day_of(row.get("updated_at")) or _day_of(row.get("first_seen"))
        if day:
            changed.setdefault(day, []).append(row)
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
    }
    out = {"feed/work.json": head | {"count": len(ordered), "events": ordered}}
    practical = {}
    for cat, name in (("gifticon", "gifticon"), ("giftcard", "giftcard"), ("electronics", "electronics")):
        picked = [r for r in ordered if r["prize"]["category"] == cat and r.get("entry_url") and not r["ineligible"]["blocked"]]
        practical[cat] = picked
        out[f"feed/work/{name}.json"] = head | {"filter": cat, "count": len(picked), "events": picked}
    union, seen = [], set()
    for cat in PRACTICAL:
        for r in practical[cat]:
            if r["id"] not in seen:
                seen.add(r["id"])
                union.append(r)
    out["feed/work/practical.json"] = head | {"filter": list(PRACTICAL), "count": len(union), "events": union}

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
        "counts": _counts(ordered),
        "files": {
            "all": site + "feed/work.json",
            "practical": site + "feed/work/practical.json",
            "gifticon": site + "feed/work/gifticon.json",
            "giftcard": site + "feed/work/giftcard.json",
            "electronics": site + "feed/work/electronics.json",
            "days": days[::-1],
            "changed": changes[::-1],
        },
    }
    out["feed/work/schema.json"] = SCHEMA
    stats = _counts(ordered) | {"practical": len(union), "files": len(out)}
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
        "cursor": {"type": "string", "description": "이 파일을 만든 시각. 다음에 바꿀 때는 이 시각 이후의 changed 파일만 받는다"},
        "ordered_by": {"const": "first_seen_desc"},
        "count": {"type": "integer"},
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
            "status": {"enum": ["active", "ended"]},
            "notice_url": _S,
            "entry_url": {**_S, "description": "확정된 폼·게시물 주소. 안내 페이지뿐이면 null"},
            "entry_kind": {"enum": ["google_form", "naver_form", "other_form", "youtube", "instagram", "x", "blog", None]},
            "form_id": {**_S, "description": "google:ID, naver:ID, youtube:ID 처럼 정규화된 응모 키"},
            "sources": {"type": "array"},
            "requires_login": {"type": "object"},
            "requires_identity_verification": {"type": "object"},
            "region_restriction": {"type": "object"},
            "ineligible": {"type": "object"},
            "mission": {"type": "object"},
            "prize": {"type": "object", "properties": {
                "name": _S,
                "category": {"enum": ["gifticon", "giftcard", "electronics", "household", "other"]},
                "subtype": {"enum": ["coffee", "convenience", "chicken", "other", "audio", "pc", "phone", "tablet", "watch", "console", None]},
                "value_krw": _I, "value_basis": {"enum": ["stated", "catalog", None]}, "winners": _I, "raw": _S,
            }},
        },
    }},
}
