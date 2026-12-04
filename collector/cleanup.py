# 이미 끝난 행사의 연도 밀림을 되돌리고, 같은 응모 폼은 하나로 합친다. 오래된 종료 이벤트는 보관 파일로 옮긴다
import datetime as dt
import json
import os
import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .common import instagram_posted_in, now_kst, sub_years
from .verify import title_is_stale

# 게시일보다 이 만큼 뒤면 연도 없는 일정이 한 해(또는 두 해) 밀린 것이다
_SHIFT = ((300, 430, 1), (660, 800, 2))
_EXPLICIT = re.compile(r"(20\d{2})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})")
_SHORT_YEAR = re.compile(r"(?:기간|마감|까지|발표)[^0-9]{0,8}(?<!\d)(\d{2})\s*[.\-/]\s*(\d{1,2})\s*[.\-/]\s*(\d{1,2})")


def _iso(d):
    return d.isoformat() if isinstance(d, dt.date) else d


def _years_late(anchor, pub):
    delta = (anchor - pub).days
    for lo, hi, years in _SHIFT:
        if lo <= delta <= hi:
            return years
    return 0


def _shift_fields(e, years):
    for k in ("start", "end", "announce"):
        if e.get(k):
            e[k] = sub_years(dt.date.fromisoformat(e[k]), years).isoformat()


def explicit_deadline_year(e):
    """본문·제목에 마감과 같은 월·일이 더 이른 연도로 적혀 있으면 그 연도."""
    end = e.get("end")
    if not end:
        return None
    ed = dt.date.fromisoformat(end)
    blob = f"{e.get('title') or ''}\n{e.get('rawText') or ''}"
    found = None
    for m in _EXPLICIT.finditer(blob):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if (mo, d) == (ed.month, ed.day) and y < ed.year:
            found = y
    for m in _SHORT_YEAR.finditer(blob):
        y = 2000 + int(m.group(1))
        mo, d = int(m.group(2)), int(m.group(3))
        if 2020 <= y < ed.year and (mo, d) == (ed.month, ed.day):
            found = y
    return found


def close_shifted(db, today):
    """게시일이나 본문 연도로 보아 이미 끝난 행사를 바로 종료한다.
    연도 없는 '11/13~11/20'이 올해·내년으로 들어간 경우 해를 게시일에 맞춘다."""
    res = {"realigned": 0, "ended": 0}
    for e in db["events"].values():
        if e.get("status") not in ("active", "ended") or not e.get("end"):
            continue
        before = (e.get("start"), e.get("end"), e.get("announce"))
        pub = instagram_posted_in(e.get("url"), *(e.get("srcUrls") or []))
        if pub:
            anchor_s = e.get("start") or e.get("end")
            years = _years_late(dt.date.fromisoformat(anchor_s), pub)
            if years:
                _shift_fields(e, years)
        y = explicit_deadline_year(e)
        if y and e.get("end") and int(e["end"][:4]) > y:
            _shift_fields(e, int(e["end"][:4]) - y)
        realigned = (e.get("start"), e.get("end"), e.get("announce")) != before
        res["realigned"] += realigned
        # 마감일이 그냥 지난 경우는 update_status가 종료한다. 여기서는 연도가 밀린 경우만 바로 종료한다
        if e.get("status") == "active" and ((realigned and e.get("end") and e["end"] < today) or title_is_stale(e)):
            e["status"] = "ended"
            e["ended_reason"] = "게시일 또는 본문 연도가 지난 행사를 가리킴"
            e["updatedAt"] = now_kst().isoformat(timespec="seconds")
            res["ended"] += 1
    return res


# 폼 아이디. 단축 주소(forms.gle, naver.me)는 풀리기 전에는 키가 없다.
_FORM_KEY = (
    ("naver", re.compile(r"form\.naver\.com/response/([\w\-]+)", re.I)),
    ("google", re.compile(r"docs\.google\.com/forms(?:/u/\d+)?/d/(?:e/)?([\w\-]+)", re.I)),
    ("moa", re.compile(r"moaform\.com/(?:q|answers)/([\w\-]+)", re.I)),
    ("smore", re.compile(r"smore\.im/(?:form|quiz)/([\w\-]+)", re.I)),
    ("typeform", re.compile(r"typeform\.com/to/([\w\-]+)", re.I)),
    ("tally", re.compile(r"tally\.so/r/([\w\-]+)", re.I)),
    ("walla", re.compile(r"walla\.my/survey/([\w\-]+)", re.I)),
)
def form_key(url):
    """같은 응모 폼이면 같은 키. 쿼리·/viewform·/edit 차이는 무시한다."""
    for name, rx in _FORM_KEY:
        m = rx.search(url or "")
        if m:
            return name + ":" + m.group(1)
    return None


def _host(url):
    try:
        host = (urlparse(url).netloc or "").lower()
    except Exception:
        return ""
    return host[4:] if host.startswith("www.") else host


def post_key(url):
    """같은 게시물(영상·인스타·글)이면 같은 키. v=가 첫 쿼리가 아니어도 같은 영상이다."""
    if not url:
        return None
    try:
        p = urlparse(url)
    except Exception:
        return None
    host = _host(url)
    if host == "youtu.be" or host.endswith("youtube.com"):
        vid = None
        if host == "youtu.be":
            vid = p.path.strip("/").split("/")[0] if p.path.strip("/") else None
        else:
            vid = (parse_qs(p.query).get("v") or [None])[0]
            if not vid:
                m = re.search(r"/(?:shorts|live|embed|v)/([\w-]{6,})", p.path)
                vid = m.group(1) if m else None
        if vid and re.fullmatch(r"[\w-]{6,}", vid):
            return "youtube:" + vid
    if host.endswith("instagram.com"):
        m = re.search(r"/(?:reel|reels|p|tv)/([\w-]{5,})", p.path, re.I)
        if m:
            return "instagram:" + m.group(1)
    if host in ("x.com", "twitter.com"):
        m = re.search(r"/(?:[^/]+/status|i/status)/(\d+)", p.path)
        if m:
            return "x:" + m.group(1)
    if host.endswith("blog.naver.com"):
        qs = parse_qs(p.query)
        bid, log = (qs.get("blogId") or [None])[0], (qs.get("logNo") or [None])[0]
        if bid and log and str(log).isdigit():
            return f"naverblog:{bid.lower()}:{log}"
        m = re.match(r"/([^/?#]+)/(\d+)", p.path or "")
        if m and m.group(1).lower() not in ("postview.naver",):
            return f"naverblog:{m.group(1).lower()}:{m.group(2)}"
    if host.endswith("cafe.naver.com"):
        qs = parse_qs(p.query)
        club = (qs.get("clubid") or qs.get("clubId") or [None])[0]
        art = (qs.get("articleid") or qs.get("articleId") or [None])[0]
        if club and art and str(art).isdigit():
            return f"navercafe:{str(club).lower()}:{art}"
        m = re.search(r"/cafes/([^/]+)/articles/(\d+)", p.path or "")
        if m:
            return f"navercafe:{m.group(1).lower()}:{m.group(2)}"
        m = re.match(r"/([^/?#]+)/(\d+)", p.path or "")
        if m:
            return f"navercafe:{m.group(1).lower()}:{m.group(2)}"
    return None


def event_key(e):
    """합칠 때 쓰는 키. 폼 아이디가 있으면 게시물 키보다 우선한다.
    대표 주소에 폼이 없고 폼 링크가 하나뿐이면 그 아이디를 쓴다. 여러 폼이면 맞추지 않는다."""
    primary = (e.get("form_url"), e.get("entry_url"), e.get("candidate_url"), e.get("url"))
    for u in primary:
        k = form_key(u or "")
        if k:
            return k
    linked = []
    for u in e.get("formLinks") or []:
        k = form_key(u or "")
        if k and k not in linked:
            linked.append(k)
    if len(linked) == 1:
        return linked[0]
    for u in (e.get("entry_url"), e.get("candidate_url"), e.get("url")):
        k = post_key(u or "")
        if k:
            return k
    return None


def _remember_source(keep, other):
    """합쳐진 이벤트의 출처 주소를 keep.sources에 쌓는다."""
    rows = keep.setdefault("sources", [])

    def add(row):
        if not row.get("url"):
            return
        if any(x.get("url") == row["url"] and x.get("id") == row.get("id") for x in rows):
            return
        if len(rows) < 24:
            rows.append(row)

    add({"id": keep.get("id"), "src": keep.get("src"), "url": keep.get("url")})
    add({"id": other.get("id"), "src": other.get("src"), "url": other.get("url")})
    if other.get("listUrl"):
        add({"id": other.get("id"), "src": other.get("src"), "url": other.get("listUrl")})
    for s in other.get("sources") or []:
        add({"id": s.get("id"), "src": s.get("src"), "url": s.get("url")})


def dedupe_forms(db):
    """같은 폼·같은 게시물을 가리키는 진행·종료 이벤트는 하나만 남긴다."""
    groups = {}
    for e in db["events"].values():
        if e.get("status") not in ("active", "ended"):
            continue
        key = event_key(e)
        if key:
            groups.setdefault(key, []).append(e)
    merged = 0
    for rows in groups.values():
        if len(rows) < 2:
            continue
        # 진행 중을 남기되, 그 안에서는 먼저 본 id를 유지한다. 나중에 주소가 생겨도 id가 바뀌지 않는다.
        rows.sort(key=lambda e: (
            e.get("status") != "active",
            e.get("firstSeen") or "9999",
            e["id"],
        ))
        keep, rest = rows[0], rows[1:]
        urls = keep.setdefault("srcUrls", [])
        links = keep.setdefault("formLinks", [])
        stamp = now_kst().isoformat(timespec="seconds")
        changed = False
        for e in rest:
            for u in [e.get("url"), *(e.get("srcUrls") or [])]:
                if u and u not in urls:
                    urls.append(u)
            for u in e.get("formLinks") or []:
                if u not in links:
                    links.append(u)
            for k in ("form_url", "entry_url", "candidate_url", "endTime"):
                if not keep.get(k) and e.get(k):
                    keep[k] = e[k]
                    changed = True
            if not keep.get("steps") and e.get("steps"):
                keep["steps"] = e["steps"]
                changed = True
            if e.get("cand") is False and keep.get("cand") is not False:
                keep["cand"] = False
                changed = True
            _remember_source(keep, e)
            e["status"], e["excluded"] = "merged", keep["id"]
            e["updatedAt"] = stamp
            merged += 1
            changed = True
        if changed:
            keep["updatedAt"] = stamp
    return merged


ARCHIVE_DAYS = 1       # 어제보다 전에 끝난 행사는 보관 파일로 옮기고, 사이트 목록에는 싣지 않는다
NO_END_DAYS = 30       # 마감일 없는 종료 이벤트는 마지막으로 본 날 기준
SHORTLINK_DAYS = 30    # 단축 링크 확인 결과 캐시 보존 기간


def _archive_month(e):
    return (e.get("end") or e.get("lastSeen") or e.get("firstSeen") or "0000-00")[:7]


def _write_json(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=0, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def archive_ended(db, state, vstore, today, archive_dir):
    """마감 후 오래 지난 종료 이벤트를 월별 보관 파일(archive_dir/ended-YYYY-MM.json)로 옮긴다.
    삭제가 아니라 이동이며, 보관 파일에 먼저 쓴 뒤에만 DB에서 뺀다. 진행 중 이벤트는 건드리지 않는다.
    함께 정리: 사라진 이벤트의 검증 결과 캐시, 오래된 단축 링크 캐시, 대상이 사라진 별칭."""
    t = dt.date.fromisoformat(today)
    cut, cut_no_end = (t - dt.timedelta(days=ARCHIVE_DAYS)).isoformat(), (t - dt.timedelta(days=NO_END_DAYS)).isoformat()
    res = {"archived": 0, "files": 0, "verify_pruned": 0, "shortlinks_pruned": 0, "alias_pruned": 0}
    move = {}
    for k, e in db["events"].items():
        if e.get("status") != "ended":
            continue
        old = (e["end"] < cut) if e.get("end") else ((e.get("lastSeen") or e.get("firstSeen") or "9999") < cut_no_end)
        if old:
            move.setdefault(_archive_month(e), {})[k] = e
    if move:
        archive_dir = Path(archive_dir)
        archive_dir.mkdir(parents=True, exist_ok=True)
        for month, rows in sorted(move.items()):
            path = archive_dir / f"ended-{month}.json"
            data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"events": {}}
            data["events"].update(rows)
            _write_json(path, data)
            res["files"] += 1
        for rows in move.values():
            for k in rows:
                del db["events"][k]
                res["archived"] += 1
    keep = set(db["events"])
    for k in [k for k in vstore.get("events", {}) if k not in keep or db["events"][k].get("status") != "active"]:
        del vstore["events"][k]  # 검증 결과는 진행 중 이벤트에만 쓰는 캐시(변경 이력은 history에 남김)
        res["verify_pruned"] += 1
    short = state.get("shortlinks", {})
    scut = (t - dt.timedelta(days=SHORTLINK_DAYS)).isoformat()
    for u in [u for u, c in short.items() if (c.get("at") or "0000") < scut]:
        del short[u]
        res["shortlinks_pruned"] += 1
    alias = state.get("alias", {})
    for a in [a for a, oid in alias.items() if oid not in keep]:
        del alias[a]
        res["alias_pruned"] += 1
    return res


def site_ended_rows(rows, today, days=ARCHIVE_DAYS):
    """사이트에 남길 종료 행사. 마감이 days보다 오래 지났거나 마감일이 없으면 뺀다."""
    keep = (dt.date.fromisoformat(str(today)[:10]) - dt.timedelta(days=days)).isoformat()
    return [r for r in rows if (r.get("end") or "") >= keep]


def load_archive(archive_dir, since):
    """보관 파일 중 마감(또는 마지막 확인)이 since 이후인 이벤트. 사이트의 종료 목록·저장 목록에 쓴다."""
    out = []
    for path in sorted(Path(archive_dir).glob("ended-*.json")):
        if path.stem[6:] < since[:7]:
            continue
        for e in json.loads(path.read_text(encoding="utf-8"))["events"].values():
            if (e.get("end") or e.get("lastSeen") or "") >= since:
                out.append(e)
    return out
