# 핵심 규칙 단위 테스트: python -m pytest tests (pytest가 없으면 python tests/test_core.py)
import datetime as dt
import re
import pytest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from collector.common import period, find_dates
from collector.extract import build_event, pay_required, is_show_invite, norm_url
from collector import pipeline as P


@pytest.fixture(autouse=True)
def _public_dns(monkeypatch):
    """단위 테스트는 DNS를 쓰지 않는다(공개 IP로 가정). 내부 IP 테스트는 따로 덮어쓴다."""
    from collector import forms as F
    monkeypatch.setattr(F, "_ips", lambda host: ["8.8.8.8"])


def ev(title, url, end="2099-12-31", body="댓글 남기면 커피 기프티콘 10명 추첨", **kw):
    e, why = build_event(src="t", sid=url + title, title=title, url=url, body=body, end=dt.date.fromisoformat(end) if end else None, **kw)
    assert e, why
    return e


def test_period():
    assert period("2026. 10. 05.(월) ~ 10. 31.(토)") == (dt.date(2026, 10, 5), dt.date(2026, 10, 31))
    s, e = period("2026년 12월 20일 ~ 1월 5일")
    assert (s, e) == (dt.date(2026, 12, 20), dt.date(2027, 1, 5))
    assert find_dates("발표 11/4") == [dt.date(dt.date.today().year, 11, 4)]


def test_pay_filter():
    assert pay_required("제품 구매 후 리뷰 작성 시 증정")
    assert not pay_required("구매 없이 누구나 응모 가능, 추첨 증정")
    assert not pay_required("댓글 남기면 추첨")
    assert pay_required("상품 선결제 주문 후 리뷰 확인 완료 후 페이백 진행")  # 체험단 페이백형은 유료
    assert not pay_required("3만원 이용권 제공, 방문 후 블로그 리뷰")
    e, why = build_event(src="t", sid="1", title="구매 인증 이벤트", url="https://a.kr/1", body="3만원 이상 구매 고객 추첨")
    assert e is None and "유료" in why


def test_show_excluded():
    assert is_show_invite("연극 '알테르 에고' 초대 이벤트")
    e, why = build_event(src="t", sid="2", title="문화초대이벤트 뮤지컬 관람권 증정", url="https://a.kr/2", body="추첨")
    assert e is None and why == "공연초대"


def test_norm_url():
    assert norm_url("https://www.instagram.com/p/AbC/?hl=ko&img_index=1") == norm_url("https://instagram.com/p/AbC")
    assert norm_url("https://www.youtube.com/watch?v=x1&si=zz") == norm_url("https://youtube.com/watch?v=x1")


def test_dedupe_and_board_items_stay_separate():
    db = {"events": {}}
    st = {"added": 0, "merged": 0}
    a = ev("부산시보 다른그림 찾기", "https://busan.go.kr/EVTView?srchIdx=1")
    b = ev("독자 만족도조사 참여하고 기프티콘 받자", "https://busan.go.kr/EVTView?srchIdx=2")
    P.merge(db, a, "2026-10-27", st)
    P.merge(db, b, "2026-10-27", st)
    assert st == {"added": 2, "merged": 0}  # 같은 게시판의 다른 글은 합치지 않는다
    # 같은 원문 링크(추적 파라미터만 다름)는 하나로
    c = ev("다른 제목이어도", "https://www.busan.go.kr/EVTView?srchIdx=1&utm_source=x")
    assert P.merge(db, c, "2026-10-27", st) == a["id"] and st["merged"] == 1
    # 제목이 거의 같고 마감일이 같으면 하나로(모음 사이트에서 다시 발견)
    d = ev("[부산시] 부산시보 다른그림 찾기!", "https://events.kr/event.php?id=9")
    assert P.merge(db, d, "2026-10-27", st) == a["id"]
    # 제목이 같아도 마감일이 다르면 다른 회차
    e2 = ev("부산시보 다른그림 찾기", "https://busan.go.kr/EVTView?srchIdx=3", end="2099-11-30")
    assert P.merge(db, e2, "2026-10-27", st) != a["id"]


def test_similar_titles_from_different_orgs_stay_separate():
    db = {"events": {}}
    st = {"added": 0, "merged": 0}
    a = ev("퀴즈 풀고 커피 받자 이벤트!!", "https://a.kr/q1", org="서울시의회")
    b = ev("퀴즈 풀고 커피 받자 이벤트!!", "https://b.kr/q2", org="오븐마루치킨")
    c = ev("퀴즈 풀고 커피 받자 이벤트!!", "https://www.eventhouse.kr/site/view.php?no=1", org="서울특별시의회")
    assert P.merge(db, a, "2026-10-27", st) != P.merge(db, b, "2026-10-27", st)
    assert P.merge(db, c, "2026-10-27", st) == a["id"]  # 같은 주최(표기만 다름)는 합친다
    assert db["events"][a["id"]]["url"] == "https://a.kr/q1"  # 원문 링크가 대표로 남는다


def test_prize_value():
    from collector.enrich import prize_value
    cases = {"GS25 5천원권 500명": 5000, "배달의민족 5만원권 20명": 50000, "모바일 상품권 5,000원": 5000,
             "상품권 1만 원 50명": 10000, "온누리 1만5천원": 15000, "CU 모바일 금액권 5천원 1,000명": 5000, "커피 쿠폰": None}
    for p, v in cases.items():
        assert prize_value({"prize": p}) == v, p


def test_aggregator_prize_tidy():
    from collector.sources.aggregators import tidy_prize, numbered
    assert tidy_prize("GS25 모바일상품권 5천원권-20명") == "GS25 모바일상품권 5천원권 20명"
    assert tidy_prize("네이버페이-00명") == "네이버페이"  # 사이트가 가린 인원은 지운다
    assert tidy_prize("상품-200명") == "상품 200명"
    assert numbered("① 팔로우 ② 댓글") == ["1. 팔로우", "2. 댓글"]


def test_audit():
    db = {"events": {}}
    st = {"added": 0, "merged": 0}
    a = ev("SNS 팔로우하고 아메리카노 챙기자 이벤트!!", "https://a.kr/1", end="2026-10-28", org="전북특별자치도")
    b = ev("SNS 팔로우하고 아메리카노 챙기자 이벤트!!", "https://b.kr/2", end="2026-10-28", org="전북시")
    c = ev("퀴즈 맞히고 치킨세트 받아가자 이벤트", "https://c.kr/3", end="2027-08-31", org="치킨")
    d = ev("댓글 이벤트", "https://d.kr/4", end="2026-11-30", org="몰")
    for x in (a, b, c, d):
        db["events"][x["id"]] = dict(x, status="active")
    db["events"][d["id"]]["steps"] = ["상품 선결제 후 리뷰 확인되면 페이백"]  # 수집 뒤에 규칙이 강화된 경우
    db["events"][a["id"]]["linkStatus"] = "error SSLError"
    r = P.audit(db, "2026-10-27")
    assert db["events"][d["id"]]["status"] == "excluded"
    assert db["events"][c["id"]]["issues"] == ["마감일"]
    assert db["events"][a["id"]]["issues"] == ["원문 링크 접속"]
    assert [db["events"][x["id"]]["status"] for x in (a, b)].count("merged") == 1
    assert r == {"excluded": 1, "flagged": 2, "merged": 1}
    P.update_status(db, "2026-10-27", {})  # 종료 처리가 제외·병합 상태를 되돌리지 않는다
    assert db["events"][d["id"]]["status"] == "excluded"


def _el(**kw):
    from collector.electronics import classify
    return classify({"title": "", "kind": "댓글", **kw})


def test_electronics():
    assert _el(prize="애플워치 SE3(1명)&네이버페이 3만원권(12명)") == (["watch"], ["애플워치 SE3"])
    assert _el(prize="에어팟 프로 3 외 굿즈")[0] == ["audio"]
    assert _el(prize="맥북 에어 1명, 아이패드 미니 2명, PS5 3명")[0] == ["pc", "tablet", "console"]  # 여러 종류 중복 분류
    assert _el(prize="LG 그램 노트북")[0] == ["pc"]
    assert _el(prize="갤럭시 S26 울트라 1명")[0] == ["phone"]
    assert _el(prize="갤럭시 워치9 1명, 갤럭시 버즈4 프로 2명")[0] == ["audio", "watch"]
    assert _el(prize="로봇청소기 1명, 빔프로젝터 2명, 고프로 액션캠")[0] == ["other"]
    assert _el(prize="에어팟 2명 160명") == (["audio"], ["에어팟"])  # 인원을 세대로 읽지 않는다
    assert _el(prize="에어팟 Pro 3 1명")[1] == ["에어팟 Pro 3"]
    assert _el(prize="에어팟 5세대 2명")[1] == ["에어팟 5세대"]
    assert _el(prize="템플스테이 1박 2일 체험권")[0] == []
    assert _el(prize="인스타360 GO 3S 2명")[0] == ["other"]
    # 모델이 없으면 만들지 않는다
    assert _el(prize="노트북 1명") == (["pc"], [])
    # 액세서리·이용권·시청 서비스·다른 뜻은 제외
    for p in ["아이폰 케이스 10명", "맥북 파우치", "노트북 가방 5명", "TV 시청권", "프로그램 100그램 세트", "모니터링 요원 기념품", "스타벅스 아메리카노"]:
        assert _el(prize=p)[0] == [], p
    # 체험단(리뷰 조건)은 추첨 경품이 아니다
    assert _el(kind="체험단", prize="에어팟 프로 3")[0] == []
    # 제목은 경품 칸이 불명확하고 기기 바로 뒤에 증정 표현이 있을 때만
    assert _el(title="맥북 받자 이벤트!!", prize="상품 1명")[0] == ["pc"]
    assert _el(title="갤럭시 GALAX 지포스 RTX 타자게임 이벤트!")[0] == []
    assert _el(title="갤럭시 Z 플립 출시 기념 퀴즈 풀고 커피쿠폰 받자", prize="커피 쿠폰 10명")[0] == []
    # 본문은 경품 안내 줄만
    assert _el(rawText="최우수(3명): 에어팟 프로 3 외 굿즈\n노트북으로 접속하세요")[0] == ["audio"]


def test_restriction_is_boolean_with_note():
    db = {"events": {"a": {"id": "a", "title": "양산시민과 함께하는 퀴즈", "tags": []}, "b": {"id": "b", "title": "부산시민만 참여 가능", "tags": []}}}
    P.classify_restrictions(db)
    a, b = db["events"]["a"], db["events"]["b"]
    assert a["is_restricted"] is False and a["restriction_reason"] is None and "확인 필요" in a["restriction_note"]  # 불확실은 확정하지 않음
    assert b["is_restricted"] is True and b["restriction_reason"]


def test_full_prize_list_and_html():
    assert _el(prize="올리브영 상품권 10만원권 1명", prizeAll=["올리브영 상품권 10만원권 1명", "에어팟 프로3 2명", "커피 쿠폰 490명"])[0] == ["audio"]
    # 전체 목록이 있으면 제목의 언급만으로 분류하지 않는다
    assert _el(title="맥북 받자", prize="상품 1명", prizeAll=["커피 쿠폰 10명"])[0] == []
    from lxml import html as LH
    from collector.sources import aggregators as A
    page = """<div class='g' id='89508'><b> ● [행안부] 퀴즈 풀고 에어팟 받자 이벤트!!</b></div><div class='gsub'>
    <p>ㆍ응모번호ㆍ 인스타 89508-010</p><p>ㆍ주최회사ㆍ<b>행정안전부<span class='sitemore' onclick="gow('?parent=20978&keyword=%EA%B5%AD');"></span></b></p>
    <p>ㆍ응모형태ㆍ퀴즈/퍼즐</p><p>ㆍ경품내역ㆍ에어팟-1명</p><p>ㆍ응모기간ㆍ11/01~ 12/30 (12/31)</p>
    <p>ㆍ응모주소ㆍ<a href='https://www.instagram.com/p/AbC/'>응모주소</a> <a href='https://naver.me/x1'>폼양식</a></p><p>ㆍ응모메모ㆍ① 팔로우 ② 댓글</p>
    <div class='gsort' id='gift1'>ㆍ에어팟-1명<br>ㆍ커피-30명</div></div>"""
    st, evs, sk, seen = {}, [], {}, []
    assert A._kor_page(LH.fromstring("<div>" + page + "</div>"), st, evs, sk, seen) == 1
    assert evs[0]["url"] == "https://www.instagram.com/p/AbC/" and evs[0]["prizeAll"] == ["에어팟 1명", "커피 30명"]
    assert st["korissue"]["parents"]["20978"]["kw"] == "%EA%B5%AD" and "https://naver.me/x1" in evs[0]["formLinks"]


class _Resp:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


def test_youtube_api_uses_header_key(monkeypatch):
    from collector.sources import api_sources as S
    monkeypatch.setenv("YT_API_KEY", "SECRET123")
    calls = []

    class F:
        def get(self, url, **kw):
            calls.append((url, kw))
            if url.endswith("/search"):
                return _Resp({"items": [{"id": {"videoId": "v1"}}, {"id": {"videoId": "v2"}}]})
            return _Resp({"items": [
                {"id": "v1", "snippet": {"title": "구독 이벤트", "channelTitle": "채널", "description": "에어팟 프로 3 1명 추첨 증정! 구독 후 댓글. 기간 2099.11.01 ~ 2099.11.30"}},
                {"id": "v2", "snippet": {"title": "브이로그", "channelTitle": "채널", "description": "오늘의 일상"}}]})

    st = {}
    r = S.youtube(F(), st, {"queries": ["a"], "elec_queries": ["b", "c", "d"]})
    assert len(r["events"]) == 1 and r["events"][0]["url"].endswith("v1") and r["events"][0]["end"] == "2099-11-30"
    assert all("key" not in kw.get("params", {}) and kw["headers"]["X-Goog-Api-Key"] == "SECRET123" for _, kw in calls)
    assert sum(u.endswith("/search") for u, _ in calls) == 3 and st["youtube"]["elecIdx"] == 2  # 전자기기 검색어 2개만


def test_naver_api(monkeypatch):
    from collector.sources import api_sources as S
    monkeypatch.setenv("NAVER_CLIENT_ID", "ID1")
    monkeypatch.setenv("NAVER_CLIENT_SECRET", "SEC1")
    seen = []

    class F:
        def get(self, url, **kw):
            seen.append((url, kw))
            assert "SEC1" not in url and "ID1" not in url
            assert kw["headers"]["X-NCP-APIGW-API-KEY-ID"] == "ID1"
            assert kw["headers"]["X-NCP-APIGW-API-KEY"] == "SEC1"
            assert "X-Naver-Client-Id" not in kw["headers"] and "X-Naver-Client-Secret" not in kw["headers"]
            assert kw["params"]["display"] == 100 and kw["params"]["start"] == 1
            assert kw["params"]["sort"] == "date" and kw["params"]["format"] == "json"
            assert 1 <= kw["params"]["display"] <= 100 and kw["params"]["sort"] in ("sim", "date")
            return _Resp({"items": [{"title": "<b>에어팟</b> 증정 &amp; 이벤트", "description": "경품 추첨 응모 2099.11.01 ~ 2099.11.30", "link": "https://blog.naver.com/a/1", "bloggername": "브랜드", "cafename": "카페"}]})

    st = {}
    r = S.naver(F(), st, {"queries": ["q1"], "sns_queries": ["q2"], "types": ["blog", "cafearticle", "webkr"]})
    assert [u for u, _ in seen] == [
        "https://naverapihub.apigw.ntruss.com/search/v1/blog",
        "https://naverapihub.apigw.ntruss.com/search/v1/cafearticle",
        "https://naverapihub.apigw.ntruss.com/search/v1/webkr",
    ]
    assert [kw["params"]["query"] for _, kw in seen] == ["q1", "q1", "q2"]
    assert all("openapi.naver.com" not in u for u, _ in seen)
    assert len(r["events"]) == 3 and r["events"][0]["title"] == "에어팟 증정 & 이벤트"
    assert r["events"][0]["org"] == "브랜드" and st["naver"]["calls"] == 3 and r["quota"]["held"] == 0
    assert "SEC1" not in str(r) and "ID1" not in str(r)


def test_naver_missing_key_makes_no_request(monkeypatch):
    from collector.sources import api_sources as S
    monkeypatch.delenv("NAVER_CLIENT_ID", raising=False)
    monkeypatch.delenv("NAVER_CLIENT_SECRET", raising=False)

    class F:
        def get(self, url, **kw):
            raise AssertionError("키가 없으면 호출하지 않는다")

    with pytest.raises(S.NotConfigured, match="NAVER_CLIENT_ID/SECRET"):
        S.naver(F(), {}, {"queries": ["q1"], "types": ["blog"]})
    monkeypatch.setenv("NAVER_CLIENT_ID", "ID1")
    with pytest.raises(S.NotConfigured):
        S.naver(F(), {}, {"queries": ["q1"], "types": ["blog"]})


def test_naver_stops_at_daily_limit(monkeypatch):
    from collector.common import today_kst
    from collector.sources import api_sources as S
    monkeypatch.setenv("NAVER_CLIENT_ID", "ID1")
    monkeypatch.setenv("NAVER_CLIENT_SECRET", "SEC1")
    calls = []

    class F:
        def get(self, url, **kw):
            calls.append(url)
            return _Resp({"items": []})

    today = today_kst().isoformat()
    cfg = {"queries": ["q1", "q2"], "sns_queries": ["s1"], "types": ["blog", "webkr"]}
    st = {"naver": {"date": today, "calls": S.NAVER_DAILY_LIMIT - 1}}
    r = S.naver(F(), st, cfg)
    assert calls == ["https://naverapihub.apigw.ntruss.com/search/v1/blog"]
    assert st["naver"]["calls"] == S.NAVER_DAILY_LIMIT and r["quota"]["held"] == 2
    assert r["quota"]["limit"] == 20_000 and "호출하지 않음" in r["quota"]["note"]
    calls.clear()
    r2 = S.naver(F(), st, cfg)  # 이미 한도면 그날은 더 호출하지 않고 기록만 한다
    assert calls == [] and r2["events"] == [] and r2["quota"]["held"] == 3
    assert st["naver"]["calls"] == S.NAVER_DAILY_LIMIT
    st["naver"]["date"] = "2000-01-01"  # 다음 날이면 다시 센다
    r3 = S.naver(F(), st, cfg)
    assert len(calls) == 3 and st["naver"]["date"] == today and st["naver"]["calls"] == 3 and r3["quota"]["held"] == 0


def test_naver_daily_budget_stays_under_cap():
    """기존 검색어는 그대로 두고 폼 주소 검색어를 블로그·카페·웹에 더한다.
    한 페이지 100건, 진행 중이면 최대 start 1000(10페이지). 그 최댓값도 하루 2만 회 아래."""
    import json
    from collector.sources import api_sources as S
    cfg = json.loads((ROOT / "config" / "sources.json").read_text(encoding="utf-8"))["sources"]["naver"]
    assert len(cfg["queries"]) == 13 and len(cfg["sns_queries"]) == 3
    assert cfg["form_queries"] == ["forms.gle 경품", "docs.google.com/forms 경품", "form.naver.com 경품"]
    plan = S.naver_searches(cfg)
    counts = {}
    for kind, _query in plan:
        counts[kind] = counts.get(kind, 0) + 1
    assert counts == {"blog": 16, "cafearticle": 16, "webkr": 6} and len(plan) == 38
    assert [q for kind, q in plan if kind == "blog"][:3] == cfg["form_queries"]
    assert cfg["queries"] == [q for kind, q in plan if kind == "blog"][3:]
    assert cfg["interval_min"] == 120 and S.NAVER_DISPLAY == 100 and S.NAVER_START_MAX == 1000
    pages = (S.NAVER_START_MAX - 1) // S.NAVER_DISPLAY + 1
    runs = S.naver_runs_per_day(cfg["interval_min"])
    early = S.naver_runs_per_day(cfg["interval_min"], P.DUE_SLACK_SEC)
    assert pages == 10 and runs == 12 and early == 13
    assert len(plan) * runs == 456  # 한 페이지만
    assert len(plan) * pages * early == 4940  # 2분 일찍, 페이지를 끝까지
    assert len(plan) * pages * early < S.NAVER_DAILY_LIMIT == 20_000


def test_naver_pages_only_while_open_and_keeps_form(monkeypatch):
    from collector.sources import api_sources as S
    monkeypatch.setenv("NAVER_CLIENT_ID", "ID1")
    monkeypatch.setenv("NAVER_CLIENT_SECRET", "SEC1")
    starts = []

    def item(i, desc, link=None):
        return {"title": f"<b>경품</b> {i}", "description": desc, "link": link or f"https://blog.naver.com/a/{i}", "bloggername": "브랜드"}

    class F:
        def get(self, url, **kw):
            starts.append(kw["params"]["start"])
            assert kw["params"]["display"] == 100 and kw["params"]["start"] <= 1000
            if kw["params"]["start"] == 1:
                rows = [item(i, "경품 추첨 2099.12.01 ~ 2099.12.31") for i in range(100)]
                return _Resp({"items": rows})
            return _Resp({"items": [item(100, "경품 추첨 2000.01.01 ~ 2000.01.02")]})

    r = S.naver(F(), {}, {"queries": ["q"], "types": ["blog"]})
    assert starts == [1, 101]  # 첫 페이지에 진행 중 글이 있어 한 장만 더 보고, 지난 글에서 멈춘다
    assert len(r["events"]) == 100 and all(e["end"] == "2099-12-31" for e in r["events"])

    starts.clear()

    class One:
        def get(self, url, **kw):
            starts.append(kw["params"]["start"])
            return _Resp({"items": [item(1, "참여 https://form.naver.com/response/AbCdEf12", "https://blog.naver.com/city/224010")]})

    r = S.naver(One(), {}, {"queries": ["form.naver.com 경품"], "types": ["blog"]})
    assert starts == [1]  # 날짜가 없어도 폼이 있으면 남기지만, 다음 페이지는 보지 않는다
    assert r["events"][0]["form_url"] == "https://form.naver.com/response/AbCdEf12"
    assert r["events"][0]["url"].startswith("https://blog.naver.com/")

    class Old:
        def get(self, url, **kw):
            starts.append("called")
            return _Resp({"items": [item(1, "응모 https://docs.google.com/forms/d/e/OLDID/viewform 기간 2000.01.01 ~ 2000.01.02")]})

    starts.clear()
    r = S.naver(Old(), {}, {"queries": ["q"], "types": ["blog"]})
    assert r["events"] == [] and "마감된 행사" in r["skipped"].values()

    # 날짜만 있고 경품·폼이 없는 글은 진행 중으로 치지 않는다. 다음 페이지를 보지 않는다.
    starts.clear()

    class Dated:
        def get(self, url, **kw):
            starts.append(kw["params"]["start"])
            return _Resp({"items": [{"title": f"오늘 날씨 {i}", "description": "2099.12.01 일상",
                                     "link": f"https://blog.naver.com/a/{i}", "bloggername": "브랜드"} for i in range(100)]})

    r = S.naver(Dated(), {}, {"queries": ["q"], "types": ["blog"]})
    assert starts == [1] and r["events"] == []


def test_naver_stops_at_time_budget(monkeypatch, capsys):
    from collector.sources import api_sources as S
    monkeypatch.setenv("NAVER_CLIENT_ID", "ID1")
    monkeypatch.setenv("NAVER_CLIENT_SECRET", "SEC1")
    assert S.NAVER_BUDGET_SEC == 10 * 60
    monkeypatch.setattr(S, "NAVER_BUDGET_SEC", 0)
    calls = []

    class F:
        def get(self, url, **kw):
            calls.append(url)
            return _Resp({"items": []})

    r = S.naver(F(), {}, {"queries": ["q1", "q2"], "types": ["blog"]})
    assert calls == [] and r["quota"]["held"] == 2 and "수집 시간" in r["quota"]["note"]
    assert "SEC1" not in capsys.readouterr().out


def test_naver_quota_is_logged(tmp_path, monkeypatch, capsys):
    import json
    monkeypatch.setattr(P, "DATA", tmp_path)
    monkeypatch.setattr(P, "CONFIG", tmp_path / "none.json")

    def fake(f, state, cfg):
        return {"events": [], "seen": [], "listed": 0, "skipped": {},
                "quota": {"date": "2026-12-04", "calls": 20000, "limit": 20000, "held": 29,
                          "note": "하루 한도 20000회에 닿아 검색 29건은 호출하지 않음"}}

    monkeypatch.setattr(P, "SOURCES", {"naver": fake})
    P.dump(tmp_path / "db.json", {"events": {
        "a": {"id": "a", "title": "t", "url": "https://a.kr/1", "status": "active", "end": "2099-01-01", "tags": [], "reasons": []},
    }})
    assert P.main(["--only", "naver", "--no-links"]) == 0
    logged = capsys.readouterr().out
    assert "구간 API수집 시작" in logged and "구간 API수집 끝" in logged
    assert "구간 사이트점검 시작" in logged and "구간 사이트점검 끝" in logged
    assert "구간 저장 시작" in logged and "구간 저장 끝" in logged
    assert "출처 시작 naver" in logged and "출처 끝 naver ok" in logged
    runs = json.loads((tmp_path / "runs.json").read_text(encoding="utf-8"))
    logged = runs[-1]["sources"]["naver"]
    assert logged["status"] == "ok" and logged["quota"]["held"] == 29 and "호출하지 않음" in logged["quota"]["note"]


def test_naver_count_persists_and_blocks_the_day(tmp_path, monkeypatch, capsys):
    import json
    from datetime import timedelta
    from collector.common import now_kst
    from collector.sources import api_sources as S
    from collector import naverday
    assert S.NAVER_BUDGET_SEC == 10 * 60
    today = now_kst().date().isoformat()
    monkeypatch.setenv("NAVER_CLIENT_ID", "ID1")
    monkeypatch.setenv("NAVER_CLIENT_SECRET", "SEC1")

    class F:
        def get(self, url, **kw):
            return _Resp({"items": []})

    st = {"naver": {"date": today, "calls": 4}}
    S.naver(F(), st, {"queries": ["q"], "types": ["blog"]})
    assert st["naver"]["calls"] == 5 and st["naver"]["date"] == today
    S.naver(F(), st, {"queries": ["q"], "types": ["blog"]})
    assert st["naver"]["calls"] == 6  # 저장해 둔 횟수 다음부터 센다

    monkeypatch.setattr(P, "DATA", tmp_path)
    monkeypatch.setattr(P, "CONFIG", tmp_path / "none.json")
    called = []

    def fake(f, state, cfg):
        called.append(state.get("naver"))
        state.setdefault("naver", {"date": today, "calls": 0})
        state["naver"]["calls"] = state["naver"]["calls"] + 1
        return {"events": [], "seen": [], "listed": 0, "skipped": {}, "quota": dict(state["naver"])}

    monkeypatch.setattr(P, "SOURCES", {"naver": fake})
    P.dump(tmp_path / "db.json", {"events": {
        "a": {"id": "a", "title": "t", "url": "https://a.kr/1", "status": "active", "end": "2099-01-01", "tags": [], "reasons": []},
    }})
    now = now_kst().isoformat(timespec="seconds")
    P.dump(tmp_path / "state.json", {"lastRun": {"naver": now}, "naver": {"date": today, "calls": 3}})
    (tmp_path / "none.json").write_text(json.dumps({"sources": {"naver": {"enabled": True, "interval_min": 120}}}), encoding="utf-8")
    assert P.main(["--collect-only"]) == 0  # 120분이 안 됐어도 2만 회 전에는 검색한다
    assert called and json.loads((tmp_path / "state.json").read_text(encoding="utf-8"))["naver"]["calls"] == 4
    before = (tmp_path / "db.json").read_text(encoding="utf-8")
    P.dump(tmp_path / "state.json", {"naver": {"date": today, "calls": naverday.LIMIT}})

    def forbidden(f, state, cfg):
        raise AssertionError("한도에 닿은 날에는 호출하지 않는다")

    monkeypatch.setattr(P, "SOURCES", {"naver": forbidden, "other": forbidden})
    assert P.main(["--collect-only", "--force"]) == 0
    out = capsys.readouterr().out
    assert "구간 API수집 건너뜀" in out and "2만 회" in out
    assert (tmp_path / "db.json").read_text(encoding="utf-8") == before
    now = now_kst()
    assert naverday.next_plan({"naver": {"date": today, "calls": 3}}, now) == ("dispatch", 0)
    soon = now.replace(hour=23, minute=30, second=0, microsecond=0)
    mode, wait = naverday.next_plan({"naver": {"date": today, "calls": naverday.LIMIT}}, soon, max_wait=18_000)
    assert mode == "wait" and 0 < wait < 18_000
    early = soon - timedelta(hours=12)
    mode, wait = naverday.next_plan({"naver": {"date": today, "calls": naverday.LIMIT}}, early, max_wait=3_600)
    assert mode == "hold" and wait > 3_600
    yesterday = (now.date() - timedelta(days=1)).isoformat()
    assert naverday.next_plan({"naver": {"date": yesterday, "calls": naverday.LIMIT}}, now) == ("dispatch", 0)


def test_hide_secrets(monkeypatch):
    monkeypatch.setenv("YT_API_KEY", "SECRET123")
    assert "SECRET123" not in P.hide_secrets("HTTPError for url: https://x/y?part=a&key=SECRET123")
    assert "abc" not in P.hide_secrets("https://x/y?client_secret=abc&q=1")


def test_contest_is_separated():
    e = ev("환경 영상 공모전", "https://a.kr/c1", body="작품 접수 후 심사, 상금 100만원 추첨 아님 이벤트")
    assert "공모전" in e["reasons"] and e["grade"] == "X"
    e2 = ev("댓글 달고 커피 받자", "https://a.kr/c2", body="댓글 남기면 커피 기프티콘 10명 추첨")
    assert e2["grade"] != "X"


def test_expand_short_url():
    from collector import forms as F

    class R:
        def __init__(self, code, loc=None):
            self.status_code, self.headers = code, {"Location": loc} if loc else {}

    class Fake:
        n = 0

        def get(self, url, **kw):
            Fake.n += 1
            return R(302, "https://forms.gle/AbC")

    c = {}
    assert F.expand(Fake(), "https://is.gd/x", c, "2026-11-09") == "https://forms.gle/AbC"
    assert F.expand(Fake(), "https://is.gd/x", c, "2026-11-09") == "https://forms.gle/AbC" and Fake.n == 1  # 캐시
    assert F.expand(Fake(), "https://example.com/page", c, "2026-11-09") == "https://example.com/page"


def test_portal_duplicate_by_org_and_period():
    db = {"events": {}}
    st = {"added": 0, "merged": 0}
    a = ev("심평원 광고 보고 커피 받자 이벤트!!", "https://a.kr/x1", end="2099-11-15", org="건강보험심사평가원")
    a["start"] = "2099-10-19"
    P.merge(db, a, "2026-11-09", st)
    b = ev("건강보험심사평가원 광고 온에어 기념 이벤트", "https://www.wevity.com/?ix=1", end="2099-11-15", org="건강보험심사평가원")
    b.update({"start": "2099-10-19", "src": "wv"})
    assert P.merge(db, b, "2026-11-09", st) == a["id"]
    c = ev("다른 기간 이벤트", "https://www.wevity.com/?ix=2", end="2099-11-15", org="건강보험심사평가원")
    c.update({"start": "2099-11-01", "src": "wv"})
    assert P.merge(db, c, "2026-11-09", st) != a["id"]


def test_new_short_domains():
    from collector import forms as F
    d, s = F.candidates("url.kr/aB1 https://bit.ly/x2 me2.do/y3 han.gl/z4, example.com/bit.ly/no")
    assert d == [] and s == ["https://url.kr/aB1", "https://bit.ly/x2", "https://me2.do/y3", "https://han.gl/z4"]

    class R:
        def __init__(self, code, loc=None):
            self.status_code, self.headers = code, {"Location": loc} if loc else {}

    class Fake:
        routes = {"https://bit.ly/f": R(302, "https://forms.gle/g"), "https://forms.gle/g": R(302, "https://docs.google.com/forms/d/e/ID/viewform"),
                  "https://url.kr/n": R(302, "https://form.naver.com/response/N1"), "https://me2.do/b": R(302, "https://blog.naver.com/a/1"),
                  "https://han.gl/i": R(302, "http://127.0.0.1/admin"), "https://han.gl/loop": R(302, "https://han.gl/loop")}

        def get(self, url, **kw):
            assert kw["allow_redirects"] is False and kw["timeout"] == F.SHORT_TIMEOUT
            return self.routes[url]

    c, f, t = {}, Fake(), "2026-11-09"
    assert F.resolve_short(f, "https://bit.ly/f", c, t) == ("https://docs.google.com/forms/d/e/ID/viewform", "form")  # 단축→단축→폼
    assert F.resolve_short(f, "https://url.kr/n", c, t) == ("https://form.naver.com/response/N1", "form")
    assert F.resolve_short(f, "https://me2.do/b", c, t) == (None, "not_form")  # 폼이 아닌 곳
    assert F.resolve_short(f, "https://han.gl/i", c, t) == (None, "not_form")  # 폼·단축 주소가 아닌 내부 주소에는 요청하지 않음
    assert F.resolve_short(f, "https://han.gl/loop", c, t) == (None, "unverified")  # 횟수 제한


def test_ssrf_blocking(monkeypatch):
    from collector import forms as F
    for bad in ("ftp://bit.ly/a", "https://user:pw@bit.ly/a", "https://bit.ly:8080/a"):
        assert not F.is_safe_url(bad), bad
    for ip in ("127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "::1", "100.64.0.1"):
        monkeypatch.setattr(F, "_ips", lambda host, ip=ip: [ip])
        assert not F.is_safe_url("https://bit.ly/a"), ip
    monkeypatch.setattr(F, "_ips", lambda host: ["8.8.8.8", "10.0.0.1"])
    assert not F.is_safe_url("https://bit.ly/a")  # 하나라도 내부면 거부
    monkeypatch.setattr(F, "_ips", lambda host: ["8.8.8.8"])
    assert F.is_safe_url("https://bit.ly/a")
    monkeypatch.setattr(F, "_ips", lambda host: ["10.0.0.1"])

    class NoCall:
        def get(self, *a, **k):
            raise AssertionError("내부 주소에 요청하면 안 됨")

    assert F.resolve_short(NoCall(), "https://bit.ly/a", {}, "2026-11-09") == (None, "not_form")
    assert F.expand(NoCall(), "https://bit.ly/a", {}, "2026-11-09") == "https://bit.ly/a"


def _pf(**kw):
    from collector.proof import classify
    return classify({"title": "", "tags": [], **kw})[0]


def test_needs_proof():
    assert _pf(steps=["카카오톡 채널 추가", "추가 화면 캡처 후 폼 제출"]) is True
    assert _pf(needs=["영수증 사진 제출"]) is True
    assert _pf(steps=["구매 인증 후 응모"]) is True
    assert _pf(steps=["팔로우 인증 구글폼"]) is True
    assert _pf(steps=["구독 인증샷 업로드"]) is True
    assert _pf(needs=["증빙 자료 첨부 필수"]) is True
    assert _pf(rawText="참여 방법\n인스타그램 팔로우 후 화면 캡처를 폼에 제출해 주세요") is True
    assert _pf(steps=["팔로우", "댓글", "폼인증"]) is True
    assert _pf(steps=["주간 5만보 걷기", "걸음수 인증"]) is True
    assert _pf(title="컵 인증하고 네이버페이 받자", steps=["컵사진", "폼제출"]) is True
    assert _pf(steps=["본인인증 로그인", "설문 제출"]) is False
    assert _pf(title="과일 고르고 커피 받자", steps=["사진 업로드"]) is False
    # 단순 등장·선택·당첨 뒤 절차는 아니다
    assert _pf(steps=["팔로우", "댓글 작성"]) is False
    assert _pf(steps=["인증샷 올리면 당첨 확률 UP"]) is False
    assert _pf(needs=["캡처 없이 댓글만 남겨도 참여"]) is False
    assert _pf(needs=["당첨 시 신분증 사본 제출"]) is False
    assert _pf(needs=["휴대폰 본인 인증 후 응모"]) is False
    assert _pf(steps=["직접 찍은 사진과 한 줄 메시지를 댓글로"]) is False
    assert _pf(rawText="이벤트 안내 캡처 이미지입니다") is False  # 본문은 제출 표현이 있어야
    assert _pf(steps=["댓글"], title="팔로우 인증하고 커피 받자") is False  # 절차를 알면 제목은 보지 않음
    assert _pf(title="팔로우 인증하고 커피 받자") is True
    db = {"events": {"a": {"id": "a", "title": "t", "tags": [], "steps": ["구독 캡처 제출"], "is_restricted": False}}}
    assert P.classify_proof(db) == 1 and db["events"]["a"]["needs_proof"] is True and db["events"]["a"]["is_restricted"] is False


def _cn(**kw):
    from collector.enrich import card_name
    return card_name({"title": "제목", **kw})


def test_card_name():
    assert _cn(prize="네이버페이 2만원권 33명") == "네이버페이 2만원권"
    assert _cn(prize="Apple 에어팟 프로 1명 251명", prizeAll=["Apple 에어팟 프로 1명", "네이버페이 1만원권 100명", "투썸 아메리카노 150명"]) == "Apple 에어팟 프로 외 2종"
    assert _cn(prize="유기농 배도라지즙 30포 (체험 제공)") == "유기농 배도라지즙 30포"
    assert _cn(prize="◇ 최우수상 : 네이버페이 10만 원권 (2명) · ◇ 우수상 : 네이버페이 5만 원권 (5명)") == "네이버페이 10만 원권 외 1종"
    assert _cn(prize="◇ 커피 모바일 쿠폰 (총 400명) · #커피쿠폰 #이벤트") == "커피 모바일 쿠폰"
    assert _cn(prize="우수 후기 작성자 (매달 1인 추첨) ▶ BBQ 치킨 쿠폰") == "BBQ 치킨 쿠폰"
    assert _cn(prize="일화 음료 1BOX 10명") == "일화 음료 1BOX"  # 박스의 X를 곱하기로 읽지 않는다
    assert _cn(prize="대상 150만원 1명") == "대상 150만원"
    assert _cn(prize="국립중앙박물관 키보드 ×1, 네이버페이 2천원 ×109") == "국립중앙박물관 키보드 외 1종"
    # 경품명이 없거나 실제 이름이 아니면 제목으로 대체
    assert _cn(prize=None, title="부산시보 다른그림 찾기 이벤트!") == "부산시보 다른그림 찾기"
    assert _cn(prize="선물 10명", title="걷기 챌린지 이벤트") == "걷기 챌린지"
    assert _cn(prize="", title="이벤트") == "이벤트"


def _pc(**kw):
    from collector.enrich import prize_cats
    return prize_cats({"title": "", **kw})


def test_prize_categories():
    assert _pc(prize="커피 쿠폰 100명")[0] == ["coffee", "gifticon"]  # 커피 쿠폰은 커피에서 찾을 수 있다
    assert _pc(prize="투썸플레이스 아메리카노 30명") == (["coffee"], "coffee")
    assert _pc(prize="네이버페이 2만원권 33명") == (["gift"], "gift")
    assert _pc(prize="올리브영 1만원권 25명") == (["beauty", "gift"], "beauty")
    assert _pc(prize="강원 리조트 숙박권 30박 1명") == (["travel"], "travel")
    assert _pc(prize="스탠리 텀블러 5명") == (["life"], "life")
    assert _pc(prize="BHC 치킨 기프티콘 3명") == (["food", "gifticon"], "food")
    assert _pc(prize="생크림 케이크")[0] == ["food"]  # '크림'이 들어가도 뷰티가 아니다
    assert _pc(prize="핸드크림 세트")[0] == ["beauty"]
    # 여러 경품은 복수 카테고리, 대표는 첫 경품
    cats, main = _pc(prize="에어팟 1명 11명", prizeAll=["에어팟 1명", "메가커피 아메리카노 10명"], elec=["audio"])
    assert cats == ["elec", "coffee"] and main == "elec"
    cats, main = _pc(prize="네이버페이 1만원 외", prizeAll=["네이버페이 1만원 3명", "에어팟 1명"], elec=["audio"])
    assert "elec" in cats and main == "gift"
    # 확인되지 않으면 기타, 체험단 원고료는 경품이 아니다
    assert _pc(prize=None) == (["etc"], "etc")
    assert _pc(prize="영화예매권 10명") == (["etc"], "etc")
    assert _pc(prize="원고료 10,000 포인트 (체험 제공)") == (["etc"], "etc")


def test_no_old_brand_in_site_source():
    for rel in ("web/template.html", "README.md", "redirect/index.html", "web/assets/site.webmanifest"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert "틈틈" not in text and "줍줍" not in text, rel
    tpl = (ROOT / "web/template.html").read_text(encoding="utf-8")
    assert "티끌모아 티끌" in tpl and "__SITE_URL__assets/og.png" in tpl and tpl.count("/*__DATA__*/") == 1
    assert 'class="ai-feed"' in tpl and "AI용 최적 피드: " in tpl and "practical_nationwide.json" in tpl
    llms = (ROOT / "web/llms.txt").read_text(encoding="utf-8")
    assert llms.startswith("AI용 최적 피드: __SITE_URL__feed/work/practical.json\n")
    assert "practical_nationwide.json" in llms.split("\n", 2)[1] and "README.md" in llms.split("\n", 2)[1]
    assert 'class="mk"' in tpl and not re.search(r'class="mk"[^>]*>\s*티\s*<', tpl)  # 로고 배지가 첫 글자를 한 번 더 보여 '티티끌'이 되지 않는다
    assert 'localStorage' in tpl and '"tt-fav"' in tpl and '"tt-done"' in tpl  # 저장 기록 호환


def test_card_name_more():
    assert _cn(prize="스타벅스 아메리카노.. 30명") == "스타벅스 아메리카노"  # 온전한 낱말에서 끊긴 경우
    assert _cn(prize="메가커피 달콤한 하.. 20명") == "메가커피 달콤한 하…"
    assert _cn(prize="30명을 무작위로 선정해 1만원 상당의 모바일 문화상품권을 드립니다.") == "1만원 상당의 모바일 문화상품권"


def test_truncated_prize_restored_on_merge():
    db = {"events": {"ki-1": {"id": "ki-1", "title": "커피 받자 퀴즈 이벤트", "org": "기관", "end": "2026-12-01", "url": "https://i.example/1",
                              "prize": "스타벅스 아메리카노.. 30명", "cand": True, "tags": [], "srcUrls": []}}}
    ev = {"id": "eh-1", "title": "커피 받자 퀴즈 이벤트", "org": "기관", "end": "2026-12-01", "url": "https://www.eventhouse.kr/site/view.php?no=1",
          "prize": "스타벅스 아메리카노 T 기프티콘 30명", "tags": [], "cand": True}
    P.merge(db, ev, "2026-11-09", {"added": 0, "merged": 0})
    assert db["events"]["ki-1"]["prize"] == "스타벅스 아메리카노 T 기프티콘 30명"
    assert db["events"]["ki-1"]["url"] == "https://i.example/1"  # 원문 링크는 유지


def test_original_replaces_aggregator_link_only():
    db = {"events": {"eh-1": {"id": "eh-1", "title": "커피 받자 퀴즈 이벤트", "org": "기관", "end": "2026-12-01", "url": "https://www.eventhouse.kr/site/view.php?no=1",
                              "prize": "커피", "cand": True, "tags": ["원문 미확인"], "srcUrls": []}}}
    P.merge(db, {"id": "ki-1", "title": "커피 받자 퀴즈 이벤트", "org": "기관", "end": "2026-12-01", "url": "https://blog.example/9", "prize": "커피", "tags": []}, "2026-11-09", {"added": 0, "merged": 0})
    e = db["events"]["eh-1"]
    assert e["url"] == "https://blog.example/9" and "원문 미확인" not in e["tags"]


def test_adopt_known_originals():
    from collector import backfill as B
    mk = lambda **k: {"id": "x", "status": "active", "src": "ek", "url": "https://events.kr/event.php?id=1", "tags": ["원문 미확인"], "srcUrls": ["https://events.kr/event.php?id=1"], "title": "t", **k}
    db = {"events": {"a": mk(rawText="자세히 https://www.instagram.com/p/AAA/ 참고")}}
    assert B.adopt_known_originals(db) == 1 and db["events"]["a"]["url"] == "https://www.instagram.com/p/AAA/"
    two = {"events": {"a": mk(rawText="https://a.example/1 그리고 https://b.example/2")}}
    assert B.adopt_known_originals(two) == 0 and "events.kr" in two["events"]["a"]["url"]  # 여러 개면 추측하지 않음
    none = {"events": {"a": mk(rawText="링크 없음")}}
    assert B.adopt_known_originals(none) == 0
    eh = {"events": {"a": mk(src="eh", url="https://www.eventhouse.kr/site/view.php?no=1", rawText="https://a.example/1")}}
    assert B.adopt_known_originals(eh) == 0


class _NoNet:
    count = 0


def test_fill_prizes(monkeypatch):
    from collector import backfill as B
    pages = {"https://city.example/1": "안내\n30명을 무작위로 선정해 1만원 상당의 모바일 문화상품권을 드립니다.\n당첨자 발표는 12월",
             "https://city.example/2": "※ 상품권 및 네이버페이 등은 10일 내 모바일로 전송됩니다.\n경품은 사정에 따라 변경될 수 있습니다."}
    called = []
    monkeypatch.setattr(B, "_page_text", lambda f, u: called.append(u) or pages[u])
    mk = lambda i, **k: {"id": i, "status": "active", "title": "제목", "prize": None, "url": "https://city.example/9", "end": "2026-12-01", **k}
    db = {"events": {
        "body": mk("body", rawText="경품: 스타벅스 아메리카노 10명"),
        "title": mk("title", title="강의 보고 네이버페이 3만P 받기! 교육 이벤트"),
        "page": mk("page", url="https://city.example/1"),
        "notice": mk("notice", url="https://city.example/2"),
        "insta": mk("insta", url="https://www.instagram.com/p/AAA/"),
        "vague": mk("vague", prize="선물 10명", url="https://www.instagram.com/p/BBB/"),
        "keep": mk("keep", prize="치킨 쿠폰 3명", url="https://city.example/3"),
    }}
    r = B.fill_prizes(db, "2026-11-09", {"min_interval_sec": 0})
    ev = db["events"]
    assert ev["body"]["prize"] == "스타벅스 아메리카노 10명" and ev["body"]["prizeFrom"] == "본문"
    assert ev["title"]["prize"] == "네이버페이 3만P" and ev["title"]["prizeFrom"] == "제목"
    assert "문화상품권" in ev["page"]["prize"] and ev["page"]["prizeFrom"] == "공지"
    assert ev["notice"]["prize"] is None  # 유의사항 문장은 경품이 아니다
    assert ev["insta"]["prize"] is None and "https://www.instagram.com/p/AAA/" not in called  # 읽지 않는 곳
    assert ev["vague"]["prize"] == "선물 10명" and ev["keep"]["prize"] == "치킨 쿠폰 3명"
    assert r["page"] == 1 and r["text"] == 1 and r["title"] == 1
    before = len(called)
    B.fill_prizes(db, "2026-11-10", {"min_interval_sec": 0})
    assert len(called) == before  # 7일 안에는 같은 페이지를 다시 읽지 않는다


def test_org_priority():
    from collector import backfill as B
    assert B.is_priority("%EA%B5%AD%EB%AF%BC%EC%97%B0%EA%B8%88..", ["국민연금공단"])
    assert not B.is_priority("삼성", ["국민연금공단"]) and not B.is_priority("가", ["가나다"])


def test_prize_sentence_cleanup():
    assert _cn(prize="매주 20명을 추첨하여 커피 쿠폰을 드려요.") == "커피 쿠폰"
    assert _cn(prize="추첨을 통해 100명에게 커피 기프티콘을 드립니다.") == "커피 기프티콘"
    assert _cn(prize="스탬프 2개 이상: 노모어피자 5만원권 40명") == "노모어피자 5만원권"
    assert _cn(prize="20,000원 모바일 온누리 상품권회차당 25명 · 아이스 아메리카노 회차당 50명") == "20,000원 모바일 온누리 상품권 외 1종"
    assert _cn(prize="보험 1:1 무료 컨설팅 1회") == "보험 1:1 무료 컨설팅 1회"  # 시간·비율의 콜론은 건드리지 않는다


def test_restore_truncated(monkeypatch):
    from collector import backfill as B
    from collector.sources import aggregators as A
    rows = [("1", "[ 재단 ] 기숙사 다섯글자 댓글로 커피 노리자 이벤트!! 20", {"경품내역": "메가커피 달콤한 하루 세트-20명"}, None),
            ("2", "[ 다른곳 ] 완전히 다른 이벤트입니다 20", {"경품내역": "메가커피 달콤한 간식-20명"}, None)]
    calls = []
    monkeypatch.setattr(A, "_eh_rows", lambda f, u: calls.append(u) or rows)
    mk = lambda **k: {"status": "active", "title": "기숙사 다섯글자 댓글로 커피 노리자 이벤트!!", "prize": "메가커피 달콤한 하.. 20명", **k}
    db = {"events": {"ok": mk(), "other": mk(title="아무 관련 없는 퀴즈 제목입니다"), "diff": mk(prize="스타벅스 디저트 세.. 10명"), "many": mk(prizeAll=["a", "b"])}}
    r = B.restore_truncated(db, "2026-11-09", {"eh_search_interval_sec": 0})
    ev = db["events"]
    assert ev["ok"]["prize"] == "메가커피 달콤한 하루 세트 20명" and ev["ok"]["prizeFrom"] == "복원"
    assert ev["other"]["prize"].endswith(".. 10명") is False and ".." in ev["other"]["prize"]  # 제목이 다르면 그대로
    assert ".." in ev["diff"]["prize"] and ".." in ev["many"]["prize"]
    assert r == {"checked": 3, "restored": 1, "err": 0}
    n = len(calls)
    B.restore_truncated(db, "2026-11-10", {"eh_search_interval_sec": 0})
    assert len(calls) == n  # 7일 안에는 다시 검색하지 않는다


def test_status_expiry():
    db = {"events": {}}
    st = {"added": 0, "merged": 0}
    old = ev("지난 이벤트", "https://a.kr/old", end="2026-10-20")
    noend = ev("2026년 9월 퀴즈 이벤트", "https://a.kr/m", end=None)
    live = ev("진행 이벤트", "https://a.kr/live", end="2026-11-30")
    for x in (old, noend, live):
        P.merge(db, x, "2026-10-27", st)
    P.update_status(db, "2026-10-27", {})
    s = {e["title"]: e["status"] for e in db["events"].values()}
    # 마감일 미상은 제목에 지난 달이 있어도 임의로 종료하지 않는다
    assert s == {"지난 이벤트": "ended", "2026년 9월 퀴즈 이벤트": "active", "진행 이벤트": "active"}


def test_status_kst_boundaries_and_no_reactivation():
    today = "2026-11-09"
    db = {"events": {k: {"id": k, "title": k, "end": v, "status": "active", "tags": [], "reasons": []} for k, v in
                     {"어제": "2026-11-08", "오늘": "2026-11-09", "미래": "2026-11-30", "미상": None}.items()}}
    db["events"]["종료유지"] = {"id": "종료유지", "title": "x", "end": "2026-12-31", "status": "ended", "tags": [], "reasons": []}
    db["events"]["미상종료"] = {"id": "미상종료", "title": "y", "end": None, "status": "ended", "lastSeen": today, "tags": [], "reasons": []}
    P.update_status(db, today, {})
    assert {k: e["status"] for k, e in db["events"].items()} == {
        "어제": "ended", "오늘": "active", "미래": "active", "미상": "active", "종료유지": "ended", "미상종료": "ended"}
    # 종료된 이벤트가 다시 수집돼도 되살아나지 않는다
    st = {"added": 0, "merged": 0}
    again = ev("x 다시 수집", "https://a.kr/again")
    db["events"]["종료유지"]["url"] = "https://a.kr/again"
    db["events"]["종료유지"]["srcUrls"] = ["https://a.kr/again"]
    assert P.merge(db, again, today, st) == "종료유지"
    P.update_status(db, today, {})
    assert db["events"]["종료유지"]["status"] == "ended"


def test_normalize_dates():
    from collector.common import norm_date
    assert norm_date("2026.11.20") == "2026-11-20"
    assert norm_date("2026/1/5") == "2026-01-05"
    assert norm_date("2026년 11월 20일") == "2026-11-20"
    assert norm_date("26. 10. 29.") == "2026-10-29"
    assert norm_date("상시") is None and norm_date("11월 말") is None
    db = {"events": {"a": {"id": "a", "title": "t", "end": "상시", "status": "active", "tags": [], "reasons": []}}}
    P.normalize_dates(db)
    P.update_status(db, "2026-11-09", {})
    assert db["events"]["a"]["end"] is None and db["events"]["a"]["endRaw"] == "상시" and db["events"]["a"]["status"] == "active"


def test_form_extraction():
    from collector import forms as F
    d, s = F.candidates('참여: form.naver.com/response/AbC-1, <a href="https://docs.google.com/forms/d/e/1FAIpQ/viewform?usp=sf&amp;x=1">폼</a>')
    assert d == ["https://form.naver.com/response/AbC-1", "https://docs.google.com/forms/d/e/1FAIpQ/viewform"]
    d, s = F.candidates("설문 moaform.com/q/Xy12). 또는 https://abc.smore.im/form/QwEr1!")
    assert d == ["https://moaform.com/q/Xy12", "https://abc.smore.im/form/QwEr1"]
    d, s = F.candidates("https://answer.moaform.com/answers/EB4mmn https://smore.im/quiz/dRRyJFyC2Y")
    assert d == ["https://answer.moaform.com/answers/EB4mmn", "https://smore.im/quiz/dRRyJFyC2Y"]
    d, s = F.candidates("https://forms.gle/AAA https://forms.gle/AAA naver.me/5AuSucrk.")
    assert d == [] and s == ["https://forms.gle/AAA", "https://naver.me/5AuSucrk"]
    # 편집 화면 주소, 다른 사이트에 끼어든 글자는 폼이 아니다
    assert F.candidates("https://docs.google.com/forms/d/1U9U/edit")[0] == []
    assert F.candidates("https://example.com/naver.me/abc notforms.gle/abc") == ([], [])
    assert F.candidates("?go=https%3A%2F%2Fforms.gle%2FBBB")[1] == ["https://forms.gle/BBB"]
    assert F.pick("링크 없음", []) == (None, [])
    # 긴 주소 폼이 있으면 단축 링크보다 우선
    assert F.pick("naver.me/a form.naver.com/response/b", [])[0] == "https://form.naver.com/response/b"


def test_short_link_verification():
    from collector import forms as F

    class R:
        def __init__(self, code, loc=None):
            self.status_code, self.headers = code, {"Location": loc} if loc else {}

    class Fake:
        routes = {"https://naver.me/form": R(302, "https://form.naver.com/response/ok"),
                  "https://naver.me/blog": R(302, "https://blog.naver.com/x/1"),
                  "https://forms.gle/g": R(302, "https://docs.google.com/forms/d/e/ID/viewform?usp=send_form")}

        def get(self, url, **kw):
            if url == "https://naver.me/down":
                raise RuntimeError("timeout")
            return self.routes[url]

    c, f, t = {}, Fake(), "2026-11-09"
    assert F.resolve_short(f, "https://naver.me/form", c, t) == ("https://form.naver.com/response/ok", "form")
    assert F.resolve_short(f, "https://forms.gle/g", c, t) == ("https://docs.google.com/forms/d/e/ID/viewform", "form")
    assert F.resolve_short(f, "https://naver.me/blog", c, t) == (None, "not_form")
    assert F.resolve_short(f, "https://naver.me/down", c, t) == (None, "unverified")  # 확인 못 하면 폼으로 확정하지 않는다
    assert F.pick("naver.me/blog", [], lambda u: F.resolve_short(f, u, c, t)) == (None, [])
    assert F.pick("naver.me/down", [], lambda u: F.resolve_short(f, u, c, t)) == (None, ["https://naver.me/down"])


def _rs(**kw):
    from collector.restrict import classify
    return classify({"title": "", "tags": [], **kw})


def test_restriction():
    assert _rs(title="부산시민만 참여 가능")[0] is True
    assert _rs(title="부산 여행 댓글 이벤트, 전국 누구나 참여")[0] is False
    assert _rs(needs=["매장 방문 필수"])[0] is True
    assert _rs(title="매장 방문 없이 온라인 참여")[0] is False
    assert _rs(who="통영시민 대상")[0] is True
    assert _rs(who="제주도민 한정")[0] is True
    assert _rs(needs=["관내 주민 한정"])[0] is True
    assert _rs(needs=["지역 거주자만 참여"])[0] is True
    assert _rs(needs=["주민등록상 거주자"])[0] is True
    assert _rs(needs=["실물 영수증 제출 필수"])[0] is True
    assert _rs(needs=["방문 인증 필수"])[0] is True
    assert _rs(needs=["현장 구매 필수"])[0] is True
    assert _rs(steps=["행사장 방문", "인증샷 업로드"])[0] is True
    # 부정 표현·시설 이름·거주 무관은 제한이 아니다
    assert _rs(who="제주어에 관심 있는 누구나라고 공지; 제주 거주 필수라고 안내하지 않음")[0] is False
    assert _rs(title="부산시민공원 사진 공모 퀴즈")[0] is False
    assert _rs(needs=["부산시민이 아니어도 참여 가능"])[0] is False
    assert _rs(needs=["홈페이지 방문 후 댓글"])[0] is False
    # 불확실하면 확정하지 않고 검토 대상(None)
    assert _rs(title="양산시민과 함께하는 퀴즈")[0] is None
    assert _rs(title="현장 이벤트 안내")[0] is None
    assert _rs(needs=["부산시민 한정 경품", "전국 누구나 댓글 참여"])[0] is None
    assert _rs(who="공지는 '시민'이라는 표현을 쓰나 인천시민 한정인지는 미확인")[0] is None
    assert _rs(title="전북사랑도민증 소문내고 특산품 받자 이벤트")[0] is False
    assert _rs(steps=["시장 방문", "SNS 소개글 게시"])[0] is True
    assert _rs(steps=["누리집 방문", "설문 제출"])[0] is False
    assert _rs(src="rn", title="[경북/경산시] 미순할머니순대족발 체험단")[0] is True
    assert _rs(src="rn", title="[재택] 에어팟 프로 3 체험단")[0] is False
    # 수집기 표시
    assert _rs(tags=["방문 필요"])[0] is True and _rs(tags=["지역 한정"])[0] is True


def test_post_date_pulls_shifted_year_back_to_ended():
    from collector.cleanup import close_shifted
    from collector.common import instagram_posted
    assert instagram_posted("https://www.instagram.com/p/DQ-tORpkmXU/") == dt.date(2025, 11, 13)
    old = {"id": "old", "status": "active", "title": "댓글 경품이벤트!!", "url": "https://www.instagram.com/p/DQ-tORpkmXU/",
           "srcUrls": [], "start": "2026-11-13", "end": "2026-11-20", "announce": "2026-11-25", "rawText": ""}
    live = {"id": "live", "status": "active", "title": "댓글 경품이벤트!!", "url": "https://www.instagram.com/p/DfgGB3tRfCq/",
            "srcUrls": [], "start": "2026-11-09", "end": "2026-11-30", "rawText": ""}
    body = {"id": "body", "status": "active", "title": "퀴즈 이벤트", "url": "https://city.example/1", "srcUrls": [],
            "start": "2026-11-01", "end": "2026-11-16", "rawText": "참여 기간 2025.11.16 까지"}
    early = {"id": "early", "status": "active", "title": "2025년 결산 이벤트", "url": "https://city.example/2", "srcUrls": [],
             "end": "2026-02-10", "rawText": ""}
    db = {"events": {x["id"]: x for x in (old, live, body, early)}}
    r = close_shifted(db, "2026-11-16")
    assert old["status"] == "ended" and old["end"] == "2025-11-20" and old["start"] == "2025-11-13"
    assert live["status"] == "active" and live["end"] == "2026-11-30"  # 올해 게시물은 그대로
    assert body["status"] == "ended" and body["end"] == "2025-11-16"
    assert early["status"] == "active"  # 연초의 전년도 결산은 지난 행사가 아니다
    assert r["ended"] == 2


def test_same_form_id_is_one_event():
    from collector.cleanup import dedupe_forms, form_key
    assert form_key("https://form.naver.com/response/AbC?from=x") == "naver:AbC"
    assert form_key("https://docs.google.com/forms/d/e/FORMID/viewform?usp=sf") == "google:FORMID"
    assert form_key("https://naver.me/abcd") is None
    a = {"id": "a", "status": "active", "form_url": "https://form.naver.com/response/AbC", "cand": True, "url": "https://a.example/1", "srcUrls": [], "firstSeen": "2026-11-01"}
    b = {"id": "b", "status": "ended", "form_url": "https://form.naver.com/response/AbC", "cand": False, "url": "https://b.example/2", "srcUrls": ["https://b.example/2"], "firstSeen": "2026-10-01"}
    assert dedupe_forms({"events": {"a": a, "b": b}}) == 1
    assert a["status"] == "active" and "https://b.example/2" in a["srcUrls"]
    assert b["status"] == "merged" and b["excluded"] == "a"
    assert any(s.get("url") == "https://b.example/2" for s in a["sources"])
    # 같은 유튜브 영상·구글 폼 아이디(쿼리만 다름)도 한 건
    from collector.cleanup import event_key, post_key
    assert form_key("https://docs.google.com/forms/d/e/FORMID/edit") == "google:FORMID"
    assert post_key("https://youtu.be/abcdefghijk?si=1") == "youtube:abcdefghijk"
    assert post_key("https://www.youtube.com/watch?v=abcdefghijk") == "youtube:abcdefghijk"
    y1 = {"id": "y1", "status": "active", "url": "https://www.youtube.com/watch?v=abcdefghijk", "src": "yv", "srcUrls": [], "firstSeen": "2026-12-01", "cand": True}
    y2 = {"id": "y2", "status": "active", "url": "https://youtu.be/abcdefghijk", "src": "zz", "srcUrls": [], "firstSeen": "2026-12-01", "cand": True}
    assert event_key(y1) == event_key(y2) == "youtube:abcdefghijk"
    assert dedupe_forms({"events": {"y1": y1, "y2": y2}}) == 1
    assert y2["status"] == "merged" and any(s.get("src") == "zz" for s in y1["sources"])


def test_eventhouse_go4_redirect_is_the_form():
    from collector import forms as F

    class R:
        def __init__(self, code, loc=None):
            self.status_code, self.headers = code, {"Location": loc} if loc else {}

    class Fake:
        def get(self, url, **kw):
            if "fgo.php" in url and "go=4" in url:
                return R(302, "https://naver.me/AbCdEfGh")
            if url == "https://naver.me/AbCdEfGh":
                return R(302, "https://docs.google.com/forms/d/e/REALID/viewform")
            raise AssertionError(url)

    final, st = F.resolve_short(Fake(), "https://www.eventhouse.kr/site/fgo.php?fnum=320272&go=4", {}, "2026-11-16")
    assert st == "form" and final == "https://docs.google.com/forms/d/e/REALID/viewform"

    class Chain:
        def get(self, url, **kw):
            return {
                "https://www.eventhouse.kr/site/fgo.php?fnum=9&go=4": R(302, "https://m.site.naver.com/2hf30"),
                "https://m.site.naver.com/2hf30": R(308, "https://forms.gle/abcDEF"),
                "https://forms.gle/abcDEF": R(302, "https://docs.google.com/forms/d/e/FROMNAVER/viewform"),
            }[url]

    final, st = F.resolve_short(Chain(), "https://www.eventhouse.kr/site/fgo.php?fnum=9&go=4", {}, "2026-11-16")
    assert st == "form" and final.endswith("/FROMNAVER/viewform")


def test_struck_period_is_not_next_year():
    from lxml import html as H
    from collector.sources import aggregators as A
    page = """<div class='g' id='1'><b> ● [기관] 지난 퀴즈 이벤트!!</b></div><div class='gsub'>
    <p>ㆍ응모번호ㆍ 홈페이지 12345-001</p><p>ㆍ경품내역ㆍ커피-10명</p>
    <p>ㆍ응모기간ㆍ<strike>12/01~ 12/20 (12/25)</strike></p>
    <p>ㆍ응모주소ㆍ<a href='https://city.example/old'>응모주소</a></p></div>"""
    events, skipped, seen = [], {}, []
    assert A._kor_page(H.fromstring("<div>" + page + "</div>"), {}, events, skipped, seen) == 1
    assert events[0]["forceEnded"] is True and events[0]["end"].startswith("2025-12-")
    # 게시일이 있으면 그 해로 맞춰 이미 지난 행사는 진행 중으로 돌아오지 않는다
    pub = "https://www.instagram.com/p/DQ-tORpkmXU/"
    page2 = page.replace("https://city.example/old", pub).replace("12/01~ 12/20 (12/25)", "11/13~ 11/20 (11/25)")
    events = []
    assert A._kor_page(H.fromstring("<div>" + page2 + "</div>"), {}, events, skipped, seen) == 1
    assert events == []


def test_yuvent_and_public_blog_keep_direct_links():
    from collector.sources import open_sources as S
    # 날짜를 고정하면 그날이 지나 마감 처리돼 테스트가 깨진다(11-28 수집 중단). 오늘 기준 상대 날짜로 쓴다.
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date()
    pub = today - dt.timedelta(days=3)
    end1 = today + dt.timedelta(days=10)
    end2 = today + dt.timedelta(days=14)
    pub_z = f"{pub.isoformat()}T01:00:00.000Z"
    pub_k = f"{pub.isoformat()}T11:01:33+09:00"
    ev, why = S._yuvent_item({
        "id": "y1", "title": "구독자 경품 이벤트", "youtubeVideoId": "abc",
        "videoUrl": "https://www.youtube.com/watch?v=abc",
        "description": f"{end1.month}월 {end1.day}일까지 댓글 추첨. 응모 https://form.naver.com/response/AbC12",
        "publishedAt": pub_z, "endDate": None,
        "channel": {"name": "채널"},
    })
    assert ev and ev["url"].endswith("v=abc") and ev["form_url"].endswith("/AbC12") and ev["end"] == end1.isoformat(), why
    entry = {"title": {"$t": f"{end2.month}월 {end2.day}일 18시 마감｜국립중앙도서관 설문 이벤트｜커피 100명"},
             "published": {"$t": pub_k},
             "category": [{"term": "국립중앙도서관"}, {"term": "설문조사 이벤트"}],
             "link": [{"rel": "alternate", "href": "https://gonggongevent.blogspot.com/2026/11/x.html"}],
             "content": {"$t": '<a href="https://form.naver.com/response/Zz9">참여</a> <a href="https://www.youtube.com/watch?v=vid1">영상</a>'}}
    ev, why = S._gg_item(entry)
    assert ev and ev["form_url"].endswith("/Zz9") and "youtube.com" in ev["url"] and ev["end"] == end2.isoformat() and ev["endTime"] == "18:00", why
    ig = dict(entry, content={"$t": '<a href="https://www.instagram.com/nationallibraryofkorea/p/DfgGB3tRfCq/">원문</a>'})
    ev, why = S._gg_item(ig)
    assert ev and "/p/DfgGB3tRfCq" in ev["url"], why
    old = dict(entry, title={"$t": "4월 2일 마감｜작년 퀴즈 이벤트｜커피 10명"}, published={"$t": "2025-04-01T09:00:00+09:00"})
    assert S._gg_item(old)[0] is None  # 게시일 해로 보면 이미 끝났다


def test_safety_abort(tmp_path, monkeypatch):
    # 진행 중 건수가 절반 아래로 줄면 db.json을 쓰지 않고 2를 돌려준다
    monkeypatch.setattr(P, "DATA", tmp_path)
    monkeypatch.setattr(P, "CONFIG", tmp_path / "none.json")
    monkeypatch.setattr(P, "SOURCES", {})
    events = {f"x{i}": {"id": f"x{i}", "title": f"t{i}", "url": f"https://a.kr/{i}", "status": "active",
                        "end": "2026-10-01" if i < 30 else "2099-01-01", "tags": [], "reasons": []} for i in range(40)}
    P.dump(tmp_path / "db.json", {"events": events})
    before = (tmp_path / "db.json").read_text(encoding="utf-8")
    assert P.main(["--force", "--no-links"]) == 2
    assert (tmp_path / "db.json").read_text(encoding="utf-8") == before


if __name__ == "__main__":
    import pytest
    sys.exit(pytest.main([__file__, "-q"]))



def test_eventhouse_number_moved_to_data_attribute():
    """11-20 이벤트하우스가 글 번호를 href='#' + data-event-no로 옮겨 수집이 멈췄던 문제."""
    from lxml import html as H
    from collector.sources import aggregators as A
    new = H.fromstring("""<div class='list_row' onclick="site_go('d1',320746,0);"><div class='list_no'><a href='#' class='eh-number-popup' data-event-no='320746'>814</a></div></div>""")
    old = H.fromstring("""<div class='list_row'><div class='list_no'><a href='view.php?no=319574'>1</a></div></div>""")
    click = H.fromstring("""<div class='list_row' onclick="site_go('d1', 300001, 0);"><div class='list_no'><a href='#'>1</a></div></div>""")
    none = H.fromstring("""<div class='list_row'><div class='list_no'><a href='#'>1</a></div></div>""")
    assert A._eh_no(new) == "320746" and A._eh_no(old) == "319574" and A._eh_no(click) == "300001" and A._eh_no(none) is None


def _arch_db():
    e = lambda i, st, end, **k: {"id": i, "status": st, "end": end, "title": i, "url": "https://a.example/" + i, **k}
    return {"events": {
        "old": e("old", "ended", "2026-11-01"), "recent": e("recent", "ended", "2026-11-21"), "live": e("live", "active", "2026-11-30"),
        "noend_old": e("noend_old", "ended", None, lastSeen="2026-10-01"), "noend_new": e("noend_new", "ended", None, lastSeen="2026-11-20"),
        "merged": e("merged", "merged", "2026-10-01"), "oldlive": e("oldlive", "active", "2026-10-01"),
    }}


def test_archive_moves_old_ended_without_loss(tmp_path):
    import json
    from collector import cleanup as C
    db = _arch_db()
    state = {"shortlinks": {"https://bit.ly/a": {"at": "2026-10-01"}, "https://bit.ly/b": {"at": "2026-11-20"}}, "alias": {"x-1": "old", "y-1": "live"}}
    vstore = {"events": {"old": {}, "live": {}, "recent": {}, "gone": {}}, "history": {"old": [{"field": "x"}]}}
    before = {k: dict(v) for k, v in db["events"].items()}
    r = C.archive_ended(db, state, vstore, "2026-11-22", tmp_path)
    assert set(db["events"]) == {"recent", "live", "noend_new", "merged", "oldlive"}  # 진행 중·최근 종료·병합 기록은 남긴다
    files = sorted(p.name for p in tmp_path.glob("*.json"))
    arch = {k: v for p in tmp_path.glob("*.json") for k, v in json.loads(p.read_text(encoding="utf-8"))["events"].items()}
    assert files == ["ended-2026-10.json", "ended-2026-11.json"] and set(arch) == {"old", "noend_old"}
    assert arch["old"] == before["old"] and arch["noend_old"] == before["noend_old"]  # 내용 그대로 보관
    assert set(vstore["events"]) == {"live"} and vstore["history"] == {"old": [{"field": "x"}]}  # 이력은 남긴다
    assert set(state["shortlinks"]) == {"https://bit.ly/b"} and state["alias"] == {"y-1": "live"}
    assert r["archived"] == 2 and r["verify_pruned"] == 3 and r["shortlinks_pruned"] == 1 and r["alias_pruned"] == 1
    assert [row["end"] for row in C.site_ended_rows(
        [{"end": "2026-11-21"}, {"end": "2026-11-20"}, {"end": ""}], "2026-11-22")] == ["2026-11-21"]
    # 다시 실행해도 보관 파일은 그대로(중복·유실 없음), 이후 보관분은 같은 달 파일에 합쳐진다
    db["events"]["recent"]["end"] = "2026-11-02"
    C.archive_ended(db, state, vstore, "2026-11-22", tmp_path)
    arch2 = {k: v for p in tmp_path.glob("*.json") for k, v in json.loads(p.read_text(encoding="utf-8"))["events"].items()}
    assert set(arch2) == {"old", "noend_old", "recent"}
    got = C.load_archive(tmp_path, "2026-10-15")
    assert {e["id"] for e in got} == {"old", "recent"}  # 최근 60일 등 기간으로 골라 읽기


def test_archive_never_touches_active(tmp_path):
    from collector import cleanup as C
    db = {"events": {"a": {"id": "a", "status": "active", "end": "2020-01-01"}}}
    C.archive_ended(db, {}, {"events": {}}, "2026-11-22", tmp_path)
    assert "a" in db["events"] and not list(tmp_path.glob("*.json"))



def test_eventhouse_ajax_list_rows():
    """상세가 비동기로 바뀐 목록: 목록 줄의 참여 방식·마감일·당첨자 수만 쓰고 경품명은 지어내지 않는다."""
    import datetime as dt
    from collector.sources import aggregators as A
    from lxml import html as H
    end = dt.date.today() + dt.timedelta(days=10)
    page = f"""<html><head><meta charset='utf-8'></head><body>
    <div class='list_row' onclick="site_go('d1',320710,0);"><div class='list_no'><a href='#' data-event-no='320710'>811</a></div>
    <div class='list_cates'>설문/투표 </div><div class='list_subject' id='sj4'><img src='./img/list/list_1.gif'> [<strong>국립중앙도서관</strong>] 누리집 이용 만족도 설문조사하고 커피 받자 이벤트!! <sup title='당첨자수'> 100</sup></div>
    <div class='list_day'>{end.month:02}/{end.day:02}</div><div class='list_gift'>기프티콘</div></div><div class='list_detail eh-ajax-slot' id='d1' hidden></div>
    </body></html>""".encode("utf-8")

    class F:
        def doc(self, url, encoding=None):
            assert encoding == "utf-8"
            return H.fromstring(page.decode(encoding))

    rows = A._eh_rows(F(), "x")
    assert len(rows) == 1 and rows[0][0] == "320710" and rows[0][2]["응모형태"] == "설문/투표" and rows[0][2]["당첨자수"] == "100"
    events, seen, skipped = [], [], {}
    assert A._eh_add(*rows[0][:3], "web", dt.date.today(), events, seen, skipped)
    e = events[0]
    assert e["id"].startswith("eh-") and e["org"] == "국립중앙도서관" and e["end"] == end.isoformat() and e["kind"] == "설문"
    assert e["prize"] is None and e["count"] == 100 and "기프티콘" not in (e.get("prize") or "")  # 분류명(기프티콘)을 경품명으로 쓰지 않는다



def _cond(**k):
    from collector.conditions import conditions
    from collector.enrich import enrich
    base = {"id": "x", "title": "이벤트", "tags": [], "needs": [], "steps": [], "reasons": [], "kind": "기타", "url": "https://a.example/1"}
    return conditions(enrich({**base, **k}))


def test_steps_are_split_into_actions():
    from collector.conditions import steps
    st = steps({"steps": ["팔로우·좋아요·공유", "클리퍼 삼행시 댓글", "정보 폼제출", "인증샷 제출"]})
    assert [s["actions"] for s in st] == [["follow", "like", "share"], ["comment"], ["form"], ["proof"]]
    assert st[0]["order"] == 1 and st[1]["text"] == "클리퍼 삼행시 댓글"


def test_conditions_true_false_only_with_evidence():
    c = _cond(steps=["팔로우", "공백 빼고 10글자 응원 댓글"], url="https://www.instagram.com/p/A/")
    assert c["steps_known"] and c["follow_required"] is True and c["comment_required"] is True and c["share_required"] is False
    assert c["sns_account_required"] is True and c["sns_platforms"] == ["insta"]
    # 절차를 모르면 '없음'이 아니라 null
    c = _cond(steps=[])
    assert c["steps_known"] is False and c["follow_required"] is None and c["comment_required"] is None and c["one_entry_per_person"] is None
    assert c["login_required"] is None and c["personal_info"] is None


def test_conditions_details():
    c = _cond(needs=["다나와 회원 로그인 후 응모"], rawText="1인 1회 응모 가능. 이름, 연락처, 배송지 주소를 입력해 주세요. 만 14세 이상 참여",
              steps=["퀴즈 정답 입력"], tags=["로그인 필요"])
    assert c["login_required"] is True and c["one_entry_per_person"] is True and c["quiz"] is True
    assert c["personal_info"] == ["name", "phone", "address"] and c["eligibility"]["age"] == ["만14세이상"]
    assert _cond(rawText="이벤트 기간 동안 중복 응모 가능")["one_entry_per_person"] is False
    c = _cond(is_restricted=True, restriction_reason="서울 거주자만 참여", tags=["방문 필요"])
    assert c["eligibility"]["restricted"] is True and c["eligibility"]["reason"] == "서울 거주자만 참여" and c["visit_required"] is True
    assert "automation" not in " ".join(c)  # 자동 참여 금지 감지는 넣지 않는다(사용자 결정)


def test_feed_item_and_schema_rules():
    from collector import feed
    from collector.enrich import enrich
    e = enrich({"id": "eh-1", "title": "설문하고 커피 받자", "org": "기관", "tags": [], "needs": [], "steps": ["설문", "폼 제출"], "reasons": [], "kind": "설문",
                "url": "https://www.eventhouse.kr/site/view.php?no=1", "original_url": "https://org.example/n/1", "end": "2026-11-30", "endTime": "23:59",
                "prize": "스타벅스 아메리카노 10명", "count": 10, "verification_grade": "B", "candidate_url": "https://form.naver.com/response/X",
                "entry_type": "form", "verification_reason": "로그인 필요", "destination_checked": False, "src": "eh", "firstSeen": "2026-11-20"})
    meta = {"sources": [{"key": "eventhouse", "label": "이벤트하우스", "st": "on", "last": "2026-11-22T10:00:00+09:00"}, {"key": None, "label": "x", "st": "no"}]}
    fd = feed.build([e], meta, "https://changheo123.github.io/tikkeul/", "2026-11-22", "2026-11-22T11:00:00+09:00")
    x = fd["events"][0]
    assert fd["schema_version"] == "1.0" and fd["count"] == 1 and fd["schema_url"].endswith("data/feed.schema.json") and len(fd["sources"]) == 1
    assert x["entry"] == {"url": "https://form.naver.com/response/X", "type": "form", "grade": "B", "verified": False, "destination_checked": False, "reason": "로그인 필요"}
    assert x["notice_url"] == "https://org.example/n/1" and x["period"]["days_left"] == 8 and x["period"]["end_time"] == "23:59"
    assert x["prize"]["name"] and x["prize"]["winners"] == 10 and x["steps"][1]["actions"] == ["form"]
    req = feed.SCHEMA["properties"]["events"]["items"]["required"]
    assert all(k in x for k in req) and set(x["conditions"]) <= set(feed.SCHEMA["properties"]["events"]["items"]["properties"]["conditions"]["properties"])
    c = dict(e, verification_grade="C", candidate_url=None)
    assert feed.item(c, "2026-11-22")["entry"]["url"] is None  # C등급은 응모 주소를 싣지 않는다
