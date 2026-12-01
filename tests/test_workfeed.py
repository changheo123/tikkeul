# 작업 피드: 폼 주소, 태그, 미션, 경품, 최신 등록순
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from collector.enrich import enrich
from collector import workfeed as WF
from collector import worktags as W
from collector.sources import extra

SITE = "https://example.github.io/tikkeul/"


def ev(**kw):
    base = {"id": "t-1", "title": "커피 이벤트", "org": "주최", "kind": "댓글", "tags": [], "reasons": [], "needs": [], "steps": [],
            "prize": "스타벅스 아메리카노", "count": 10, "start": "2026-12-01", "end": "2026-12-10", "endTime": None,
            "announce": "2026-12-15", "url": "https://blog.example/notice", "src": "t", "status": "active",
            "firstSeen": "2026-12-01", "addedAt": "2026-12-01T09:00:00+09:00", "cand": True,
            "is_restricted": False, "needs_proof": False}
    base.update(kw)
    return enrich(base)


def test_direct_form_kept_apart_from_notice():
    e = ev(url="https://www.eventhouse.kr/site/event.php?no=1",
           form_url="https://docs.google.com/forms/d/e/FORMID/viewform?usp=sf_link",
           original_url="https://city.example/notice")
    url, kind, fid, notice = W.direct_entry(e)
    assert url == "https://docs.google.com/forms/d/e/FORMID/viewform"
    assert kind == "google_form" and fid == "google:FORMID"
    assert notice == "https://city.example/notice"
    # 주소 자체가 폼이고 목록 페이지가 따로 있으면 목록을 공지로 둔다
    listed = ev(url="https://form.naver.com/response/AbCdEf", listUrl="https://ddalkak.work/events/x")
    assert W.direct_entry(listed)[3] == "https://ddalkak.work/events/x"
    # 안내 페이지만 있으면 응모 주소를 만들지 않는다
    assert W.direct_entry(ev())[0] is None


def test_youtube_post_is_the_entry():
    e = ev(url="https://youtu.be/abcdefghijk?si=1")
    url, kind, fid, _ = W.direct_entry(e)
    assert url == "https://www.youtube.com/watch?v=abcdefghijk"
    assert kind == "youtube" and fid == "youtube:abcdefghijk"


def test_login_identity_region_ineligible():
    text = "네이버 로그인 후 참여. PASS 본인인증 필요. 참가비 없음이라고 적지 않았고 구매 후 응모."
    e = ev(tags=["로그인 필요"], needs=["네이버 로그인 후 참여", "PASS 본인인증"], is_restricted=True,
           restriction_reason="서울시 거주자만 참여")
    assert W.requires_login(e, W.blob(e))["required"] is True
    assert "naver" in W.requires_login(e, W.blob(e))["platforms"]
    ident = W.requires_identity(W.blob(e))
    assert ident["required"] is True and "pass" in ident["methods"]
    region = W.region_restriction(e)
    assert region["restricted"] is True and "서울시" in region["regions"]
    bad = W.ineligible(e, "커피를 구매한 고객 대상 이벤트", "2026-12-01")
    assert bad["blocked"] is True and "purchase" in bad["reasons"]
    assert W.ineligible(ev(status="ended"), "", "2026-12-01")["reasons"] == ["ended"]
    free = W.requires_login(ev(needs=["로그인 없이 참여"]), "로그인 없이 참여")
    assert free["required"] is False
    assert W.requires_identity("본인인증 없이 응모")["required"] is False


def test_mission_keyword_and_answer():
    e = ev(steps=["유튜브 구독", "댓글에 '티끌' 남기기", "정답은 서울"])
    m = W.mission(e, W.blob(e), "2026-12-01")
    actions = [s["action"] for s in m["steps"]]
    assert actions[0] == "subscribe" and actions[1] == "comment"
    assert m["steps"][1]["keyword"] == "티끌"
    assert any(s["answer"] == "서울" for s in m["steps"])
    assert m["deadline"] == "2026-12-10T23:59:59+09:00"
    assert m["announce_at"].startswith("2026-12-15")


def test_prize_categories_and_value():
    cat, sub, value, basis = W.prize_tag(ev(prize="GS25 5천원 모바일 상품권"))
    assert cat == "gifticon" and sub == "convenience" and value == 5000 and basis == "stated"
    cat, sub, value, basis = W.prize_tag(ev(prize="메가커피 아메리카노"))
    assert cat == "gifticon" and sub == "coffee" and value == 2000 and basis == "catalog"
    cat, sub, _, _ = W.prize_tag(ev(prize="네이버페이 1만원"))
    assert cat == "giftcard" and value_of(ev(prize="네이버페이 1만원")) == 10000
    cat, sub, _, _ = W.prize_tag(ev(prize="에어팟 프로", elec=["audio"]))
    assert cat == "electronics" and sub == "audio"
    cat, sub, _, _ = W.prize_tag(ev(prize="BHC 치킨 기프티콘"))
    assert cat == "gifticon" and sub == "chicken"


def value_of(e):
    return W.prize_tag(e)[2]


def test_feed_order_days_and_filters():
    events = {
        "new": {**_raw("new"), "addedAt": "2026-12-01T11:00:00+09:00", "firstSeen": "2026-12-01",
                "url": "https://www.youtube.com/watch?v=abcdefghijk", "prize": "스타벅스 아메리카노"},
        "old": {**_raw("old"), "addedAt": "2026-11-20T08:00:00+09:00", "firstSeen": "2026-11-20",
                "url": "https://form.naver.com/response/AbCdEf", "prize": "네이버페이 2만원"},
        "elec": {**_raw("elec"), "addedAt": "2026-11-28T08:00:00+09:00", "firstSeen": "2026-11-28",
                 "url": "https://docs.google.com/forms/d/e/FORMID/viewform", "prize": "에어팟", "elec": ["audio"]},
        "paid": {**_raw("paid"), "needs": ["구매 후 리뷰"], "prize": "치킨 기프티콘",
                 "url": "https://www.instagram.com/p/AbCdEfGhIjK/", "addedAt": "2026-12-01T08:00:00+09:00", "firstSeen": "2026-12-01"},
        "ended": {**_raw("ended"), "status": "ended", "end": "2026-11-01", "url": "https://city.example/old"},
    }
    out, stats = WF.build(events, SITE, "2026-12-01", "2026-12-01T12:00:00+09:00")
    ids = [r["id"] for r in out["feed/work.json"]["events"]]
    assert ids[0] == "new" and "ended" not in ids
    assert out["feed/work/days/2026-12-01.json"]["count"] == 2
    assert {r["id"] for r in out["feed/work/gifticon.json"]["events"]} == {"new"}  # paid는 빼고, 주소 있는 커피만
    assert [r["id"] for r in out["feed/work/giftcard.json"]["events"]] == ["old"]
    assert [r["id"] for r in out["feed/work/electronics.json"]["events"]] == ["elec"]
    assert out["feed/work/index.json"]["cursor"] == "2026-12-01T12:00:00+09:00"
    assert stats["category"]["gifticon"] >= 1
    json.dumps(out["feed/work/schema.json"])


def _raw(i):
    return {"id": i, "title": "이벤트 " + i, "org": "주최", "kind": "댓글", "tags": [], "reasons": [], "needs": [], "steps": ["댓글"],
            "prize": "경품", "count": 1, "start": "2026-12-01", "end": "2026-12-20", "url": "https://city.example/" + i,
            "src": "t", "status": "active", "firstSeen": "2026-12-01", "cand": True, "is_restricted": False}


def test_zzal_and_ddalkak_and_rss_parse():
    today = "2026-12-01"
    it = {"id": "evt-1", "title": "커피 댓글 이벤트", "organizer": "카페", "summary": "댓글 이벤트",
          "applicationPeriod": {"startDate": "2026-12-01", "endDate": "2026-12-09"},
          "entrySteps": ["계정 팔로우", "댓글에 '안녕'"], "prizes": [{"item": "아메리카노", "quantity": "5"}],
          "applyUrl": "https://www.instagram.com/p/AbCdEfGhIj/", "sourceUrl": "https://www.instagram.com/p/AbCdEfGhIj/",
          "sourcePlatform": "instagram", "announcementMethod": "DM"}
    ev, why = extra._zz_item(it, today)
    assert why is None and ev["url"].startswith("https://www.instagram.com/p/")
    assert ev["steps"][1].startswith("댓글") and ev["count"] == 5
    old, _ = extra._zz_item({**it, "applicationPeriod": {"endDate": "2026-11-01"}}, today)
    assert old is None

    page = {"links": ["https://form.naver.com/response/AbCdEf"], "text": "이름과 연락처를 입력"}
    item = {"id": "ok-1", "title": "설문 이벤트", "host": {"name": "옥천군"}, "page": "https://ddalkak.work/events/ok-1",
            "startsAt": "2026-12-01", "endsAt": "2026-12-08", "endsAtTime": "18:00",
            "prizes": [{"name": "커피 기프티콘", "winners": 3}],
            "requires": {"login": False, "identityVerification": True}}
    ev, why = extra._dk_from_cache(item, page, today)
    assert why is None and ev["form_url"].startswith("https://form.naver.com/response/")
    assert "본인인증 필요" in ev["needs"] and "로그인 없이 참여" in ev["needs"]

    rss, why = extra._rss_item("기프티콘 이벤트", "https://news.example/1",
                               '<a href="https://docs.google.com/forms/d/e/FORMID/viewform">폼</a>', "sample")
    assert why is None and "FORMID" in rss["form_url"]
    assert extra._rss_item("기사", "https://news.example/2", "본문만 있는 기사", "sample")[0] is None
