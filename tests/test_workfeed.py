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
    assert region["restricted"] is True and "서울특별시" in region["regions"]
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
    assert cat == "points" and value_of(ev(prize="네이버페이 1만원")) == 10000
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
    assert [r["id"] for r in out["feed/work/points.json"]["events"]] == ["old"]
    assert [r["id"] for r in out["feed/work/electronics.json"]["events"]] == ["elec"]
    assert out["feed/work/index.json"]["cursor"] == "2026-12-01T12:00:00+09:00"
    assert stats["category"]["gifticon"] >= 1
    json.dumps(out["feed/work/schema.json"])


def _raw(i):
    return {"id": i, "title": "이벤트 " + i, "org": "주최", "kind": "댓글", "tags": [], "reasons": [], "needs": [], "steps": ["댓글"],
            "prize": "경품", "count": 1, "start": "2026-12-01", "end": "2026-12-20", "url": "https://city.example/" + i,
            "src": "t", "status": "active", "firstSeen": "2026-12-01", "cand": True, "is_restricted": False}


def test_youtube_query_order_and_blog_ids():
    url, kind, fid, _ = W.direct_entry(ev(url="https://www.youtube.com/watch?si=abc&v=puGIoK3RWOw&feature=youtu.be"))
    assert url == "https://www.youtube.com/watch?v=puGIoK3RWOw" and fid == "youtube:puGIoK3RWOw"
    blog = ev(url="https://blog.naver.com/PostView.naver?blogId=City&logNo=224010")
    assert W.direct_entry(blog)[2] == "naverblog:city:224010"
    # 서로 다른 폼이 둘이면 추측하지 않는다
    two = ev(rawText="https://form.naver.com/response/AAA https://docs.google.com/forms/d/e/BBB/viewform")
    assert W.direct_entry(two)[0] is None
    # 단축 주소는 풀어 준 결과가 폼일 때만
    short = ev(url="https://forms.gle/AbCdEf")
    assert W.direct_entry(short)[0] is None
    got = W.direct_entry(short, resolve=lambda u: "https://docs.google.com/forms/d/e/REAL/viewform")
    assert got[0] == "https://docs.google.com/forms/d/e/REAL/viewform" and got[2] == "google:REAL"
    # 글 주소가 단축이고, 따라간 곳이 게시물이면 그 게시물을 쓴다. 도착지가 둘이면 비운다.
    buly = ev(url="https://buly.kr/AlnjaHB")
    assert W.direct_entry(buly)[0] is None
    post = W.direct_entry(buly, resolve=lambda u: "https://www.youtube.com/watch?v=abcdefghijk")
    assert post[0] == "https://www.youtube.com/watch?v=abcdefghijk" and post[1] == "youtube"
    assert W.direct_entry(buly, resolve=lambda u: "https://example.com/not-a-form")[0] is None


def test_login_inferred_by_platform_and_stated_wins():
    naver = ev(url="https://form.naver.com/response/AbCdEf")
    assert W.requires_login(naver, "")["required"] is True
    assert W.requires_login(naver, "")["platforms"] == ["naver"]
    assert W.requires_login(naver, "")["basis"] == "inferred"
    g = ev(url="https://docs.google.com/forms/d/e/FORMID/viewform")
    assert W.requires_login(g, "이름과 이메일")["required"] is False
    assert W.requires_login(g, "인증샷을 구글폼에 업로드")["required"] is True
    yt = ev(url="https://www.youtube.com/watch?v=abcdefghijk", kind="댓글")
    assert W.requires_login(yt, "")["platforms"] == ["youtube"]
    ig = ev(url="https://www.instagram.com/reel/AbCdEfGhIj/", platHint="insta")
    assert W.requires_login(ig, "")["platforms"] == ["instagram"]
    # 글에 '없이'가 있으면 추론보다 우선
    free = ev(url="https://form.naver.com/response/AbCdEf", needs=["로그인 없이 참여"])
    assert W.requires_login(free, "로그인 없이 참여")["required"] is False
    assert W.requires_login(free, "로그인 없이 참여")["basis"] == "stated"
    assert W.requires_identity("", "youtube")["required"] is False
    assert W.requires_identity("", "youtube")["basis"] == "inferred"
    assert W.requires_identity("휴대폰 본인인증 후 응모", "google")["required"] is True
    assert W.requires_identity("", "naver")["required"] is None


def test_visit_is_not_region_restriction():
    visit = ev(is_restricted=True, restriction_reason="현장 방문 필요: 지역 매장 방문·포장 체험단",
               title="[경북/경산시] 순대국 체험단", tags=["방문 필요"])
    region = W.region_restriction(visit, W.blob(visit))
    assert region["restricted"] is False
    assert W.requires_visit(visit)["required"] is True
    home = ev(title="[재택] 텀블러 체험단", is_restricted=False)
    assert W.requires_visit(home)["required"] is False
    assert W.requires_visit(home)["basis"] == "stated"


def test_prize_misses_and_experience_meals():
    cat, sub, value, basis = W.prize_tag(ev(prize="올리브영 1만원 권 (10명)"))
    assert cat == "giftcard" and value == 10000 and basis == "stated"
    cat, _, value, basis = W.prize_tag(ev(prize="배달의 민족 5,000원 쿠폰"))
    assert cat == "giftcard" and value == 5000
    cat, sub, _, _ = W.prize_tag(ev(prize="KOICA 여권케이스 3명", prizeAll=["KOICA 여권케이스 3명", "GS25 1000원권 50명"]))
    assert cat == "goods"
    cat, sub, _, _ = W.prize_tag(ev(prize="안내 페이지 확인 필요", prizeAll=["안내 페이지 확인 필요", "GS25 1000원권 50명"]))
    assert cat == "gifticon" and sub == "convenience"
    cat, _, _, _ = W.prize_tag(ev(prize="3만원 식사권 (체험 제공)"))
    assert cat == "other"
    cat, sub, value, basis = W.prize_tag(ev(prize="", title="서버최초 도전 기프티콘이벤트"))
    assert cat == "gifticon" and sub == "other"
    assert W.prize_tag(ev(prize="풀무원 김치냉장고 148L"))[0] == "electronics"
    assert W.prize_tag(ev(prize="사운독 경품·지니뮤직 이용권"))[0] == "giftcard"
    assert W.prize_tag(ev(prize="헬스장 1개월 이용권"))[0] == "other"
    assert W.prize_tag(ev(prize="withsome 스타 스트로베리 에어팟/버즈 케이스"))[0] == "other"
    assert W.prize_tag(ev(prize="4K 드론으로 찍은 영상, 창원사랑상품권 이벤트"))[0] == "giftcard"
    assert W.prize_tag(ev(prize="카카오페이 5천 포인트"))[0] == "points"
    assert W.prize_tag(ev(prize="토스 포인트 3,000원"))[0] == "points"
    assert W.prize_tag(ev(prize="백산수 앱 마일리지 10,000점"))[0] == "points"
    assert W.prize_tag(ev(prize="상금 50만 원"))[0] == "points"
    assert W.prize_tag(ev(prize="적립금 5,000원"))[0] == "points"
    assert W.prize_tag(ev(prize="무신사 스토어 5만원 할인쿠폰"))[0] == "other"
    assert W.prize_tag(ev(prize="공식몰 10% 추가 할인 쿠폰"))[0] == "other"
    assert W.prize_tag(ev(prize="영화 예매 응모권 1매"))[0] == "other"
    assert W.prize_tag(ev(prize="극장 예매권 2매"))[0] == "other"
    assert W.prize_tag(ev(prize="포몽드 극세사 침구 체험단"))[0] == "other"
    assert W.prize_tag(ev(prize="따옴 유기농 사과 1박스"))[0] == "food"
    assert W.prize_tag(ev(prize="한우 세트 1kg"))[0] == "food"
    assert W.prize_tag(ev(prize="썸머홀릭 울트라 스포츠 선크림"))[0] == "beauty"
    assert W.prize_tag(ev(prize="텀블러"))[0] == "household"
    assert W.prize_tag(ev(prize="기념 키링"))[0] == "goods"
    assert W.prize_tag(ev(prize="소정의 선물"))[0] == "other"
    assert W.prize_tag(ev(prize="이니스프리 X 다마고치 콜라보 에디션"))[0] == "other"
    assert W.prize_tag(ev(prize="캐시부쌤 구독자 이벤트"))[0] == "other"
    assert W.prize_tag(ev(prize="우주덕후라면 천체사진 공모전"))[0] == "other"
    assert W.prize_tag(ev(prize="CGV 관람권 2매"))[0] == "other"
    assert W.prize_tag(ev(prize="CGV 관람권 2매 + CGV 팝콘 콤보"))[0] == "gifticon"
    assert W.prize_tag(ev(prize="CGV 2인 예매권 · 배달의민족 1만 원권 · 투썸플레이스 아박"))[0] == "gifticon"
    assert W.prize_tag(ev(prize="리얼콜라겐 스틱 파운데이션"))[0] == "beauty"
    assert W.prize_tag(ev(prize="김치 비법 채칼 무료나눔"))[0] == "household"
    assert W.prize_tag(ev(prize="떡볶이 미니어처"))[0] == "goods"
    assert W.prize_tag(ev(prize="KBO 골든글러브 시상식 입장권 1매"))[0] == "other"
    assert W.prize_tag(ev(prize="레디홈 폴리글러브 200매"))[0] == "household"


def test_deadline_clock_and_compact_practical():
    from collector.common import deadline_passed
    import datetime as dt
    kst = dt.timezone(dt.timedelta(hours=9))
    noon = dt.datetime(2026, 12, 1, 12, 0, tzinfo=kst)
    assert deadline_passed("2026-12-01", "09:00", dt.date(2026, 12, 1), noon) is True
    assert deadline_passed("2026-12-01", None, dt.date(2026, 12, 1), noon) is False
    e = ev(end="2026-12-01", endTime="6:00")
    assert W.mission(e, "", "2026-12-01")["deadline"] == "2026-12-01T06:00:00+09:00"
    e = ev(end="2026-12-01", endTime="24:00")
    assert W.mission(e, "", "2026-12-01")["deadline"] == "2026-12-01T23:59:59+09:00"
    events = {
        "soon": {**_raw("soon"), "end": "2026-12-02", "endTime": "09:00", "prize": "스타벅스 아메리카노",
                 "url": "https://docs.google.com/forms/d/e/AAA/viewform", "addedAt": "2026-12-01T01:00:00+09:00"},
        "rich": {**_raw("rich"), "end": "2026-12-02", "prize": "네이버페이 5만원",
                 "url": "https://form.naver.com/response/BBB", "addedAt": "2026-12-01T02:00:00+09:00"},
        "later": {**_raw("later"), "end": "2026-12-20", "prize": "메가커피 아메리카노",
                  "url": "https://www.youtube.com/watch?v=abcdefghijk", "addedAt": "2026-12-01T03:00:00+09:00"},
        "visit": {**_raw("visit"), "prize": "스타벅스 아메리카노", "url": "https://www.instagram.com/p/AbCdEfGhIjK/",
                  "is_restricted": True, "restriction_reason": "현장 방문 필요: 매장", "tags": ["방문 필요"]},
        "gone": {**_raw("gone"), "end": "2026-12-01", "endTime": "09:00", "status": "active",
                 "url": "https://form.naver.com/response/CCC", "prize": "편의점 상품권"},
    }
    now = __import__("datetime").datetime(2026, 12, 1, 12, 0, tzinfo=__import__("datetime").timezone(__import__("datetime").timedelta(hours=9)))
    out, stats = WF.build(events, SITE, "2026-12-01", "2026-12-01T12:00:00+09:00", now=now)
    ids = [r["id"] for r in out["feed/work/practical.json"]["events"]]
    assert ids == ["soon", "rich", "later"]  # 마감 빠른 순, 같은 날이면 금액 큰 순. 방문·지난 시각은 제외
    row = out["feed/work/practical.json"]["events"][0]
    assert set(row) <= {"id", "title", "entry_url", "entry_kind", "needs_naver", "form_id", "notice_url", "deadline",
                        "deadline_time_known", "prize", "requires_login", "site_account",
                        "requires_identity_verification", "region", "region_restriction", "requires_visit", "mission"}
    assert row["entry_kind"] == "google_form" and row["needs_naver"] is False
    assert out["feed/work/practical.json"]["events"][1]["needs_naver"] is True
    assert out["feed/work/practical.json"]["by_entry_kind"]["google_form"] == 1
    assert out["feed/work/practical.json"]["by_entry_kind"]["naver_form"] == 1
    assert out["feed/work/practical_nationwide.json"]["by_entry_kind"]["youtube"] == 1
    assert {"site_account", "region"} <= set(row)
    assert "sources" not in row and row["requires_login"]["basis"] == "inferred"
    assert out["feed/work/practical_nationwide.json"]["count"] == len(ids)
    assert out["feed/work/index.json"]["counts"]["practical"]["site_account"]["false"] == len(ids)
    assert "gone" not in [r["id"] for r in out["feed/work.json"]["events"]]
    changed = {r["id"]: r["status"] for r in out["feed/work/changed/2026-12-01.json"]["events"]}
    assert changed.get("gone") == "ended"
    assert out["feed/work/index.json"]["cursor_date"] == "2026-12-01"
    assert stats["region"]["true"] == 0


def test_needs_naver_on_google_form_blog_and_step():
    import datetime as dt
    events = {
        "form": {**_raw("form"), "prize": "스타벅스 아메리카노",
                 "url": "https://docs.google.com/forms/d/e/AAA/viewform",
                 "title": "네이버 로그인 후 구글폼 제출", "needs": ["네이버 로그인 후 참여"]},
        "blog": {**_raw("blog"), "prize": "스타벅스 아메리카노",
                 "url": "https://blog.naver.com/brand/224010"},
        "step": {**_raw("step"), "prize": "스타벅스 아메리카노",
                 "url": "https://docs.google.com/forms/d/e/BBB/viewform",
                 "steps": ["네이버 이웃 추가"]},
        "yt": {**_raw("yt"), "prize": "메가커피 아메리카노",
               "url": "https://www.youtube.com/watch?v=abcdefghijk"},
    }
    now = dt.datetime(2026, 12, 1, 12, 0, tzinfo=dt.timezone(dt.timedelta(hours=9)))
    out, _ = WF.build(events, SITE, "2026-12-01", "2026-12-01T12:00:00+09:00", now=now)
    by_id = {r["id"]: r for r in out["feed/work/practical.json"]["events"]}
    assert by_id["form"]["entry_kind"] == "google_form" and by_id["form"]["needs_naver"] is True
    assert "naver" in by_id["form"]["requires_login"]["platforms"]
    assert by_id["blog"]["entry_kind"] == "blog" and by_id["blog"]["needs_naver"] is True
    assert by_id["step"]["entry_kind"] == "google_form" and by_id["step"]["needs_naver"] is True
    assert by_id["step"]["requires_login"]["platforms"] == []
    assert by_id["yt"]["entry_kind"] == "youtube" and by_id["yt"]["needs_naver"] is False
    kinds = out["feed/work/practical.json"]["by_entry_kind"]
    assert kinds["google_form"] == 2 and kinds["blog"] == 1 and kinds["youtube"] == 1 and kinds["naver_form"] == 0
    assert out["feed/work/practical_nationwide.json"]["by_entry_kind"] == kinds
    assert out["feed/work/index.json"]["schema_version"] == "1.4"
    assert out["feed/work/index.json"]["counts"]["practical"]["needs_naver"] == 3


def test_same_post_keeps_earlier_id():
    from collector.cleanup import dedupe_forms, post_key
    assert post_key("https://www.youtube.com/watch?si=1&v=abcdefghijk") == "youtube:abcdefghijk"
    old = {"id": "old", "status": "active", "url": "https://youtu.be/abcdefghijk", "srcUrls": [], "formLinks": [],
           "firstSeen": "2026-11-01", "cand": True}
    new = {"id": "new", "status": "active", "url": "https://www.youtube.com/watch?v=abcdefghijk", "entry_url": "https://www.youtube.com/watch?v=abcdefghijk",
           "srcUrls": [], "formLinks": [], "firstSeen": "2026-12-01", "cand": False}
    assert dedupe_forms({"events": {"old": old, "new": new}}) == 1
    assert old["status"] == "active" and new["status"] == "merged" and new["excluded"] == "old"
    assert old["entry_url"].startswith("https://www.youtube.com/watch")


def test_zzal_and_ddalkak_and_rss_parse():
    today = "2026-12-01"
    it = {"id": "evt-1", "title": "커피 댓글 이벤트", "organizer": "카페", "summary": "댓글 이벤트",
          "applicationPeriod": {"startDate": "2026-12-01", "endDate": "2026-12-09"},
          "entrySteps": ["계정 팔로우", "댓글에 '안녕'"], "prizes": [{"item": "아메리카노", "quantity": "5"}],
          "applyUrl": "https://www.instagram.com/p/AbCdEfGhIj/", "sourceUrl": "https://www.instagram.com/p/AbCdEfGhIj/",
          "sourcePlatform": "instagram", "announcementMethod": "DM"}
    ev, why = extra._zz_item(it, today)
    assert why is None and ev["url"].startswith("https://www.instagram.com/p/")
    assert ev["entry_url"].startswith("https://www.instagram.com/p/")
    assert ev["steps"][1].startswith("댓글") and ev["count"] == 5
    old, _ = extra._zz_item({**it, "applicationPeriod": {"endDate": "2026-11-01"}}, today)
    assert old is None
    x = {**it, "id": "x-1", "sourcePlatform": "x", "sourceType": "X 그록봇", "sourceAccount": "@too_cool_md",
         "entryMethod": "팔로우 + RT", "applyUrl": "https://twitter.com/too_cool_md/status/2126565430156464342?s=20",
         "sourceUrl": "https://twitter.com/too_cool_md/status/2126565430156464342?s=20"}
    ev, why = extra._zz_item(x, today)
    assert why is None and ev["entry_url"] == "https://x.com/too_cool_md/status/2126565430156464342"
    quiz = {**x, "entryMethod": "퀴즈 3문항 풀고 SNS 공유", "applyUrl": "https://x.com/boksul_/status/2127064015109321104"}
    assert extra._zz_item(quiz, today)[1] == "X 응모 게시물 아님"
    agg = {**x, "sourceAccount": "@asyoopupa", "entryMethod": "팔로우 + RT",
           "applyUrl": "https://x.com/asyoopupa/status/2126825929070748007"}
    assert extra._zz_item(agg, today)[1] == "X 응모 게시물 아님"
    form = {**agg, "entryMethod": "네이버 폼 설문 응답 후 연락처 입력",
            "applyUrl": "https://form.naver.com/response/DWMHNmBlWBx",
            "sourceUrl": "https://x.com/asyoopupa/status/2126512172356514236"}
    ev, why = extra._zz_item(form, today)
    assert why is None and ev["entry_url"].startswith("https://form.naver.com/response/")
    gform = {**it, "applyUrl": "https://docs.google.com/forms/d/e/FORMID/viewform", "sourcePlatform": "x",
             "sourceType": "X 그록봇", "entryMethod": "구글폼 설문 참여"}
    ev, why = extra._zz_item(gform, today)
    assert why is None and "FORMID" in ev["entry_url"]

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


def test_site_account_is_separate_from_session_login():
    naver = ev(url="https://form.naver.com/response/AbCdEf")
    login = W.requires_login(naver, "")
    site = W.requires_site_account(naver, "", login)
    assert login["required"] is True and login["platforms"] == ["naver"]
    assert site == {"required": False, "site": None, "basis": "inferred"}
    yt = ev(url="https://www.youtube.com/watch?v=abcdefghijk", kind="댓글")
    assert W.requires_site_account(yt, "", W.requires_login(yt, ""))["required"] is False
    ig = ev(url="https://www.instagram.com/reel/AbCdEfGhIj/", platHint="insta")
    assert W.requires_site_account(ig, "", W.requires_login(ig, ""))["required"] is False
    x = ev(url="https://x.com/too_cool_md/status/2126565430156464342", platHint="x")
    assert W.requires_site_account(x, "", W.requires_login(x, ""))["required"] is False
    # 세션 플랫폼 가입 문장은 그 사이트 회원이 아니다
    named = ev(url="https://form.naver.com/response/AbCdEf", needs=["네이버 회원가입 후 참여"])
    assert W.requires_site_account(named, "네이버 회원가입 후 참여")["required"] is False
    own = ev(url="https://brand.example/event", needs=["회원가입 후 응모"])
    got = W.requires_site_account(own, "회원가입 후 응모")
    assert got["required"] is True and got["basis"] == "stated"
    free = ev(url="https://brand.example/event", needs=["회원가입 없이 참여"])
    assert W.requires_site_account(free, "회원가입 없이 참여")["required"] is False
    assert W.requires_site_account(free, "회원가입 없이 참여")["basis"] == "stated"
    note = ev(url="https://reviewnote.co.kr/event/1", org="리뷰노트")
    got = W.requires_site_account(note, "")
    assert got["required"] is True and got["site"] == "리뷰노트" and got["basis"] == "inferred"
    idea = ev(url="https://idea.epeople.go.kr/event", title="국민생각함 기프티콘")
    assert W.requires_site_account(idea, "")["site"] == "국민생각함"
    ebs = ev(url="https://www.ebs.co.kr/event", org="EBS")
    assert W.requires_site_account(ebs, "")["site"] == "EBS"
    mib = ev(url="https://mrblog.net/event/1", org="미블")
    assert W.requires_site_account(mib, "")["site"] == "미블"
    # 카카오는 피클 세션이 아니라서 사이트 가입 여부를 확정하지 않는다
    kakao = ev(url="https://store.kakao.com/event", platHint="kakao")
    assert W.requires_site_account(kakao, "")["required"] is None
    unknown = ev(url="https://news.example/notice")
    assert W.requires_site_account(unknown, "")["required"] is None


def test_region_names_and_false_positive_traps():
    suncheon = W.region_restriction(ev(title="순천시민 기프티콘"), "순천시민만 참여")
    assert suncheon["restricted"] is True and "순천시" in suncheon["regions"] and suncheon["basis"] == "stated"
    icheon = W.region_restriction(ev(title="이천시 거주자 상품권"), "이천시 거주자 대상")
    assert icheon["restricted"] is True and "이천시" in icheon["regions"]
    yongsan = W.region_restriction(ev(title="용산구민 이벤트"), "용산구민에 한함")
    assert yongsan["restricted"] is True and "용산구" in yongsan["regions"]
    title_only = W.region_restriction(ev(title="순천시 기프티콘 나눔"), "")
    assert title_only["restricted"] is True and title_only["regions"] == ["순천시"] and title_only["basis"] == "inferred"
    hall = W.region_restriction(ev(title="기프티콘 나눔", org="순천시청"), "")
    assert hall["restricted"] is True and "순천시" in hall["regions"] and hall["basis"] == "inferred"
    # 시청이 열어도 전국 행사면 지역 제한이 아니다
    nation = W.region_restriction(ev(title="전국 누구나 기프티콘", org="서울시청"), "전국 누구나 참여")
    assert nation["restricted"] is False and nation["basis"] == "stated"
    # 지점·매장·장소·리뷰노트 매장 제목은 방문이지 거주지가 아니다
    branch = ev(title="스타벅스 이천점 방문 이벤트", needs=["매장 방문"], tags=["방문 필요"])
    assert W.region_restriction(branch, "이천점에서 매장 방문")["restricted"] is False
    assert W.requires_visit(branch)["required"] is True
    venue = W.region_restriction(ev(title="팝업 장소: 용산구"), "장소: 용산구")
    assert venue["restricted"] is False
    store = ev(title="[경북/경산시] 순대국 체험단", is_restricted=True,
               restriction_reason="현장 방문 필요: 지역 매장 방문·포장 체험단", tags=["방문 필요"])
    assert W.region_restriction(store, W.blob(store))["restricted"] is False
    gift = W.region_restriction(ev(title="창원사랑상품권 이벤트"), "4K 드론으로 찍은 영상, 창원사랑상품권")
    assert gift["restricted"] is False
    # 짧은 광역 이름과 여러 곳의 구는 접미가 있을 때만. 강남구 안의 남구는 다른 지역이 아니다.
    assert W.region_restriction(ev(title="서울 우유 기프티콘"), "")["restricted"] is False
    assert W.region_restriction(ev(title="중고 휴대폰 이벤트"), "")["restricted"] is False
    gangnam = W.region_restriction(ev(title="강남구 게시물 좋아요 이벤트"), "")
    assert gangnam["regions"] == ["강남구"]
    assert "동구" not in W.region_restriction(ev(title="성동구 인스타 이벤트"), "")["regions"]
    gwangju = W.region_restriction(ev(title="[광주시의회] 경기도 광주시의회 유튜브 구독 이벤트"), "")
    assert "광주광역시" not in gwangju["regions"] and "광주시" in gwangju["regions"]
    award = W.region_restriction(ev(title="청소년 컨퍼런스"), "대상, 금상, 은상 (제주도지사상)")
    assert award["restricted"] is False
    assert W.region_restriction(ev(title="청도 명소 퍼즐"), "")["restricted"] is False
    assert W.region_restriction(ev(title="고성능 스피커 이벤트"), "")["restricted"] is False
    inquiry = ev(url="https://www.youtube.com/watch?v=abcdefghijk", kind="댓글")
    assert W.requires_site_account(inquiry, "회원가입 문의 1666-2200")["required"] is False
    # 시가 아닌 보건소 관내도 제한으로 남긴다. 이름 목록은 비어도 된다
    songtan = W.region_restriction(ev(title="송탄보건소 이벤트"), "송탄보건소 관내 거주자")
    assert songtan["restricted"] is True
    both = W.region_restriction(ev(title="레벨업 공모전"), "참가 대상 확인 (서울, 경기 거주)")
    assert both["restricted"] is True and "서울특별시" in both["regions"] and "경기도" in both["regions"]
    gyeongnam = W.region_restriction(ev(title="경남도민 상품권"), "경남도민만")
    assert gyeongnam["restricted"] is True and "경상남도" in gyeongnam["regions"]


def test_practical_keeps_region_and_nationwide_drops_it():
    events = {
        "local": {**_raw("local"), "title": "순천시민 기프티콘", "prize": "스타벅스 아메리카노",
                  "url": "https://form.naver.com/response/LOCAL1", "end": "2026-12-09"},
        "open": {**_raw("open"), "title": "전국 누구나 기프티콘", "prize": "메가커피 아메리카노",
                 "url": "https://www.youtube.com/watch?v=abcdefghijk", "end": "2026-12-11"},
    }
    out, _stats = WF.build(events, SITE, "2026-12-01", "2026-12-01T12:00:00+09:00")
    practical = {r["id"]: r for r in out["feed/work/practical.json"]["events"]}
    nation = {r["id"] for r in out["feed/work/practical_nationwide.json"]["events"]}
    assert practical["local"]["region"] is True and practical["local"]["site_account"] is False
    assert "local" in {r["id"] for r in out["feed/work/practical.json"]["events"]}
    assert "local" not in nation and "open" in nation
    counts = out["feed/work/index.json"]["counts"]["practical"]
    assert counts["region"]["true"] == 1 and counts["nationwide"] == 1
