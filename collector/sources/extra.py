import datetime as dt

# 로그인 없이 열리는 추가 출처. 켜고 끄는 것·주소·검색어는 config/sources.json 한 파일이다.
#  - 짤짤보드(zzalzzalboard.xyz): 공개 API /api/events (robots.txt가 이 경로를 허용). 응모 주소가 게시물·폼이다.
#  - 딸깍(ddalkak.work): 공개 events.json. 이벤트 페이지에서 폼·게시물 주소만 골라 저장한다.
#  - rss_feeds: 설정에 적힌 공개 RSS·Atom. 글 안에 폼·게시물 주소가 있을 때만 넣는다.
import re

from lxml import html as LH

from ..common import clean, text_of, today_kst
from .. import forms
from ..extract import build_event, make_id

ZZ = "https://zzalzzalboard.xyz/api/events"
DK = "https://ddalkak.work/events.json"
_SKIP_HOST = re.compile(r"ddalkak\.work|schema\.org|gstatic\.com|googleapis\.com|jsdelivr|w3\.org|fonts\.", re.I)
_PLAT = {"instagram": "insta", "youtube": "yt", "x": "x", "twitter": "x", "naver": "naver", "blog": "naver"}
# 모음 계정의 글을 공식 응모 게시물로 쓰지 않는다.
_X_AGG = {"asyoopupa"}
_X_STATUS = re.compile(r"https?://(?:www\.)?(?:x|twitter)\.com/([^/?#]+)/status/(\d+)", re.I)
_X_HOST = re.compile(r"https?://(?:www\.)?(?:x|twitter)\.com/", re.I)
_X_ACTION = re.compile(r"리트윗|리포스트|인용|(?<![A-Za-z])(?:RT|QT)(?![A-Za-z])|retweet|quote|팔로우|follow", re.I)
_X_NOT_ACTION = re.compile(r"설문|구글\s*폼|네이버\s*폼|퀴즈")


def _day(value):
    """YYYY-MM-DD로 시작하는 값만 날짜로. 아니면 None."""
    if not value:
        return None
    m = re.match(r"(\d{4}-\d{2}-\d{2})", str(value))
    if not m:
        return None
    try:
        return dt.date.fromisoformat(m.group(1))
    except ValueError:
        return None


def _links_from_html(fragment):
    fragment = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", fragment or "")
    try:
        d = LH.fromstring("<div>" + fragment + "</div>")
    except Exception:
        return [], ""
    links = []
    for h in d.xpath(".//a/@href"):
        h = (h or "").split("#")[0].strip()
        if h.startswith("http") and not _SKIP_HOST.search(h):
            links.append(h)
    return list(dict.fromkeys(links)), text_of(d)[:2000]


def _remember(ev, text, links):
    direct, short = forms.candidates(text or "", links)
    if direct:
        ev["form_url"] = direct[0]
        for u in direct:
            if u not in ev.setdefault("formLinks", []):
                ev["formLinks"].append(u)
    for u in short:
        if u not in ev.setdefault("formLinks", []):
            ev["formLinks"].append(u)
    return ev


def _prize_line(prizes):
    parts = []
    winners = 0
    for p in prizes or []:
        name = clean(p.get("item") or p.get("name") or "")
        qty = str(p.get("quantity") or p.get("winners") or "").strip()
        n = int(qty) if qty.isdigit() else None
        if n:
            winners += n
        if name:
            parts.append(f"{name} {n}명" if n else name)
    return " · ".join(parts) or None, winners or None


def _x_status(url):
    """(계정, 글번호, 정규 주소). status 글이 아니면 None."""
    m = _X_STATUS.search(url or "")
    if not m:
        return None
    return m.group(1), m.group(2), f"https://x.com/{m.group(1)}/status/{m.group(2)}"


def _zz_x_entry(it):
    """X 응모로 믿을 게시물. status 글이고 방법이 리트윗·팔로우·인용일 때만.
    모음 계정(@asyoopupa)과 'X 그록봇'이 퍼온 글은 이 조건을 못 채우면 공식 응모 글이 아니다."""
    got = _x_status(it.get("applyUrl") or "")
    if not got:
        return None
    user, _num, canon = got
    if user.lower() in _X_AGG:
        return None
    method = it.get("entryMethod") or ""
    if _X_NOT_ACTION.search(method) or not _X_ACTION.search(method):
        return None
    return canon


# ---- 짤짤보드 ----
def _zz_item(it, today):
    title = clean(it.get("title") or "")
    if not title:
        return None, "제목 없음"
    period = it.get("applicationPeriod") or {}
    start, end = _day(period.get("startDate")), _day(period.get("endDate"))
    if end and end.isoformat() < today:
        return None, "마감"
    apply = (it.get("applyUrl") or "").split("#")[0].strip()
    source = (it.get("sourceUrl") or "").split("#")[0].strip()
    if not apply.startswith("http"):
        return None, "응모 주소 없음"
    # X 주소는 위 규칙을 통과한 status 글만 응모 주소로 쓴다. 인스타·구글폼·네이버폼은 그대로 받는다.
    if _X_HOST.search(apply):
        canon = _zz_x_entry(it)
        if not canon:
            return None, "X 응모 게시물 아님"
        apply = canon
    prize, count = _prize_line(it.get("prizes"))
    steps = [clean(s) for s in (it.get("entrySteps") or []) if clean(s)][:5]
    ann = clean(it.get("winnerAnnouncementDate") or "")
    method = clean(it.get("announcementMethod") or "")
    body = "\n".join(x for x in [
        it.get("summary") or "", it.get("entryMethod") or "",
        *(f"{i}. {s}" for i, s in enumerate(steps, 1)),
        f"당첨 발표: {ann}" if ann else "",
        f"발표 방법: {method}" if method else "",
    ] if x)
    direct = forms.is_form(apply)
    url = source if direct and source.startswith("http") and not forms.is_form(source) else apply
    plat = _PLAT.get((it.get("sourcePlatform") or "").lower())
    ev, why = build_event(
        src="zz", sid=str(it.get("id") or apply), title=title, url=url,
        org=clean(it.get("organizer") or "") or None, body=body, prize=prize,
        start=start, end=end, announce=_day(ann), plat_hint=plat, links=[apply, source])
    if not ev:
        return None, why
    if steps:
        ev["steps"] = [s[:140] for s in steps]
    if count and not ev.get("count"):
        ev["count"] = count
    if direct:
        ev["form_url"] = direct
        ev.setdefault("formLinks", []).append(direct)
        ev["entry_url"] = direct
    else:
        ev["entry_url"] = apply
    return _remember(ev, body, [apply, source]), None


def zzalzzal(f, state, cfg):
    """진행 중이고 응모 주소가 있는 글. 최신 등록부터 max_items건."""
    r = f.get(ZZ)
    r.raise_for_status()
    items = (r.json() or {}).get("events") or []
    today = today_kst().isoformat()
    items = sorted(items, key=lambda it: it.get("createdAt") or "", reverse=True)
    cap = cfg.get("max_items") or len(items)
    events, skipped, seen, listed, rejected = [], {}, [], 0, []
    for it in items:
        ev, why = _zz_item(it, today)
        # 한도에 걸린 뒤의 글도, 이미 받아 둔 믿을 수 없는 X 글은 진행 중에서 빼야 한다
        if why == "X 응모 게시물 아님":
            rejected.append(make_id("zz", str(it.get("id") or it.get("applyUrl") or "")))
        if len(events) >= cap:
            continue
        listed += 1
        if ev:
            events.append(ev)
            seen.append(ev["id"])
        else:
            skipped[str(it.get("id") or listed)] = why
    return {"events": events, "seen": seen, "listed": listed, "skipped": skipped, "rejected": rejected}


# ---- 딸깍 ----
def _dk_from_cache(it, cached, today):
    end = _day(it.get("endsAt"))
    if end and end.isoformat() < today:
        return None, "마감"
    title = clean(it.get("title") or "")
    host = ((it.get("host") or {}).get("name")) if isinstance(it.get("host"), dict) else None
    prize, count = _prize_line(it.get("prizes"))
    req = it.get("requires") or {}
    needs = []
    if req.get("login") is True:
        needs.append("로그인 필요")
    elif req.get("login") is False:
        needs.append("로그인 없이 참여")
    if req.get("identityVerification") is True:
        needs.append("본인인증 필요")
    elif req.get("identityVerification") is False:
        needs.append("본인인증 없이 참여")
    if req.get("snsAccount"):
        needs.append("SNS 계정 필요")
    fields = " ".join(it.get("piiFields") or [])
    body = "\n".join(x for x in [prize or "", *needs, fields, cached.get("text") or ""] if x)
    page = it.get("page") or f"https://ddalkak.work/events/{it.get('id')}"
    links = cached.get("links") or []
    direct = [u for u in links if forms.is_form(u)]
    url = direct[0] if direct else (links[0] if links else page)
    ev, why = build_event(
        src="dk", sid=str(it.get("id") or page), title=title, url=url, org=host, body=body,
        prize=prize, start=_day(it.get("startsAt")), end=end, announce=None,
        list_url=page, links=links)
    if not ev:
        return None, why
    ev["needs"] = needs
    if it.get("endsAtTime"):
        ev["endTime"] = str(it["endsAtTime"])[:5]
    if count and not ev.get("count"):
        ev["count"] = count
    return _remember(ev, body, links), None


def ddalkak(f, state, cfg):
    """목록 JSON의 진행 중 이벤트. 페이지는 실행당 max_details건만 읽고 결과는 state에 남긴다."""
    r = f.get(DK)
    r.raise_for_status()
    items = (r.json() or {}).get("events") or []
    today = today_kst().isoformat()
    cache = state.setdefault("ddalkakPages", {})
    events, skipped, seen, listed = [], {}, [], 0
    budget = cfg.get("max_details", 40)
    fetched = 0
    for it in items:
        listed += 1
        sid = str(it.get("id") or "")
        end = _day(it.get("endsAt"))
        if end and end.isoformat() < today:
            skipped[sid or str(listed)] = "마감"
            continue
        cached = cache.get(sid)
        if not cached and fetched < budget and it.get("page"):
            fetched += 1
            try:
                page = f.get(it["page"])
                page.raise_for_status()
                links, text = _links_from_html(page.text)
                cached = {"links": links[:12], "text": text[:800], "at": today}
                cache[sid] = cached
            except Exception as e:
                skipped[sid] = f"페이지 오류: {type(e).__name__}"
                continue
        if not cached:
            skipped[sid or str(listed)] = "이번 실행 예산 초과"
            continue
        ev, why = _dk_from_cache(it, cached, today)
        if ev:
            events.append(ev)
            seen.append(ev["id"])
        else:
            skipped[sid or str(listed)] = why
    # 끝난 글의 캐시는 오래 들고 있지 않는다
    for sid in list(cache):
        if len(cache) <= 400:
            break
        cache.pop(sid, None)
    return {"events": events, "seen": seen, "listed": listed, "skipped": skipped}


# ---- 공개 RSS·Atom ----
def _xml_items(raw):
    try:
        root = LH.fromstring(raw.encode("utf-8") if isinstance(raw, str) else raw)
    except Exception:
        return []
    rows = []
    for item in root.xpath("//item"):
        title = "".join(item.xpath("./title/text()"))
        link = "".join(item.xpath("./link/text()"))
        desc = "".join(item.xpath("./description/text()"))
        rows.append((title, link, desc))
    for entry in root.xpath("//*[local-name()='entry']"):
        title = "".join(entry.xpath("./*[local-name()='title']/text()"))
        link = "".join(entry.xpath("./*[local-name()='link']/@href")[:1])
        desc = "".join(entry.xpath("./*[local-name()='content']/text() | ./*[local-name()='summary']/text()"))
        rows.append((title, link, desc))
    return rows


def _rss_item(title, link, desc, feed_id):
    links, text = _links_from_html(desc or "")
    pool = [u for u in [link, *links] if u and u.startswith("http")]
    direct, short = forms.candidates(text + " " + " ".join(pool), pool)
    post = next((u for u in pool if forms.is_form(u) or re.search(
        r"youtube\.com/(?:watch|shorts)|youtu\.be/|instagram\.com/(?:p|reel)/|form\.naver\.com|docs\.google\.com/forms", u)), None)
    url = (direct[0] if direct else post)
    if not url:
        return None, "폼·게시물 주소 없음"
    # 폼 주소만 있고 절차 문장이 없으면, 그 폼으로 응모한다는 한 줄만 적는다(없는 마감·경품은 만들지 않는다)
    body = text if not direct else text + "\n참여 방법\n1. 폼 제출"
    ev, why = build_event(src="rs", sid=url, title=clean(title) or url, url=url, body=body, links=pool, list_url=link)
    if not ev:
        return None, why
    ev["org"] = feed_id
    return _remember(ev, text, pool + short), None


def rss_feeds(f, state, cfg):
    """config/sources.json의 rss_feeds.feeds에 적힌 주소만 읽는다."""
    events, skipped, seen, listed = [], {}, [], 0
    for feed in cfg.get("feeds") or []:
        if feed.get("enabled") is False:
            continue
        url = feed.get("url")
        if not url:
            continue
        name = feed.get("id") or url
        try:
            r = f.get(url)
            r.raise_for_status()
            items = _xml_items(r.text if hasattr(r, "text") else r.content)
        except Exception as e:
            skipped[name] = f"{type(e).__name__}"
            continue
        cap = feed.get("max_items", cfg.get("max_items", 30))
        for title, link, desc in items[:cap]:
            listed += 1
            ev, why = _rss_item(title, link, desc, name)
            if ev:
                events.append(ev)
                seen.append(ev["id"])
            else:
                skipped[(title or link or str(listed))[:40]] = why
    return {"events": events, "seen": seen, "listed": listed, "skipped": skipped}
