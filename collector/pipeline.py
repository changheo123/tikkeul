# 수집 파이프라인: 출처 실행 → 무료·중복 검증 → DB 병합 → 종료·링크 처리 → 안전 점검 → 저장
# 사용: python -m collector.pipeline [--force] [--only 출처]
import argparse
import datetime as dt
import difflib
import json
import os
import re
import sys
import time
import traceback
from pathlib import Path

from lxml import html as LH

from . import backfill, cleanup, electronics, forms, notices, proof, restrict, verify
from .common import Fetcher, deadline_passed, norm_date, now_kst, today_kst
from .extract import norm_url, norm_title, is_show_invite, pay_required
from .sources import events_kr, public_boards, api_sources, aggregators, experience, contest_boards, open_sources, extra
from . import naverday

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CONFIG = ROOT / "config" / "sources.json"

SOURCES = {
    # 원문 링크를 주는 출처를 먼저 돌려, 같은 이벤트가 목록 사이트에서 나오면 원문 쪽에 합쳐지게 한다
    "korissue": aggregators.korissue,
    "korissue_orgs": aggregators.korissue_orgs,
    "events_kr": events_kr.collect,
    "eventhouse": aggregators.eventhouse,
    "eventhouse_search": aggregators.eventhouse_search,
    "danawa": aggregators.danawa,
    "sbs": aggregators.sbs,
    "reviewnote": experience.reviewnote,
    "mrblog": experience.mrblog,
    "gangnam": experience.gangnam,
    "contestkorea": contest_boards.contestkorea,
    "wevity": contest_boards.wevity,
    "busan": public_boards.busan,
    "mohw": public_boards.mohw,
    "touredu": public_boards.touredu,
    "yuvent": open_sources.yuvent,
    "gonggongevent": open_sources.gonggongevent,
    "zzalzzal": extra.zzalzzal,
    "ddalkak": extra.ddalkak,
    "rss_feeds": extra.rss_feeds,
    "youtube": api_sources.youtube,
    "naver": api_sources.naver,
    "telegram": api_sources.telegram,
}
# 1단계에서 사람이 근거를 확인한 무료 예외(장부)
PAY_OK = {
    "jjwf-kakao-together-cheer-share-2026": "기부는 필수가 아니라고 공지에 안내됨",
    "e169": "설문 1건당 주최 측이 매칭기부하는 방식으로, 참여자 결제 없음(목록 메모 기준)",
    "e184": "'기부니'는 이벤트 이름의 말장난이며 결제 조건 없음(목록 메모 기준). 4~9월 행복취향.ZIP 3건 이상 참여자 대상",
}
NO_LINK_CHECK = re.compile(r"instagram\.com|youtube\.com|youtu\.be|blog\.naver\.com|cafe\.naver\.com|t\.me/|forms\.gle|docs\.google\.com|form\.naver\.com|naver\.me")


def load(p, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def dump(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, p)  # 쓰다 실패해도 기존 파일이 깨지지 않게 교체 방식으로 저장


def seed_from_ledger(db):
    """DB가 비어 있으면 1단계 승인 장부(공연초대 제외)를 첫 데이터로 넣는다."""
    led = load(ROOT / "legacy" / "ledger-2026-10-27.json", {"events": []})
    n = 0
    for e in led["events"]:
        if e["kind"] == "공연 초대" or ("공연 초대권" in (e.get("prize") or "") and "현장 관람" in e["tags"]):
            continue
        txt = " ".join(e["needs"] + e["steps"] + [e["title"], e.get("prize") or ""])
        if re.search(r"구매|결제|입금|참가비|유료|기부", txt) and e["id"] not in PAY_OK:
            continue
        e = dict(e)
        e.update({"src": "ledger", "srcUrls": [e["url"]], "firstSeen": e.get("checked") or "2026-10-27",
                  "lastSeen": "2026-10-27", "status": "active", "freeNote": PAY_OK.get(e["id"])})
        db["events"][e["id"]] = e
        n += 1
    return n


def keys_of(e):
    ks = {norm_url(u) for u in [e.get("url"), e.get("listUrl"), *e.get("srcUrls", [])] if u}
    return {k for k in ks if k}


def find_dup(db, ev, index):
    """같은 원문 URL이거나, 제목이 거의 같고 마감일이 같으면 같은 이벤트로 본다."""
    for k in keys_of(ev):
        if k in index:
            return index[k]
    t = norm_title(ev["title"])
    if len(t) < 6:
        return None
    # 마감일이 같은 글(또는 마감일이 없는 글)끼리만 제목을 비교한다
    by_end = db["_ix"]["end"]
    pool = by_end.get(ev.get("end"), []) + by_end.get(None, []) if ev.get("end") else [x for v in by_end.values() for x in v]
    og = norm_org(ev.get("org"))
    for oid, ot, oo in pool:
        if db["events"].get(oid, {}).get("status") == "rejected":
            continue
        # 모음 사이트 제목은 '퀴즈 풀고 커피 받자'처럼 비슷한 것이 많아 주최가 다르면 다른 이벤트로 본다
        if og and oo and not (og in oo or oo in og or difflib.SequenceMatcher(None, og, oo).ratio() >= 0.6):
            continue
        if ot and ((len(ot) >= 6 and (t in ot or ot in t)) or difflib.SequenceMatcher(None, t, ot).ratio() >= 0.86):
            return oid
    # 공모전 포털은 제목을 다르게 쓰는 일이 많아, 주최·시작일·마감일이 모두 같으면 같은 이벤트로 본다
    if ev.get("src") in ("ck", "wv") and og and len(og) >= 3 and ev.get("start") and ev.get("end"):
        for oid, ot, oo in by_end.get(ev["end"], []):
            o = db["events"].get(oid, {})
            if oo and (og in oo or oo in og) and o.get("start") == ev["start"]:
                return oid
    return None


def norm_org(o):
    """주최명 비교용: 괄호·말줄임·공백·'(주)' 제거."""
    o = re.sub(r"\(주\)|㈜|주식회사|\.\.+|…|\([^)]*\)|\s", "", o or "")
    return o.lower()


def _index_add(ix, oid, o):
    for k in keys_of(o):
        ix["url"].setdefault(k, oid)
    ix["end"].setdefault(o.get("end"), []).append((oid, norm_title(o["title"]), norm_org(o.get("org"))))


def _index(db):
    """실행 중 한 번만 만드는 중복 판별 색인(URL·마감일별 제목). 저장 전에 지운다."""
    if "_ix" not in db:
        db["_ix"] = {"url": {}, "end": {}}
        for oid, o in db["events"].items():
            _index_add(db["_ix"], oid, o)
    return db["_ix"]


AGG_URL = backfill.AGG_URL


def merge(db, ev, today, stats):
    ix = _index(db)
    oid = find_dup(db, ev, ix["url"])
    force = ev.pop("forceEnded", None)
    if oid is None:
        if force and ev.get("end") and (dt.date.fromisoformat(today) - dt.date.fromisoformat(ev["end"])).days > 45:
            return None  # 오래 지난 종료 행사는 새로 넣지 않는다
        ev.update({"srcUrls": [u for u in {ev["url"], ev.get("listUrl")} if u], "firstSeen": today, "lastSeen": today,
                   "status": "ended" if force else "active"})
        now = now_kst()
        if now.date().isoformat() == today:  # 첫 등록 시각(에이전트 피드 added_at). 날짜가 다른 재처리에서는 기록하지 않는다
            ev["addedAt"] = now.isoformat(timespec="seconds")
            ev["updatedAt"] = ev["addedAt"]
        else:
            ev["updatedAt"] = f"{today}T00:00:00+09:00"
        ev["sources"] = [{"id": ev["id"], "src": ev.get("src"), "url": ev.get("url")}]
        if force:
            ev["ended_reason"] = "출처에서 이미 마감된 행사"
        db["events"][ev["id"]] = ev
        _index_add(ix, ev["id"], ev)
        stats["added"] += 1
        return ev["id"]
    o = db["events"][oid]
    for k in keys_of(ev):
        ix["url"].setdefault(k, oid)
    stats["merged"] += 1
    if force and o.get("status") == "active":
        o["status"] = "ended"
        o["ended_reason"] = "출처에서 이미 마감된 행사"
        if ev.get("end") and (not o.get("end") or ev["end"] < o["end"]):
            for k in ("start", "end", "announce"):
                if ev.get(k):
                    o[k] = ev[k]
    o["lastSeen"] = today
    changed = False
    o.setdefault("srcUrls", [])
    if len(ev.get("prizeAll") or []) > len(o.get("prizeAll") or []):
        o["prizeAll"] = ev["prizeAll"]  # 전체 경품 목록은 더 자세한 쪽으로
    for u in ev.get("formLinks", []):  # 응모 폼 후보는 어느 출처에서 왔든 모은다(승인 장부 포함)
        if u not in o.setdefault("formLinks", []):
            o["formLinks"].append(u)
    if ev.get("rawText") and not o.get("rawText"):
        o["rawText"] = ev["rawText"]
    for u in (ev["url"], ev.get("listUrl")):
        if u and u not in o["srcUrls"]:
            o["srcUrls"].append(u)
    if o.get("cand"):
        # 출처가 잘라 놓은 경품명('스타벅스 아메리카노..')은 같은 말로 시작하는 온전한 표기로 복원한다
        head = (o.get("prize") or "").split("..")[0].strip()
        if ".." in (o.get("prize") or "") and len(head) >= 2 and ".." not in (ev.get("prize") or "") and (ev.get("prize") or "").startswith(head):
            o["prize"] = ev["prize"]
        # 자동 후보끼리는 비어 있던 값만 채운다(이미 있는 값을 덮어쓰지 않음)
        for k in ("org", "prize", "count", "start", "end", "announce"):
            if not o.get(k) and ev.get(k):
                o[k] = ev[k]
                changed = True
        if not o.get("steps") and ev.get("steps"):
            o["steps"] = ev["steps"]
            changed = True
        # 모음 사이트 링크보다 주최 원문 링크를 대표 링크로
        if AGG_URL.search(o["url"]) and not AGG_URL.search(ev["url"]):
            o["url"] = ev["url"]
            o["tags"] = [t for t in o["tags"] if t != "원문 미확인"]
            changed = True
    cleanup._remember_source(o, ev)
    if changed or (force and o.get("status") == "ended"):
        o["updatedAt"] = now_kst().isoformat(timespec="seconds")
    elif not o.get("updatedAt"):
        o["updatedAt"] = o.get("addedAt") or f"{o.get('firstSeen') or today}T00:00:00+09:00"
    return oid


def hide_secrets(text):
    """공개 저장소에 남는 실행 기록에서 API 키·비밀값을 가린다."""
    for name in ("YT_API_KEY", "NAVER_CLIENT_ID", "NAVER_CLIENT_SECRET"):
        v = os.environ.get(name)
        if v:
            text = text.replace(v, "***")
    return re.sub(r"(?i)([?&](?:key|client_secret|token)=)[^&\s'\"]+", r"\1***", text)


def normalize_dates(db):
    """날짜를 YYYY-MM-DD로 맞춘다. 해석 못 한 값은 원문을 남기고 비운다(종료로 처리하지 않음)."""
    fixed = 0
    for e in db["events"].values():
        for k in ("start", "end", "announce"):
            v = e.get(k)
            if v is None:
                continue
            n = norm_date(v)
            if n != v:
                e[k] = n
                if n is None:
                    e[k + "Raw"] = str(v)
                fixed += 1
    return fixed


def drop_broken(db):
    """파서 오류로 제목이 깨진 글을 지운다(아직 모집 중이면 다음 수집 때 올바른 제목으로 다시 들어온다)."""
    bad = [k for k, e in db["events"].items() if e.get("src") == "rn" and re.fullmatch(r"선착순 \d+ 체험단", e.get("title") or "")]
    for k in bad:
        del db["events"][k]
    return len(bad)


def update_status(db, today, cfg):
    """한국 날짜 기준: 마감일이 지난 건만 종료. 마감일 미상은 유지하고, 한 번 종료된 건은 되살리지 않는다."""
    keep = cfg.get("keep_ended_days", 45)
    t = dt.date.fromisoformat(today)
    pruned = 0
    for oid in list(db["events"]):
        e = db["events"][oid]
        if e.get("status") in ("rejected", "removed", "excluded", "merged"):
            continue
        if e.get("status") != "ended":
            if deadline_passed(e.get("end"), e.get("endTime"), today, now_kst()):
                e["status"] = "ended"
                e["updatedAt"] = now_kst().isoformat(timespec="seconds")
            else:
                e["status"] = "active"
        # 오래 지난 종료 이벤트는 DB에서 정리(이력은 git에 남음)
        endd = e.get("end") or e.get("lastSeen")
        if e["status"] == "ended" and endd and (t - dt.date.fromisoformat(endd)).days > keep:
            del db["events"][oid]
            pruned += 1
    return pruned


def check_links(f, db, today, limit):
    """진행 중 이벤트의 원문 링크를 오래 확인 안 한 순서로 몇 개씩 확인. 404·410이 두 번 나오면 내린다."""
    act = [e for e in db["events"].values() if e.get("status") == "active" and e.get("url")]
    act.sort(key=lambda e: e.get("linkChecked") or "")
    done = {"checked": 0, "ok": 0, "dead": 0, "skip": 0, "error": 0}
    for e in act:
        if done["checked"] >= limit:
            break
        if NO_LINK_CHECK.search(e["url"]) or AGG_URL.search(e["url"]):  # SNS·폼·모음 사이트는 원문 확인 대상이 아님
            if e.get("linkChecked") != today:
                e["linkChecked"], e["linkStatus"] = today, "skip"
                done["skip"] += 1
            continue
        done["checked"] += 1
        e["linkChecked"] = today
        try:
            r = f.get(e["url"], allow_redirects=True)
            code = r.status_code
        except PermissionError:
            e["linkStatus"] = "robots"
            continue
        except Exception as ex:
            e["linkStatus"] = f"error {type(ex).__name__}"
            done["error"] += 1
            continue
        if code in (404, 410):
            e["linkFail"] = e.get("linkFail", 0) + 1
            e["linkStatus"] = f"http {code}"
            if e["linkFail"] >= 2:
                e["status"] = "removed"
                done["dead"] += 1
        else:
            e["linkFail"] = 0
            e["linkStatus"] = "ok" if code < 400 else f"http {code}"
            done["ok"] += code < 400
    return done


def audit(db, today):
    """매 실행 품질 점검. 유료·공연초대는 제외(excluded), 의심 항목은 issues에 '확인 필요' 사유를 단다.
    마감일·링크를 추측해 고치지 않고 표시만 한다."""
    t = dt.date.fromisoformat(today)
    res = {"excluded": 0, "flagged": 0, "merged": 0}
    act = [e for e in db["events"].values() if e.get("status") == "active"]
    for e in act:
        text = " ".join([e["title"], e.get("prize") or "", *e.get("steps", []), *e.get("needs", [])])
        if e.get("src") != "ledger" and e["id"] not in PAY_OK and pay_required(text):
            e["status"], e["excluded"] = "excluded", "유료 조건"
            res["excluded"] += 1
            continue
        if is_show_invite(e["title"] + " " + (e.get("prize") or "")):
            e["status"], e["excluded"] = "excluded", "공연초대"
            res["excluded"] += 1
            continue
        issues = []
        if e.get("start") and e.get("end") and e["end"] < e["start"]:
            issues.append("응모 기간")
        if e.get("end") and dt.date.fromisoformat(e["end"]) > t + dt.timedelta(days=200):
            issues.append("마감일")
        ls = e.get("linkStatus") or ""
        if ls.startswith("error") or ls == "robots" or ls.startswith("http 4") or ls.startswith("http 5"):
            issues.append("원문 링크 접속")
        if issues != e.get("issues", []):
            e["issues"] = issues
        res["flagged"] += bool(issues)
    # 제목(정규화)·마감일이 완전히 같고 주최명 앞 두 글자가 같으면 같은 이벤트(예: 전북특별자치도 / 전북시)
    seen = {}
    for e in sorted((x for x in db["events"].values() if x.get("status") == "active"), key=lambda x: (x.get("cand", True), x["id"])):
        key = (norm_title(e["title"]), e.get("end"), norm_org(e.get("org"))[:2])
        if len(key[0]) < 8 or not key[2]:
            continue
        if key in seen:
            keep = db["events"][seen[key]]
            keep.setdefault("srcUrls", [])
            for u in [e.get("url"), *e.get("srcUrls", [])]:
                if u and u not in keep["srcUrls"]:
                    keep["srcUrls"].append(u)
            e["status"], e["excluded"] = "merged", seen[key]
            res["merged"] += 1
        else:
            seen[key] = e["id"]
    return res


FORM_NO_FETCH = re.compile(r"instagram\.com|youtube\.com|youtu\.be|blog\.naver\.com|cafe\.naver\.com|facebook\.com|//x\.com/|twitter\.com|t\.me/|eventhouse\.kr|reviewnote\.co\.kr|mrblog\.net|event\.danawa\.com")  # 체험단·다나와는 자체 사이트에서 신청


FORM_SCAN_V = 2  # 추출 규칙이 넓어지면 올린다(원본 페이지를 다시 읽어 재분석)


def _page_html(f, url):
    """원본 페이지에서 메뉴·스크립트를 뺀 (HTML, 글자). robots 차단·오류는 예외로 올린다."""
    d = f.doc(url)
    for bad in d.xpath("//script|//style|//nav|//header|//footer"):
        bad.drop_tree()
    return LH.tostring(d, encoding="unicode"), d.text_content()


def process_forms(db, state, today, cfg):
    """모든 이벤트의 form_url을 정한다. 저장된 글·링크를 먼저 보고, 없으면 원본 페이지를 예산 안에서 다시 읽는다."""
    res = {"direct": 0, "short_ok": 0, "pages": 0, "page_found": 0, "page_err": 0}
    f = Fetcher(min_interval=cfg.get("min_interval_sec", 1.0), timeout=10, retries=0)
    cache = state.setdefault("shortlinks", {})
    budget = {"short": cfg.get("short_checks_per_run", 150)}

    def resolver(u):
        if u not in cache and budget["short"] <= 0:
            return None, "unverified"
        if u not in cache:
            budget["short"] -= 1
        return forms.resolve_short(f, u, cache, today)

    def decide(e, active):
        text = " ".join(x or "" for x in [e.get("title"), e.get("prize"), e.get("url"), *(e.get("steps") or []), *(e.get("needs") or []),
                                          *(e.get("srcUrls") or []), e.get("rawText")])
        final, pending = forms.pick(text, e.get("formLinks") or [], resolver if active else None)
        # 글 주소 자체가 buly·t.co 같은 단축이면, 본문 스캔에 없어도 그 주소만 따라간다.
        own = (e.get("url") or "").split("?")[0]
        if not final and active and forms.SHORT_HOST.match(own):
            got, st = resolver(own)
            if got:
                final, pending = got, []
            elif st == "unverified" and own not in pending:
                pending.append(own)
        if final:
            res["direct" if not (e.get("formLinks") and final not in e["formLinks"] and final not in text) else "short_ok"] += 1
        return final, pending

    events = list(db["events"].values())
    # 주소 자체가 단축 폼인 글(forms.gle·naver.me)을 먼저 푼다. 뒤쪽 페이지 조회에 예산을 다 쓰지 않게 한다.
    events.sort(key=lambda e: (
        0 if forms.SHORT_HOST.match(e.get("url") or "") or e.get("formPending") else 1,
        e.get("end") or "9999",
        e.get("id") or "",
    ))
    for e in events:
        e.setdefault("form_url", None)
        if e["form_url"]:
            continue
        e["form_url"], pending = decide(e, e.get("status") == "active")
        if pending:
            e["formPending"] = pending
        else:
            e.pop("formPending", None)

    # 저장된 글에 폼이 없는 진행 중 이벤트: 마감이 가까운 것부터 원본 페이지를 다시 읽는다(7일에 한 번)
    t = dt.date.fromisoformat(today)
    todo = [e for e in events if e.get("status") == "active" and not e["form_url"] and not e.get("formPending")
            and (e.get("formScanV") != FORM_SCAN_V or not e.get("formChecked") or (t - dt.date.fromisoformat(e["formChecked"])).days >= 7)]
    todo.sort(key=lambda e: e.get("end") or "9999")
    t0, limit, cap = time.time(), cfg.get("form_pages_per_run", 300), cfg.get("form_pages_sec", 480)
    for e in todo:
        pages = [u for u in [e.get("url"), *(e.get("srcUrls") or [])]
                 if u and u.startswith("http") and not FORM_NO_FETCH.search(u) and not forms.is_form(u)
                 and (u == e.get("url") or "events.kr/event.php" in u)]
        pages = list(dict.fromkeys(pages))
        if not pages:
            continue
        if res["pages"] >= limit or time.time() - t0 > cap:
            break
        e["formChecked"], e["formScanV"] = today, FORM_SCAN_V
        for u in pages:
            res["pages"] += 1
            try:
                page, text = _page_html(f, u)
            except Exception:
                res["page_err"] += 1
                continue
            direct, short = forms.candidates(page)
            if len(direct) > 3 or len(short) > 5:
                continue  # 폼이 여러 개인 페이지(목록·메뉴 등)는 어느 것이 이 이벤트인지 확정할 수 없다
            for x in direct + short:
                if x not in e.setdefault("formLinks", []):
                    e["formLinks"].append(x)
            flags = restrict.scan_strong(text)
            if flags:
                e["pageFlags"] = flags
        if e.get("formLinks"):
            e["form_url"], pending = decide(e, True)
            res["page_found"] += bool(e["form_url"])
            if pending:
                e["formPending"] = pending
    # 이벤트하우스 원문은 로그인 뒤라, 폼 이동 주소(fgo.php?go=4)만 따라간다
    eh = aggregators.fill_eh_forms(db, f, cache, today, cfg.get("eh_form_per_run", 0))
    res["eh_checked"], res["eh_found"] = eh["checked"], eh["found"]
    return res


def classify_restrictions(db):
    """전체 이벤트의 참여 제한을 다시 판별한다(규칙이 바뀌어도 매 실행 반영)."""
    res = {"restricted": 0, "review": 0}
    for e in db["events"].values():
        verdict, reason = restrict.classify(e)
        # is_restricted는 true/false만. 불확실하면 제한으로 확정하지 않고 검토 메모만 남긴다
        e["is_restricted"] = verdict is True
        e["restriction_reason"] = reason if verdict is True else None
        e["restriction_note"] = reason if verdict is None else None
        res["restricted"] += verdict is True
        res["review"] += verdict is None
    return res


def classify_proof(db):
    """전체 이벤트의 인증 필요 여부를 매 실행 다시 계산한다(목록 제외 조건이 아님)."""
    n = 0
    for e in db["events"].values():
        e["needs_proof"], e["proof_reason"] = proof.classify(e)
        n += e["needs_proof"]
    return n


def classify_electronics(db):
    """전체 이벤트의 전자기기 경품 분류를 매 실행 다시 계산한다."""
    n = 0
    for e in db["events"].values():
        e["elec"], e["elec_models"] = electronics.classify(e)
        n += bool(e["elec"])
    return n


def apply_overrides(db):
    """관리자 수정(data/overrides.json): approve·reject·edit. GitHub 저장소 권한이 있는 사람만 고칠 수 있다."""
    ov = load(DATA / "overrides.json", {})
    for oid in ov.get("approve", []):
        if oid in db["events"]:
            e = db["events"][oid]
            e["cand"] = False
            if e.get("grade") == "C":
                e["grade"] = "A"
            e["checked"] = e.get("checked") or today_kst().isoformat()
    for oid in ov.get("reject", []):
        if oid in db["events"]:
            db["events"][oid]["status"] = "rejected"
    for oid, fields in ov.get("edit", {}).items():
        if oid in db["events"]:
            db["events"][oid].update(fields)


DUE_SLACK_SEC = 120  # 주기가 2분 이내면 이번 회차에 포함한다


def due(state, name, interval_min, now):
    last = state.get("lastRun", {}).get(name)
    if not last:
        return True
    return (now - dt.datetime.fromisoformat(last)).total_seconds() >= interval_min * 60 - DUE_SLACK_SEC


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="주기와 관계없이 모든 출처 실행")
    ap.add_argument("--only", help="이 출처만 실행")
    ap.add_argument("--no-links", action="store_true")
    ap.add_argument("--collect-only", action="store_true", help="API 수집만 하고 디스크에 체크포인트를 남긴다")
    ap.add_argument("--check-only", action="store_true", help="저장된 수집분을 점검하고 결과를 저장한다")
    a = ap.parse_args(argv)
    if a.collect_only and a.check_only:
        ap.error("--collect-only 와 --check-only 는 같이 쓸 수 없다")

    cfg = load(CONFIG, {})
    db = load(DATA / "db.json", {"events": {}})
    state = load(DATA / "state.json", {})
    runs = load(DATA / "runs.json", [])
    now = now_kst()
    today = now.date().isoformat()
    f = Fetcher(min_interval=cfg.get("min_interval_sec", 1.0))
    t0 = time.time()

    seeded = seed_from_ledger(db) if not db["events"] else 0
    prev_active = sum(1 for e in db["events"].values() if e.get("status") == "active")
    run = {"at": now.isoformat(timespec="seconds"), "seeded": seeded, "sources": {}}
    stats = {"added": 0, "merged": 0, "rejected": 0}

    def _log(msg):
        print(msg, flush=True)

    def _persist(phase):
        db.pop("_ix", None)
        if phase == "checked":
            db["meta"] = {"updated": now.isoformat(timespec="seconds")}
        dump(DATA / "db.json", db)
        dump(DATA / "state.json", state)
        saved = dict(run)
        saved["phase"] = phase
        runs.append(saved)
        dump(DATA / "runs.json", runs[-300:])

    if naverday.day_done(state, today) and not a.check_only:
        calls = naverday.calls_today(state, today)
        _log(f"구간 API수집 건너뜀 오늘 2만 회 네이버호출 {calls}")
        run["naverDay"] = "done"
        run["sources"]["naver"] = {"status": "cap", "reason": "하루 2만 회", "quota": state.get("naver")}
        runs.append(dict(run, phase="cap"))
        dump(DATA / "runs.json", runs[-300:])
        return 0

    if not a.check_only:
        _log(f"구간 API수집 시작 {now.isoformat(timespec='seconds')}")
    for name, fn in SOURCES.items():
        if a.check_only:
            break
        sc = cfg.get("sources", {}).get(name, {})
        if a.only and name != a.only:
            continue
        if not sc.get("enabled", True):
            run["sources"][name] = {"status": "off"}
            _log(f"출처 끝 {name} off +{time.time()-t0:.0f}s")
            continue
        if name == "naver" and naverday.day_done(state, today):
            run["sources"][name] = {"status": "cap", "reason": "하루 2만 회", "quota": state.get("naver")}
            _log(f"출처 끝 {name} cap +{time.time()-t0:.0f}s 네이버호출 {naverday.calls_today(state, today)}")
            continue
        # 2만 회 전에는 120분 주기와 상관없이 매 회차 10분 검색을 한다
        naver_due = name == "naver"
        if not naver_due and not a.force and not a.only and not due(state, name, sc.get("interval_min", 60), now):
            run["sources"][name] = {"status": "wait"}
            _log(f"출처 끝 {name} wait +{time.time()-t0:.0f}s")
            continue
        s0, req0 = time.time(), f.count
        _log(f"출처 시작 {name} +{time.time()-t0:.0f}s")
        f.min_interval = sc.get("min_interval_sec", cfg.get("min_interval_sec", 1.0))  # 사이트별 요청 간격
        if name == "korissue_orgs":
            sc = {**sc, "priority": backfill.via_orgs(db)}  # 아직 모음 사이트 링크인 주최사부터 원문을 찾는다
        try:
            r = fn(f, state, sc)
            added0, merged0 = stats["added"], stats["merged"]
            for ev in r["events"]:
                # 수집기가 놓친 경우까지 한 번 더: 공연초대·유료 조건은 저장하지 않는다
                if is_show_invite(ev["title"]) or pay_required(ev["title"] + " " + (ev.get("prize") or "")):
                    stats["rejected"] += 1
                    continue
                oid = merge(db, ev, today, stats)
                if oid and oid != ev["id"]:
                    state.setdefault("alias", {})[ev["id"]] = oid  # 병합된 글은 대표 이벤트 ID로 기억
            for sid in r.get("seen", []):
                sid = state.get("alias", {}).get(sid, sid)
                if sid in db["events"]:
                    db["events"][sid]["lastSeen"] = today
            # 이번 규칙에서 빠진 글(믿을 수 없는 X 게시물 등)은 진행 중에서 내린다
            for rid in r.get("rejected") or []:
                rid = state.get("alias", {}).get(rid, rid)
                old = db["events"].get(rid)
                if old and old.get("status") == "active":
                    old["status"] = "ended"
                    old["updatedAt"] = now.isoformat(timespec="seconds")
            entry = {"status": "ok", "listed": r.get("listed", 0), "new": stats["added"] - added0,
                     "merged": stats["merged"] - merged0, "skipped": len(r.get("skipped", {})),
                     "requests": f.count - req0, "sec": round(time.time() - s0, 1)}
            if r.get("quota"):  # 오늘 호출 수. 한도에 닿으면 note를 남기고 나머지는 호출하지 않는다
                entry["quota"] = r["quota"]
            run["sources"][name] = entry
            calls = (r.get("quota") or {}).get("calls")
            extra = f" 네이버호출 {calls}" if calls is not None else ""
            _log(f"출처 끝 {name} ok +{time.time()-t0:.0f}s 이번요청 {f.count-req0}{extra}")
            state.setdefault("lastRun", {})[name] = now.isoformat(timespec="seconds")
            state.setdefault("lastOk", {})[name] = now.isoformat(timespec="seconds")
            state.setdefault("lastSkipped", {})[name] = dict(list(r.get("skipped", {}).items())[:30])
        except api_sources.NotConfigured as e:
            run["sources"][name] = {"status": "unconfigured", "reason": str(e)}
            state.setdefault("lastRun", {})[name] = now.isoformat(timespec="seconds")
            _log(f"출처 끝 {name} unconfigured +{time.time()-t0:.0f}s")
        except Exception as e:
            # 출처 하나가 실패해도 다른 출처와 기존 데이터는 그대로 둔다(다음 실행에서 재시도)
            run["sources"][name] = {"status": "error", "error": hide_secrets(f"{type(e).__name__}: {e}")[:300],
                                    "trace": hide_secrets(traceback.format_exc())[-600:]}
            state.setdefault("fails", {})[name] = state.get("fails", {}).get(name, 0) + 1
            _log(f"출처 끝 {name} error +{time.time()-t0:.0f}s")
        else:
            state.setdefault("fails", {})[name] = 0

    if not a.check_only:
        nv = (run["sources"].get("naver") or {}).get("quota") or state.get("naver") or {}
        _log(f"구간 API수집 끝 +{time.time()-t0:.0f}s 요청 {f.count} 네이버호출 {nv.get('calls', 0)}")
        _persist("checkpoint")
        _log(f"구간 체크포인트 저장 +{time.time()-t0:.0f}s")
        if a.collect_only:
            return 0
    _log(f"구간 사이트점검 시작 +{time.time()-t0:.0f}s")
    db.pop("_ix", None)  # 색인은 수집 중에만 쓴다(아래에서 항목을 지울 수 있음)
    broken = drop_broken(db)
    dates = normalize_dates(db)
    shifted = cleanup.close_shifted(db, today)  # 게시일·본문 연도로 이미 끝난 행사를 바로 종료
    pruned = update_status(db, today, cfg)  # 폼 재조회 예산을 끝난 이벤트에 쓰지 않도록 먼저 종료 처리
    fcfg = {**cfg, "form_pages_per_run": 0, "short_checks_per_run": 0, "eh_form_per_run": 0} if a.no_links else cfg  # --no-links면 네트워크 조회 없음
    originals = backfill.adopt_known_originals(db)
    prize_fill = backfill.fill_prizes(db, today, {**cfg, "prize_pages_per_run": 0} if a.no_links else cfg)
    prize_fill["truncated"] = backfill.restore_truncated(db, today, {**cfg, "truncated_checks_per_run": 0} if a.no_links else cfg)
    form = process_forms(db, state, today, fcfg)
    deduped = cleanup.dedupe_forms(db)
    restricted = classify_restrictions(db)
    elec = classify_electronics(db)
    proofs = classify_proof(db)
    apply_overrides(db)  # 관리자 수정이 자동 판별보다 우선
    pruned += update_status(db, today, cfg)
    # 응모 링크 검증: 기한이 된 진행 중 이벤트만 예산 안에서(실패해도 수집 결과는 저장)
    vstore = verify.load(DATA / "verify.json")
    try:
        verified = verify.run(db, vstore, today, {**cfg, "verify_pages_per_run": 0} if a.no_links else cfg)
    except Exception as e:
        verified = {"error": hide_secrets(f"{type(e).__name__}: {e}")[:200]}
    # 원문 공지 읽기: 새 이벤트·출처 주소가 바뀐 이벤트만 예산 안에서(실패해도 수집 결과는 저장)
    nstore = notices.load(DATA / "notices.json")
    try:
        noticed = notices.run(db, nstore, today, {**cfg, "notice_pages_per_run": 0} if a.no_links else cfg)
    except Exception as e:
        noticed = {"error": hide_secrets(f"{type(e).__name__}: {e}")[:200]}
    links = {} if a.no_links else check_links(f, db, today, cfg.get("link_checks_per_run", 25))
    quality = audit(db, today)
    _log(f"구간 사이트점검 끝 +{time.time()-t0:.0f}s")
    active = sum(1 for e in db["events"].values() if e.get("status") == "active")
    run.update({"added": stats["added"], "merged": stats["merged"], "rejected": stats["rejected"], "pruned": pruned,
                "shifted": shifted, "formDedupe": deduped,
                "links": links, "quality": quality, "form": form, "restricted": restricted, "dates": dates, "broken": broken, "elec": elec, "proof": proofs, "originals": originals, "prizeFill": prize_fill, "verify": verified, "notices": noticed, "viaLeft": sum(1 for e in db["events"].values() if e.get("status") == "active" and AGG_URL.search(e.get("url") or "")), "active": active, "total": len(db["events"]), "requests": f.count,
                "sec": round(time.time() - t0, 1)})

    # 안전장치: 진행 중 건수가 이전의 절반 아래로 급감하면 저장하지 않고 실패로 끝낸다(기존 사이트 유지)
    if prev_active >= 20 and active < prev_active * 0.5:
        run["aborted"] = f"진행 중 {prev_active}→{active}건 급감, 저장 안 함"
        runs.append(run)
        dump(DATA / "runs.json", runs[-300:])
        print(json.dumps(run, ensure_ascii=False))
        return 2

    _log(f"구간 저장 시작 +{time.time()-t0:.0f}s")
    db.pop("_ix", None)
    db["meta"] = {"updated": now.isoformat(timespec="seconds")}
    # 오래된 종료 이벤트는 월별 보관 파일로 옮기고 캐시를 정리한다(급감 안전장치를 통과한 뒤에만)
    try:
        run["archive"] = cleanup.archive_ended(db, state, vstore, today, DATA / "archive")
    except Exception as e:
        run["archive"] = {"error": hide_secrets(f"{type(e).__name__}: {e}")[:200]}
    dump(DATA / "db.json", db)
    dump(DATA / "state.json", state)
    dump(DATA / "verify.json", vstore)
    dump(DATA / "notices.json", nstore)
    runs.append(run)
    dump(DATA / "runs.json", runs[-300:])
    print(json.dumps({k: v for k, v in run.items() if k != "sources"}, ensure_ascii=False), flush=True)
    for k, v in run["sources"].items():
        print(f"  {k}: {json.dumps({x: y for x, y in v.items() if x != 'trace'}, ensure_ascii=False)}", flush=True)
    _log(f"구간 저장 끝 +{time.time()-t0:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
