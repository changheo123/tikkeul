# DB(data/db.json) → 사이트(_site/). 검증에 실패하면 0이 아닌 코드로 끝나 배포가 멈추고 기존 사이트가 유지된다
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from collector.common import now_kst
from collector import agentfeed, cleanup, feed, notices, workfeed, worktags
from collector.enrich import enrich

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "_site"

# 출처 현황 표: (키, 이름, DB의 src 코드들, 방식 설명)
SOURCE_ROWS = [
    ("ledger", "사람 확인 장부", ["ledger"], "1단계에서 사람이 공식 원문과 대조해 승인한 이벤트"),
    ("korissue", "경품 이벤트 모음(korissue)", ["ki"], "오늘·내일 마감 이벤트와 주최 원문 응모 링크(인스타그램·블로그·구글폼 등)"),
    ("eventhouse", "경품 이벤트 모음(이벤트하우스)", ["eh"], "플랫폼별 진행 이벤트 목록. 원문은 로그인 전용이라 쓰지 않고, 폼 이동 주소의 네이버폼·구글폼만 저장"),
    ("korissue_orgs", "korissue 주최사별 진행 이벤트", ["ki"], "목록에 나온 주최사의 진행 이벤트와 원본 응모 링크(인스타그램·폼 등)를 일찍 확보"),
    ("eventhouse_search", "이벤트하우스 상세 검색(전자기기·X·카페)", ["eh"], "경품 분류·키워드 검색으로 진행 중 이벤트 탐색. 위 이벤트하우스와 같은 글은 하나로 합침"),
    ("yuvent", "크리에이터 이벤트(유벤트)", ["yv"], "유튜브 영상 주소가 바로 열리는 진행 중 이벤트. 설명의 폼 링크도 저장"),
    ("gonggongevent", "공공이벤트 블로그", ["gg"], "공공기관 이벤트 글. 네이버폼·유튜브·공식 글 주소가 바로 열림"),
    ("zzalzzal", "경품 게시물 모음(짤짤보드)", ["zz"], "공개 API /api/events. 인스타·구글폼·네이버폼은 그대로 받고, X는 status 글이면서 리트윗·팔로우·인용일 때만"),
    ("ddalkak", "설문·폼 이벤트(딸깍)", ["dk"], "공개 목록과 이벤트 페이지에서 네이버폼·구글폼 주소를 읽음"),
    ("rss_feeds", "공개 RSS", ["rs"], "config/sources.json에 적힌 RSS·Atom. 글에 폼·게시물 주소가 있을 때만"),
    ("events_kr", "경품 이벤트 모음(events.kr)", ["ek"], "목록·상세 공개 페이지(robots.txt 허용)"),
    ("contestkorea", "콘테스트코리아 기업주최 이벤트", ["ck"], "진행 중 이벤트 게시판. 주최사 공고와 참여 링크를 구분해 읽음"),
    ("wevity", "위비티 이벤트", ["wv"], "이벤트 게시판(글 수가 적음)"),
    (None, "올콘(all-con.co.kr)", [], "약관이 사전 승낙 없는 정보의 복제·유통을 금지해 수집 안 함"),
    (None, "씽굿(thinkcontest.com)", [], "이벤트 게시판이 없는 공모전 전용 사이트라 수집 안 함"),
    ("danawa", "다나와 이벤트", ["dn"], "다나와 자체 무료 이벤트 목록(퀴즈·체험단 등, 다나와 로그인 필요)"),
    ("sbs", "SBS 방송 이벤트", ["sb"], "SBS 공식 이벤트 목록(투표·방청·시청 이벤트)"),
    ("reviewnote", "무료 체험단(리뷰노트)", ["rn"], "체험단 모집 목록. 구매·페이백형은 유료로 보고 제외"),
    ("mrblog", "무료 체험단(미블)", ["mb"], "체험단 모집 목록. 선결제·페이백형은 유료로 보고 제외"),
    (None, "무료 체험단(강남맛집)", [], "수집기는 있으나 해외 서버(GitHub) 접속이 막혀 시간 초과 → 우회하지 않고 끔"),
    ("busan", "부산시 이벤트 통합안내", ["bs"], "공식 이벤트 게시판 목록"),
    ("mohw", "보건복지부 국민참여이벤트", ["mo"], "산하기관 이벤트 모음 게시판"),
    ("touredu", "한국관광공사 관광e배움터", ["te"], "진행 중 이벤트 게시판"),
    ("youtube", "유튜브 영상 설명란", ["yt"], "YouTube Data API(무료 키 필요)"),
    ("naver", "네이버 블로그·카페", ["nv"], "네이버 검색 API(무료 키 필요). 블로그 RSS는 robots.txt가 막아 쓰지 않음"),
    ("telegram", "텔레그램 공개 채널", ["tg"], "공개 채널 웹 미리보기(t.me/s). 수집할 채널 목록 필요"),
    (None, "슈퍼투데이(suto.co.kr)", [], "이용규칙이 외부 서비스로의 반복 전재와 자동 수집을 금지하고 robots.txt가 데이터 수집 봇을 막아 수집 안 함(허락을 받으면 연동 가능)"),
    (None, "인스타그램", [], "공개 게시물 검색을 허용하는 공식 API가 없어 수집 안 함. 다른 출처에서 찾은 인스타 이벤트는 표시"),
    (None, "X(트위터)", [], "검색 API가 유료라 무료 운영 원칙상 수집 안 함"),
    (None, "쿠팡·쇼핑몰", [], "공개 이벤트 목록 API가 없고 약관상 자동 수집이 제한돼 수집 안 함"),
    (None, "라디오·방송사", [], "방송사 이벤트 게시판이 로그인·스크립트 방식이라 아직 수집기 없음"),
]


def site_url():
    """사이트 대표 주소. 저장소 이름이 바뀌어도 Actions가 알려 주는 저장소 이름을 따라간다."""
    owner, name = os.environ.get("GITHUB_REPOSITORY", "changheo123/tikkeul").split("/", 1)
    return f"https://{owner}.github.io/{name}/"


def source_meta(state, runs):
    last_run = runs[-1]["sources"] if runs else {}
    out = []
    for key, label, match, how in SOURCE_ROWS:
        if key is None:
            st = "no"
        elif key == "ledger":
            st = "ledger"
        else:
            r = last_run.get(key, {}).get("status")
            if r in (None, "wait"):  # 이번 실행 차례가 아니었으면 지난 결과로 판단
                r = "ok" if state.get("lastOk", {}).get(key) and not state.get("fails", {}).get(key) else ("unconfigured" if key in ("youtube", "naver", "telegram") and not state.get("lastOk", {}).get(key) else "error")
            st = {"ok": "on", "unconfigured": "off", "off": "off"}.get(r, "err")
        out.append({"key": key, "label": label, "match": match, "how": how, "st": st,
                    "last": state.get("lastOk", {}).get(key) if key else None})
    return out


def main():
    db = json.loads((ROOT / "data" / "db.json").read_text(encoding="utf-8"))
    state = json.loads((ROOT / "data" / "state.json").read_text(encoding="utf-8"))
    runs = json.loads((ROOT / "data" / "runs.json").read_text(encoding="utf-8"))
    via = {}
    for aid, oid in state.get("alias", {}).items():
        via.setdefault(oid, set()).add(aid.split("-")[0])

    events = []
    for e in db["events"].values():
        if e.get("status") not in ("active", "ended"):
            continue  # 반려(rejected)·링크 끊김(removed)은 싣지 않는다
        x = enrich(e)
        x["via"] = sorted(via.get(e["id"], []))
        for k in ("srcUrls", "linkFail", "platHint", "rawText", "formLinks", "pageFlags", "formPending", "formChecked", "formScanV", "prizeChecked", "truncChecked", "prizeFrom", "linkChecked", "lastSeen", "linkStatus"):
            x.pop(k, None)
        x["isAuto"] = bool(e.get("cand"))
        events.append(x)
    # 마감 가까운 순(없으면 맨 뒤) → 제목
    events.sort(key=lambda x: (x.get("end") or "9999", x["title"]))

    now = now_kst()
    today = now.date().isoformat()
    # 종료는 status 기준(마감일 미상이라도 이미 종료된 건 진행 중으로 세지 않는다)
    live = [x for x in events if x.get("status") != "ended" and (not x.get("end") or x["end"] >= today)]
    meta = {
        "built": now.strftime("%Y-%m-%d %H:%M"), "date": today,
        # 상단 안내의 건수는 기본 화면 기준(참여 제한 이벤트 제외)
        "approved": sum(1 for x in live if not x.get("cand") and x.get("is_restricted") is not True),
        "candidates": sum(1 for x in live if x.get("cand") and x.get("is_restricted") is not True),
        "shown": len(live), "ended": 0,
        "withForm": sum(1 for x in live if x.get("form_url")),
        "withEntry": sum(1 for x in live if x.get("entry_url") or x.get("candidate_url")),
        "grades": {g: sum(1 for x in live if x.get("verification_grade") == g) for g in "ABC"},
        "restricted": sum(1 for x in live if x.get("is_restricted") is True),
        "restrictReview": sum(1 for x in live if x.get("restriction_note")),
        "elec": sum(1 for x in live if x.get("elec")),
        "needsProof": sum(1 for x in live if x.get("needs_proof")),
        "sources": source_meta(state, runs),
        "lastRun": runs[-1]["at"] if runs else None,
    }
    # 출처별 진행 중 건수(화면에 일부만 싣더라도 정확하도록 여기서 계산)
    for s in meta["sources"]:
        s["count"] = sum(1 for x in live if x["src"] in s["match"] or set(x["via"]) & set(s["match"]))
    # 첫 화면에는 기본 노출 이벤트만 싣고, 나머지는 필요할 때 불러온다
    live_ids = {x["id"] for x in live}
    # 메인 피드(events.json)는 진행 중만. 종료는 archive.json. 첫 화면에는 검증에 쓰는 값만 싣는다
    slim = lambda x: {k: v for k, v in x.items() if (v is not None or k == "tb") and k not in ("listUrl", "isAuto", "excluded", "verification_evidence_url", "verification_status", "verified_at", "last_checked_at", "link_evidence", "destination_checked", "addedAt")}
    main = [slim(x) for x in live if x.get("is_restricted") is not True and x.get("grade") != "X"]
    main_ids = {x["id"] for x in main}
    extra = [slim(x) for x in live if x["id"] not in main_ids]
    # 종료 목록은 카테고리 구분과 목록 표시에 쓰는 값만
    ENDED_KEYS = ("id", "title", "org", "end", "url", "status", "grade", "kind", "plats", "pub", "elec", "card", "pcats", "pmain", "prize", "original_url")
    ended = [{k: x.get(k) for k in ENDED_KEYS} for x in events if x["id"] not in live_ids]
    assert len(main) + len(extra) + len(ended) == len(events), "분리 파일 건수 불일치"
    eligible = [e for e in db["events"].values() if e.get("status") == "active" and e.get("is_restricted") is not True and e.get("grade") != "X" and (not e.get("end") or e["end"] >= today)]
    assert main or not eligible, "진행 중 데이터가 있는데 첫 화면 목록이 비어 있습니다"
    # 보관 파일로 옮긴 최근 60일 종료 이벤트도 종료·저장 목록에 싣는다(예전에 저장한 기록이 그대로 보이도록)
    since = (now_kst().date() - dt.timedelta(days=60)).isoformat()
    seen_ids = {x["id"] for x in ended} | live_ids
    for e in cleanup.load_archive(ROOT / "data" / "archive", since):
        if e["id"] not in seen_ids:
            x = enrich(e)
            ended.append({k: x.get(k) for k in ENDED_KEYS})
    ended.sort(key=lambda x: x.get("end") or "", reverse=True)
    meta["mainCount"], meta["extraCount"], meta["ended"] = len(main), len(extra), len(ended)

    # 검증 1: DB의 진행 중·종료 건수와 사이트 데이터 건수가 같아야 한다
    n_db = sum(1 for e in db["events"].values() if e.get("status") in ("active", "ended"))
    assert len(events) == n_db, f"건수 불일치 {len(events)} != {n_db}"
    # 검증 2: 원문 링크가 없는 이벤트는 싣지 않는다
    bad = [x["id"] for x in events if not str(x.get("url", "")).startswith("http")]
    assert not bad, f"원문 링크 없음: {bad[:5]}"

    tpl = (ROOT / "web" / "template.html").read_text(encoding="utf-8")
    assert tpl.count("/*__DATA__*/") == 1
    data_js = json.dumps({"meta": meta, "events": main}, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    tpl = tpl.replace("__SITE_URL__", site_url())  # 공유 정보·구조화 데이터의 주소(데이터 삽입 전에 바꾼다)
    page = tpl.replace("/*__DATA__*/", data_js)

    tmp = ROOT / "_site.tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    (tmp / "data").mkdir(parents=True)
    # GitHub Pages는 문서 뼈대가 필요하다(Artifact는 자동으로 감싸 주지만 일반 호스팅은 아님)
    html = ('<!doctype html>\n<html lang="ko"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
            f'<link rel="canonical" href="{site_url()}">\n'
            '<link rel="icon" type="image/png" href="assets/icon-192.png">\n'
            '<link rel="apple-touch-icon" href="assets/apple-touch-icon.png">\n'
            '<link rel="manifest" href="assets/site.webmanifest">\n'
            '<link rel="alternate" type="application/json" title="AI용 최적 피드" href="feed/work/practical.json">\n'
            '<link rel="alternate" type="application/json" title="이벤트 피드(JSON)" href="feed/events.json">\n'
            '<link rel="alternate" type="application/json" title="작업 피드(JSON)" href="feed/work.json">\n'
            '<link rel="alternate" type="application/atom+xml" title="새 이벤트(Atom)" href="feed/atom.xml">\n'
            f'{page.split("<header", 1)[0]}</head>\n<body>\n<header{page.split("<header", 1)[1]}\n</body></html>\n')
    assert "AI용 최적 피드: " in html and "feed/work/practical.json" in html, "첫 화면에 AI 피드 안내가 없다"
    assert '<link rel="alternate" type="application/json" title="AI용 최적 피드" href="feed/work/practical.json">' in html
    (tmp / "index.html").write_text(html, encoding="utf-8")
    current = [x for x in events if x["id"] in live_ids]
    # 기계용 피드: 진행 중 전체(기본 목록 밖의 제한 이벤트도 표시값과 함께). 스키마를 같이 공개한다
    fd = feed.build(live, meta, site_url(), today, now.isoformat(timespec="seconds"))
    assert fd["count"] == len(live) and all(x["notice_url"].startswith("http") for x in fd["events"]), "피드 검증 실패"
    assert all((x["entry"]["url"] is None) == (x["entry"]["grade"] not in ("A", "B")) for x in fd["events"]), "피드 응모 주소 규칙 위반"
    (tmp_feed := json.dumps(fd, ensure_ascii=False, separators=(",", ":")))
    (tmp / "data" / "events.json").write_text(json.dumps({"meta": meta, "events": current}, ensure_ascii=False, indent=1), encoding="utf-8")
    (tmp / "data" / "feed.json").write_text(tmp_feed, encoding="utf-8")
    (tmp / "data" / "feed.schema.json").write_text(json.dumps(feed.SCHEMA, ensure_ascii=False, indent=1), encoding="utf-8")
    # 에이전트 피드(feed/): 진행 중 전체·일자별 신규·Atom·스키마·문서. 화면 HTML을 읽지 않고 쓰도록 한다
    aliases = {}
    for aid, oid in state.get("alias", {}).items():
        aliases.setdefault(oid, set()).add(aid)
    raw = {i: e.get("rawText") for i, e in db["events"].items() if e.get("rawText")}
    nstore = notices.load(ROOT / "data" / "notices.json")  # 원문 공지에서 저장한 응모 조건 문장
    af = agentfeed.build(events, raw, aliases, site_url(), today, now.isoformat(timespec="seconds"), nstore)
    assert af["feed/events.json"]["count"] == len(live), "에이전트 피드 건수 불일치"
    assert af["feed/active-lite.json"]["count"] == len(live), "경량 피드 건수 불일치"
    assert all(r["auto_ok"] is True for r in af["feed/auto.json"]["events"]), "auto.json에 auto_ok=true가 아닌 이벤트"
    for r in af["feed/events.json"]["events"]:
        assert r["notice_url"].startswith("http") and r["entry_methods"] and r["announce_methods"], f"에이전트 피드 필수값 누락: {r['id']}"
        assert set(r["entry_methods"]) <= set(agentfeed.ENTRY_METHODS) and set(r["announce_methods"]) <= set(agentfeed.ANNOUNCE_METHODS), r["id"]
        assert (r["entry_url"] is None) == (r["entry"]["grade"] not in ("A", "B")), f"에이전트 피드 응모 주소 규칙 위반: {r['id']}"
    (tmp / "feed" / "new").mkdir(parents=True)
    for rel, body in af.items():
        (tmp / rel).write_text(body if isinstance(body, str) else json.dumps(body, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    shutil.copy(ROOT / "web" / "feed" / "README.md", tmp / "feed" / "README.md")
    # 피클용 작업 피드: 최신 등록순, 폼·게시물 주소, 태그, 경품 필터. 화면 데이터와 별개로 DB에서 만든다.
    state_links = (state.get("shortlinks") or {})

    def _resolved(url):
        """단축 주소를 따라간 결과. 폼이거나, 도착지가 게시물일 때만. 그 외는 추측하지 않는다."""
        hit = state_links.get(url) or state_links.get((url or "").split("?")[0])
        if not isinstance(hit, dict) or hit.get("status") == "error":
            return None
        if hit.get("status") == "form" and hit.get("final"):
            return hit["final"]
        dest = hit.get("to") or ""
        if worktags.canonical_form(dest) or worktags.canonical_post(dest)[0]:
            return dest
        return None

    wf, wf_stats = workfeed.build(db["events"], site_url(), today, now.isoformat(timespec="seconds"), nstore, resolve=_resolved, now=now)
    assert wf["feed/work.json"]["count"] == len([e for e in db["events"].values() if workfeed.listed(e, today, now)]), "작업 피드 건수 불일치"
    assert wf["feed/work/practical.json"].get("shape") == "compact", "practical.json은 짧은 항목이어야 한다"
    assert wf["feed/work/practical_nationwide.json"].get("shape") == "compact", "practical_nationwide.json은 짧은 항목이어야 한다"
    assert wf["feed/work/index.json"]["cursor"].endswith("+09:00"), "작업 피드 cursor는 한국 시각이어야 한다"
    assert "site_account" in wf["feed/work/index.json"]["counts"], "작업 피드 집계에 사이트 가입이 없다"
    assert "points" in wf["feed/work/index.json"]["counts"]["practical"]["by_category"]
    assert "by_entry_kind" in wf["feed/work/practical.json"] and "needs_naver" in wf["feed/work/practical.json"]["events"][0]
    practical_bytes = len(json.dumps(wf["feed/work/practical.json"], ensure_ascii=False, separators=(",", ":")).encode())
    assert practical_bytes < 1_000_000, f"practical.json이 1MB를 넘는다: {practical_bytes}"
    for rel, body in wf.items():
        path = tmp / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body if isinstance(body, str) else json.dumps(body, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    (tmp / "feed" / "work").mkdir(parents=True, exist_ok=True)
    shutil.copy(ROOT / "web" / "feed" / "work" / "README.md", tmp / "feed" / "work" / "README.md")
    meta["work"] = {k: wf_stats[k] for k in ("active", "with_entry_url", "practical", "category", "ineligible") if k in wf_stats}
    llms = (ROOT / "web" / "llms.txt").read_text(encoding="utf-8").replace("__SITE_URL__", site_url())
    assert llms.startswith("AI용 최적 피드: "), "llms.txt는 AI 피드 주소로 시작해야 한다"
    (tmp / "llms.txt").write_text(llms, encoding="utf-8")
    (tmp / "data" / "extra.json").write_text(json.dumps({"events": extra}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    archive = json.dumps({"events": ended}, ensure_ascii=False, separators=(",", ":"))
    # 같은 사이트(_site/data)에 둔다. 새 화면은 archive.json, 기존 주소 data/ended.json 도 그대로 연다
    (tmp / "data" / "archive.json").write_text(archive, encoding="utf-8")
    (tmp / "data" / "ended.json").write_text(archive, encoding="utf-8")
    status = [{k: v for k, v in r.items() if k != "sources"} | {"sources": {s: {a: b for a, b in v.items() if a != "trace"} for s, v in r["sources"].items()}} for r in runs[-100:]]
    (tmp / "data" / "status.json").write_text(json.dumps(status, ensure_ascii=False, indent=1), encoding="utf-8")
    (tmp / ".nojekyll").write_text("")
    shutil.copytree(ROOT / "web" / "assets", tmp / "assets")  # 파비콘·앱 아이콘·공유 이미지

    # 검증 3: 페이지 스크립트 문법(node가 있으면)
    script = html.rsplit("<script>", 1)[1].rsplit("</script>", 1)[0]
    (tmp / "check.js").write_text(script, encoding="utf-8")
    if shutil.which("node"):
        r = subprocess.run(["node", "--check", str(tmp / "check.js")], capture_output=True, text=True)
        assert r.returncode == 0, "스크립트 문법 오류: " + r.stderr[-500:]
    (tmp / "check.js").unlink()

    # 검증을 모두 통과한 뒤에만 결과 폴더에 덮어쓴다(폴더가 사용 중이어도 되도록 내용 복사)
    shutil.copytree(tmp, OUT, dirs_exist_ok=True)
    shutil.rmtree(tmp, ignore_errors=True)
    print(json.dumps({k: v for k, v in meta.items() if k != "sources"}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
