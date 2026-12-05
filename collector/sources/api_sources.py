# 키가 있어야 켜지는 공식 API 출처(유튜브·네이버)와 공개 채널 미리보기(텔레그램)
# 키·채널이 없으면 '연동 필요'로 기록만 하고 요청하지 않는다
import html as htmllib
import os
import re
import time
import datetime as dt
import threading
from concurrent.futures import ThreadPoolExecutor

import requests

from ..common import Fetcher, text_of, now_kst, today_kst, find_dates, period
from ..extract import build_event, EVENT_WORDS
from .. import forms, roundup

STRONG = re.compile(r"경품|추첨|증정|기프티콘|당첨")


class NotConfigured(Exception):
    pass


# ---- 유튜브 Data API v3 (무료 할당량 하루 10,000단위, 검색 1회 100단위) ----
def youtube(f, state, cfg):
    key = os.environ.get("YT_API_KEY")
    if not key:
        raise NotConfigured("YT_API_KEY 없음")
    after = (now_kst() - dt.timedelta(days=cfg.get("days", 14))).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    ids = []
    # 전자기기 검색어는 할당량을 아끼려 회차마다 2개씩 돌아가며 쓴다(검색 1회 100단위)
    extra = cfg.get("elec_queries", [])
    st = state.setdefault("youtube", {"elecIdx": 0})
    picked = [extra[(st["elecIdx"] + i) % len(extra)] for i in range(min(2, len(extra)))] if extra else []
    st["elecIdx"] = st["elecIdx"] + 2
    for q in cfg.get("queries", []) + picked:
        r = f.get("https://www.googleapis.com/youtube/v3/search", check_robots=False, params={
            "part": "snippet", "q": q, "type": "video", "regionCode": "KR", "relevanceLanguage": "ko",
            "publishedAfter": after, "maxResults": 25, "order": "date"}, headers={"X-Goog-Api-Key": key})
        r.raise_for_status()
        ids += [it["id"]["videoId"] for it in r.json().get("items", [])]
    ids = list(dict.fromkeys(ids))
    events, skipped = [], {}
    for i in range(0, len(ids), 50):  # 영상 설명은 videos.list로(50개당 1단위)
        r = f.get("https://www.googleapis.com/youtube/v3/videos", check_robots=False,
                  params={"part": "snippet", "id": ",".join(ids[i:i + 50])}, headers={"X-Goog-Api-Key": key})
        r.raise_for_status()
        for it in r.json().get("items", []):
            sn = it["snippet"]
            desc = sn.get("description", "")
            if not (STRONG.search(desc) and re.search(r"댓글|구독|좋아요|응모", desc) and find_dates(desc)):
                skipped[it["id"]] = "설명란에 경품·참여·날짜가 함께 없음"
                continue
            ev, why = build_event(src="yt", sid=it["id"], title=sn["title"], url=f"https://www.youtube.com/watch?v={it['id']}",
                                  org=sn.get("channelTitle"), body=desc, extra_tags=["유튜브 참여"], plat_hint="yt")
            (events.append(ev) if ev else skipped.__setitem__(it["id"], why))
    return {"events": events, "seen": [e["id"] for e in events], "listed": len(ids), "skipped": skipped}


# ---- 네이버 클라우드 NAVER API HUB 검색(블로그·카페·웹문서) ----
# 공식 한도는 하루 25,000회. 수집기는 20,000회에서 멈추고 그날은 더 호출하지 않는다.
# 키는 GitHub secret NAVER_CLIENT_ID / NAVER_CLIENT_SECRET 이고, 헤더 이름만 HUB 방식이다.
NAVER_HUB = "https://naverapihub.apigw.ntruss.com"
NAVER_DAILY_LIMIT = 20_000
NAVER_DISPLAY = 100  # 1~100
NAVER_START_MAX = 1000  # start는 1~1000. display 100이면 마지막 시작은 901
# 검색은 미국 러너에서 한국 게이트웨이로 간다. 한 건이 수 초라 순서대로 수백 건을 치면
# 수집 작업 25분을 넘긴다. 여러 검색어를 동시에 치고, 이 시간이 지나면 모은 것만 반환한다.
NAVER_WORKERS = 6
NAVER_BUDGET_SEC = 8 * 60
NAVER_TIMEOUT = 12

_naver_tls = threading.local()


def _log(msg):
    print(msg, flush=True)


def naver_searches(cfg):
    """한 회차에 칠 검색 (종류, 검색어). webkr(웹문서)만 sns_queries를 쓴다.
    form_queries는 블로그·카페·웹문서에 더하고, 먼저 친다. 기존 검색어는 빼지 않는다."""
    kinds = list(cfg.get("types", ["blog", "cafearticle", "webkr"]))
    extra = [q for q in cfg.get("form_queries", []) if q]
    out = []
    for kind in kinds:
        out.extend((kind, query) for query in extra)
    for kind in kinds:
        base = cfg.get("sns_queries", []) if kind == "webkr" else cfg.get("queries", [])
        out.extend((kind, query) for query in base if query not in extra)
    return out


def naver_snippet(title, desc, link, today):
    """검색 요약 한 건. ('keep'|'ended'|'skip', 진행 중이면 True, 직접 폼 목록).
    구글폼·네이버폼 주소가 있으면 마감일이 요약에 없어도 남긴다. 마감이 지난 글은 버린다.
    진행 중은 뒤 페이지를 볼지 정할 때만 쓴다. 날짜 없는 폼만으로는 다음 페이지를 보지 않는다."""
    direct, short = forms.candidates(f"{title}\n{desc}\n{link}")
    formish = bool(direct) or any("forms.gle/" in u or "form.naver.com/" in u for u in short)
    _start, end = period(desc or "")
    if end is None:
        dates = find_dates(desc or "")
        end = max(dates) if dates else None
    if isinstance(today, dt.datetime):
        today = today.date()
    ended = end is not None and end < today
    ongoing = end is not None and end >= today
    if ended:
        return "ended", False, direct
    if formish or (STRONG.search(f"{title}{desc}") and find_dates(desc or "")):
        return "keep", ongoing, direct
    return "skip", False, direct


def naver_runs_per_day(interval_min, slack_sec=0):
    """이 주기라면 하루(24시간)에 최대 몇 번 도는지. 첫 실행 뒤 간격마다 한 번.
    slack_sec는 pipeline.due가 주기보다 일찍 허용하는 초다. 간격이 0 이하면 None."""
    gap = int(interval_min) * 60 - int(slack_sec)
    if gap <= 0:
        return None
    return 1 + (24 * 60 * 60 - 1) // gap


def _naver_quota(state, today):
    """한국 날짜 기준 오늘 호출 수. 날짜가 바뀌면 0부터 다시 센다."""
    quota = state.setdefault("naver", {})
    if quota.get("date") != today:
        quota["date"] = today
        quota["calls"] = 0
    quota["calls"] = int(quota.get("calls") or 0)
    return quota


def _naver_session():
    s = getattr(_naver_tls, "s", None)
    if s is None:
        s = requests.Session()
        s.headers.update({"User-Agent": "tikkeul-bot/1.0", "Accept-Language": "ko-KR,ko;q=0.9"})
        _naver_tls.s = s
    return s


def _naver_fetch(f, url, headers, params):
    """테스트 대역은 f.get. 실제 수집은 호스트 간격 없이 스레드마다 세션을 쓴다."""
    if not isinstance(f, Fetcher):
        return f.get(url, check_robots=False, headers=headers, params=params)
    return _naver_session().get(url, headers=headers, params=params, timeout=NAVER_TIMEOUT)


def naver(f, state, cfg):
    cid, sec = os.environ.get("NAVER_CLIENT_ID"), os.environ.get("NAVER_CLIENT_SECRET")
    if not (cid and sec):
        raise NotConfigured("NAVER_CLIENT_ID/SECRET 없음")
    hdr = {"X-NCP-APIGW-API-KEY-ID": cid, "X-NCP-APIGW-API-KEY": sec}
    today = today_kst().isoformat()
    quota = _naver_quota(state, today)
    today_d = today_kst()
    plan = naver_searches(cfg)
    deadline = time.monotonic() + NAVER_BUDGET_SEC
    lock = threading.Lock()
    flags = {"time": False, "quota": False, "auth": False}
    t0 = time.monotonic()

    def take_slot():
        with lock:
            if flags["auth"]:
                return "auth"
            if time.monotonic() >= deadline:
                flags["time"] = True
                return "time"
            if quota["calls"] >= NAVER_DAILY_LIMIT:
                flags["quota"] = True
                return "quota"
            quota["calls"] += 1  # 실패해도 네이버는 횟수로 치므로 호출 전에 센다
            if hasattr(f, "count"):
                f.count += 1
            return "ok"

    def one_query(kind, query):
        events, skipped, listed, held = [], {}, 0, 0
        start = 1
        # webkr은 인스타·X·유튜브 원문 링크를 찾는 경로. 최신순이라 뒤는 오래된 글이다.
        # 남긴 글 가운데 아직 진행 중인 것이 있을 때만 다음 페이지를 본다.
        while start <= NAVER_START_MAX:
            slot = take_slot()
            if slot != "ok":
                held += 1
                break
            url = f"{NAVER_HUB}/search/v1/{kind}"
            try:
                r = _naver_fetch(f, url, hdr, {
                    "query": query, "display": NAVER_DISPLAY, "start": start, "sort": "date", "format": "json"})
                if getattr(r, "status_code", 200) in (401, 403):
                    with lock:
                        flags["auth"] = True
                    raise PermissionError("네이버 검색 인증 실패")
                r.raise_for_status()
                items = r.json().get("items") or []
            except PermissionError:
                raise
            except Exception as e:
                skipped[f"{kind}:{query}:{start}"] = type(e).__name__
                _log(f"naver {kind} start={start} 실패 {type(e).__name__} +{time.monotonic()-t0:.0f}s")
                break
            ongoing = False
            kept = 0
            for it in items:
                title = htmllib.unescape(re.sub(r"<[^>]+>", "", it.get("title") or ""))
                desc = htmllib.unescape(re.sub(r"<[^>]+>", "", it.get("description") or ""))
                link = it.get("link") or ""
                if not link:
                    continue
                decision, is_open, _direct = naver_snippet(title, desc, link, today_d)
                if decision != "keep":
                    skipped[link] = "마감된 행사" if decision == "ended" else "요약에 경품·날짜 없음"
                    continue
                # 경품명 없는 글은 저장하지 않아도, 같은 검색의 뒤 페이지에 폼이 있을 수 있다.
                if is_open:
                    ongoing = True
                plat = ("insta" if "instagram.com" in link else "x" if re.search(r"//(?:www\.)?(?:x|twitter)\.com/", link)
                        else "yt" if "youtube.com" in link else "naver" if kind != "webkr" else "web")
                ev, why = build_event(src="nv", sid=link, title=title, url=link,
                                      org=it.get("bloggername") or it.get("cafename"), body=desc, plat_hint=plat)
                if not ev or roundup.reject_incoming(ev):
                    skipped[link] = roundup.REASON if ev else why
                    continue
                listed += 1
                kept += 1
                ev["tags"].append("원문 미확인")
                events.append(ev)
            _log(f"naver {kind} start={start} calls={quota['calls']} kept={kept} open={int(ongoing)} +{time.monotonic()-t0:.0f}s")
            if len(items) < NAVER_DISPLAY or not ongoing:
                break
            start += NAVER_DISPLAY
        return {"events": events, "skipped": skipped, "listed": listed, "held": held}

    events, skipped, listed, held = [], {}, 0, 0
    workers = NAVER_WORKERS if isinstance(f, Fetcher) and len(plan) > 1 else 1
    if workers == 1:
        parts = []
        for kind, query in plan:
            try:
                parts.append(one_query(kind, query))
            except PermissionError:
                flags["auth"] = True
                break
    else:
        parts = []
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = [pool.submit(one_query, kind, query) for kind, query in plan]
            for fut in futs:
                try:
                    parts.append(fut.result())
                except PermissionError:
                    flags["auth"] = True
                    break
    if flags["auth"]:
        raise PermissionError("네이버 검색 인증 실패")
    for part in parts:
        events.extend(part["events"])
        skipped.update(part["skipped"])
        listed += part["listed"]
        held += part["held"]
    usage = {"date": today, "calls": quota["calls"], "limit": NAVER_DAILY_LIMIT, "held": held}
    if flags["time"]:
        usage["note"] = f"수집 시간 {NAVER_BUDGET_SEC}초가 지나 남은 검색 {held}건은 호출하지 않음"
    elif flags["quota"] and held:
        usage["note"] = f"하루 한도 {NAVER_DAILY_LIMIT}회에 닿아 검색 {held}건은 호출하지 않음"
    return {"events": events, "seen": [e["id"] for e in events], "listed": listed, "skipped": skipped, "quota": usage}


# ---- 텔레그램 공개 채널 웹 미리보기(t.me/s/채널) ----
def telegram(f, state, cfg):
    chans = cfg.get("channels", [])
    if not chans:
        raise NotConfigured("수집할 공개 채널 목록이 비어 있음")
    events, skipped, listed = [], {}, 0
    for ch in chans:
        d = f.doc(f"https://t.me/s/{ch}")
        for msg in d.xpath("//div[contains(@class,'tgme_widget_message ')]"):
            listed += 1
            post = msg.get("data-post")
            body = text_of((msg.xpath(".//div[contains(@class,'tgme_widget_message_text')]") or [None])[0])
            if not (body and STRONG.search(body) and find_dates(body)):
                continue
            links = [h for h in msg.xpath(".//div[contains(@class,'tgme_widget_message_text')]//a/@href") if h.startswith("http") and "t.me/" not in h]
            first = body.splitlines()[0][:80]
            ev, why = build_event(src="tg", sid=post, title=first, url=links[0] if links else f"https://t.me/{post}",
                                  org=None, body=body, plat_hint="tg", list_url=f"https://t.me/{post}")
            if ev:
                if not links:
                    ev["tags"].append("원문 미확인")
                events.append(ev)
            else:
                skipped[post] = why
    return {"events": events, "seen": [e["id"] for e in events], "listed": listed, "skipped": skipped}
