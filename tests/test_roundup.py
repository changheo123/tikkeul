# 네이버 검색만으로 들어온 글은 경품명과 직통 응모가 없으면 이벤트가 아니다
from collector import roundup, verify
from collector.sources import api_sources as S


def _ev(**kw):
    e = {"id": "nv-1", "src": "nv", "status": "active", "title": "2027 수능 수험생 할인 총정리",
         "url": "https://blog.naver.com/a/1", "prize": None, "form_url": None, "formLinks": []}
    e.update(kw)
    return e


def test_roundup_title_does_not_match_a_real_quiz_or_product():
    assert roundup.informational_title("2027년 무료 달력 신청 이벤트 총정리")
    assert roundup.informational_title("무료응모·경품 이벤트 모음 (12월)")
    assert roundup.informational_title("2026-12-06(일) 마감 경품이벤트 170건!!")
    assert roundup.informational_title("2027년 은행 달력 배부, 거래 고객만 받을까? 온라인 신청 3곳")
    assert not roundup.informational_title("미세먼지 초성퀴즈 2개 맞히고 커피 받자 이벤트")
    assert not roundup.informational_title("정리수납함 증정 이벤트")
    assert not roundup.informational_title("보건복지데이터포털 11월 퀴즈 이벤트 - 커피 기프티콘 100명")


def test_drop_nv_roundup_without_prize_or_direct_link():
    db = {"events": {"nv-1": _ev(verification_grade="A", entry_url="https://www.instagram.com/p/DgWz0Whzplp/")}}
    res = roundup.exclude_informational(db, "2026-12-05")
    e = db["events"]["nv-1"]
    assert res["excluded"] == 1 and e["status"] == "excluded" and e["excluded"] == roundup.REASON
    # 검증이 붙인 인스타 주소는 이 글의 직통 응모가 아니다
    assert e["entry_url"] == "https://www.instagram.com/p/DgWz0Whzplp/"


def test_keep_google_and_naver_forms_and_clear_fake_grade():
    form = "https://docs.google.com/forms/d/e/abc123/viewform"
    naver = "https://form.naver.com/response/KAE44iVO1pG"
    db = {"events": {
        "g": _ev(id="g", title="12월 여행 이벤트 총정리", entry_url=form, verification_grade="A"),
        "n": _ev(id="n", title="공공기관 설문 총정리", form_url=naver, verification_grade="B", candidate_url=naver),
    }}
    res = roundup.exclude_informational(db, "2026-12-05")
    assert res["excluded"] == 0 and res["capped"] == 2
    assert db["events"]["g"]["status"] == "active" and db["events"]["g"]["form_url"] == form
    assert db["events"]["g"]["verification_grade"] == "C" and db["events"]["g"]["entry_url"] is None
    assert db["events"]["n"]["status"] == "active" and db["events"]["n"]["form_url"] == naver
    assert db["events"]["n"]["verification_grade"] == "C"


def test_keep_prize_official_page_and_other_sources():
    db = {"events": {
        "p": _ev(id="p", title="스타벅스 프리퀀시 겨울 증정품 총정리", prize="스타벅스 아메리카노"),
        "o": _ev(id="o", title="서울시 행사 총정리", url="https://www.seoul.go.kr/event/1"),
        "eh": _ev(id="eh", src="eh", title="경품 이벤트 모음"),
    }}
    roundup.exclude_informational(db, "2026-12-05")
    assert all(e["status"] == "active" for e in db["events"].values())


def test_restore_when_a_form_appears_later():
    e = _ev(status="excluded", excluded="정보성 글")
    db = {"events": {"nv-1": e}}
    assert roundup.exclude_informational(db, "2026-12-05")["restored"] == 0
    e["form_url"] = "https://form.naver.com/response/KAE44iVO1pG"
    assert roundup.exclude_informational(db, "2026-12-05")["restored"] == 1
    assert e["status"] == "active" and "excluded" not in e


def test_drop_single_event_title_without_prize_or_direct_link():
    e = _ev(title="전주 하계올림픽 응원 퀴즈 이벤트", url="https://cafe.naver.com/engmstudy/1")
    res = roundup.exclude_informational({"events": {"nv-1": e}}, "2026-12-05")
    assert res["excluded"] == 1 and e["status"] == "excluded"


def test_keep_when_another_source_or_alias_confirmed():
    titled = dict(title="전주 하계올림픽 응원 퀴즈 이벤트", url="https://blog.naver.com/a/1")
    by_source = _ev(id="nv-1", sources=[
        {"src": "nv", "url": "https://blog.naver.com/a/1"},
        {"src": "dk", "url": "https://ddalkak.work/events/1"},
    ], **titled)
    by_alias = _ev(id="nv-2", **titled)
    db = {"events": {"nv-1": by_source, "nv-2": by_alias}}
    res = roundup.exclude_informational(db, "2026-12-05", alias={"yv-abc": "nv-2"})
    assert res["excluded"] == 0
    assert by_source["status"] == "active" and by_alias["status"] == "active"


def test_paid_exclusion_is_not_restored():
    e = _ev(status="excluded", excluded="유료 조건", title="에어팟 증정 이벤트")
    roundup.exclude_informational({"events": {"nv-1": e}}, "2026-12-05")
    assert e["status"] == "excluded" and e["excluded"] == "유료 조건"


def test_verify_roundup_stays_c_without_fetching():
    e = _ev(verification_grade="A", entry_url="https://www.instagram.com/p/AAA/")

    class F:
        def get(self, *a, **k):
            raise AssertionError("정보성 글은 페이지를 열지 않는다")

    rec = verify.Checker(F(), "2026-12-05", {}).verify(e)
    assert rec["verification_grade"] == "C" and rec["verification_code"] == "info_roundup" and rec["entry_url"] is None


def test_cached_grade_a_is_not_reapplied(monkeypatch):
    e = _ev()
    db = {"events": {"nv-1": e}}
    store = {"events": {"nv-1": {"verification_grade": "A", "entry_url": "https://www.instagram.com/p/AAA/",
                                 "entry_type": "instagram", "candidate_url": None, "original_url": e["url"],
                                 "verification_status": "verified", "verification_reason": "공식 공지",
                                 "last_checked_at": "2026-12-05"}}}
    verify.run(db, store, "2026-12-05", {"verify_pages_per_run": 0})
    assert e["verification_grade"] == "C" and e["entry_url"] is None
    assert store["events"]["nv-1"]["verification_grade"] == "C"


def test_naver_search_drops_roundup_and_keeps_form(monkeypatch):
    monkeypatch.setenv("NAVER_CLIENT_ID", "ID1")
    monkeypatch.setenv("NAVER_CLIENT_SECRET", "SEC1")

    class R:
        status_code = 200

        def __init__(self, items):
            self._items = items

        def json(self):
            return {"items": self._items}

        def raise_for_status(self):
            return None

    items = [
        {"title": "2027 수능 수험생 할인 총정리", "description": "경품 추첨 2099.12.01 ~ 2099.12.31", "link": "https://blog.naver.com/a/1"},
        {"title": "동두천미디어센터 앵커 댓글 이벤트", "description": "경품 추첨 2099.12.01 ~ 2099.12.31", "link": "https://cafe.naver.com/a/3"},
        {"title": "커피 증정 이벤트", "description": "참여 https://form.naver.com/response/KAE44iVO1pG 2099.12.01 ~ 2099.12.31", "link": "https://blog.naver.com/a/2"},
    ]

    class F:
        def get(self, url, **kw):
            return R(items)

    r = S.naver(F(), {}, {"queries": ["q"], "types": ["blog"]})
    titles = [e["title"] for e in r["events"]]
    assert titles == ["커피 증정 이벤트"]
    assert r["events"][0]["form_url"] == "https://form.naver.com/response/KAE44iVO1pG"
    assert r["skipped"]["https://blog.naver.com/a/1"] == roundup.REASON
    assert r["skipped"]["https://cafe.naver.com/a/3"] == roundup.REASON
