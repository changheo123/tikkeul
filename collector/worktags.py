# 피클 작업 피드용 규칙 태깅. LLM을 쓰지 않는다.
# 근거가 없으면 null이다. true/false는 글에 패턴이 있을 때만 쓴다.
import re

from . import agentfeed
from .cleanup import form_key, post_key
from .conditions import PERSONAL, actions_of, steps
from .enrich import prize_items, prize_value
from .extract import is_show_invite, pay_required

_LOGIN_YES = re.compile(r"로그인\s*(?:후|해야|필요|필수)|회원\s*가입\s*(?:후|필요|필수)|회원가입")
_LOGIN_NO = re.compile(r"(?:로그인|회원\s*가입|회원가입)\s*(?:없이|불필요|필요\s*없|하지\s*않)")
_LOGIN_PLAT = [
    ("naver", re.compile(r"네이버|naver", re.I)),
    ("google", re.compile(r"구글|google", re.I)),
    ("instagram", re.compile(r"인스타|instagram", re.I)),
    ("youtube", re.compile(r"유튜브|youtube", re.I)),
    ("kakao", re.compile(r"카카오|kakao", re.I)),
    ("x", re.compile(r"트위터|twitter|(?<![A-Za-z])X(?![A-Za-z])", re.I)),
]
_ID_YES = re.compile(r"본인\s*인증|PASS|패스\s*인증|간편\s*인증|휴대폰\s*(?:본인\s*)?인증|핸드폰\s*인증|문자\s*인증|SMS\s*인증|공동\s*인증", re.I)
_ID_NO = re.compile(r"본인\s*인증\s*(?:없이|불필요|필요\s*없|하지\s*않)")
_ID_METHOD = [
    ("pass", re.compile(r"PASS|패스", re.I)),
    ("sms", re.compile(r"문자\s*인증|SMS", re.I)),
    ("phone", re.compile(r"휴대폰|핸드폰")),
    ("cert", re.compile(r"본인\s*인증|간편\s*인증|공동\s*인증")),
]
_REGION_NAME = re.compile(
    r"(?:서울|부산|대구|인천|광주|대전|울산)(?:특별시|광역시|시)?"
    r"|(?:세종|경기|강원|충북|충남|전북|전남|경북|경남|제주)(?:특별자치도|특별자치시|도)?"
    r"|[가-힣]{2,6}(?:시|군|구)"
)
_REGION_BAD = re.compile(r"일시|동시|표시|실시|공시|다시|동시|공지")
_ACCOUNT = re.compile(r"계좌\s*개설|카드\s*(?:발급|개설)|신규\s*개설")
_DONATE = re.compile(r"(?<!매칭)기부")
_PURCHASE = re.compile(r"구매|구입|주문|실구매|구매평|페이백")
_FEE = re.compile(r"참가비|참가\s*비용|가입비|유료")

_KW = [
    re.compile(r"(?:키워드|해시태그)\s*[:：]?\s*[‘'\"「#]?([^’'\"」#\n,]{1,24})"),
    re.compile(r"댓글(?:로|에)?\s*[‘'\"「]([^’'\"」]{1,24})[’'\"」]"),
    re.compile(r"[‘'\"「]([^’'\"」]{1,24})[’'\"」]\s*(?:이라고|라고|를|을)?\s*(?:댓글|남겨|달아)"),
]
_ANSWER = re.compile(r"정답(?:\s*은|\s*은\s*바로|:|：)\s*[‘'\"「]?([^’'\"」。\n]{1,40})")
_ANSWER_BAD = re.compile(r"댓글|확인|이벤트|참여|응모")

_DEVICE = re.compile(r"에어팟|갤럭시|아이패드|아이폰|맥북|노트북|버즈|닌텐도|플스|플레이스테이션|에어팟|워치|모니터|로봇청소기")
_CONV = re.compile(r"GS25|CU|세븐일레븐|이마트\s*24|emart24|편의점", re.I)
_CHICKEN = re.compile(r"치킨|교촌|굽네|bhc|BBQ|네네치킨|처갓집", re.I)
_COFFEE = re.compile(r"아메리카노|라떼|스타벅스|투썸|메가\s*(?:MGC|커피)?|컴포즈|이디야|할리스|빽다방|커피|할리스", re.I)
_CHEAP_COFFEE = re.compile(r"메가|컴포즈|빽다방|이디야")
_GIFTICON = re.compile(r"기프티콘|기프트콘|해피콘|교환권|모바일\s*(?:상품권|쿠폰|금액권)|금액권")
_GIFTCARD = re.compile(r"상품권|네이버\s*페이|네이버\s*(?:모바일\s*)?포인트|카카오\s*페이|온누리|문화\s*상품권|기프트\s*카드|포인트|적립금")
_HOME = re.compile(r"텀블러|에코백|수건|타월|세제|휴지|물티슈|우산|캐리어|파우치|샴푸|치약|칫솔|양말|다이어리|달력")
_AMERICANO = re.compile(r"아메리카노")


def _clauses(text):
    return [x.strip() for x in re.split(r"[\n.!?]", text or "") if x.strip()]


def _tri(text, yes, no):
    """문장 단위로 본다. 필요와 불필요가 같이 있으면 필요(true)를 남긴다."""
    saw_yes = saw_no = False
    for c in _clauses(text):
        # '본인인증 없이'처럼 부정이 같은 문장에 있으면 필요로 세지 않는다
        if no.search(c):
            saw_no = True
        elif yes.search(c):
            saw_yes = True
    if saw_yes:
        return True
    if saw_no:
        return False
    return None


def blob(e, extra=""):
    return "\n".join([
        e.get("title") or "", e.get("prize") or "",
        "\n".join(e.get("steps") or []), "\n".join(e.get("needs") or []),
        " ".join(e.get("tags") or []), " ".join(e.get("reasons") or []),
        e.get("rawText") or "", e.get("restriction_reason") or "", extra or "",
    ])


def requires_login(e, text):
    required = _tri(text, _LOGIN_YES, _LOGIN_NO)
    if "로그인 필요" in (e.get("tags") or []) and required is not False:
        required = True
    platforms = []
    if required is True:
        for name, rx in _LOGIN_PLAT:
            if rx.search(text):
                platforms.append(name)
    return {"required": required, "platforms": platforms}


def requires_identity(text):
    required = _tri(text, _ID_YES, _ID_NO)
    methods = []
    if required is True:
        for name, rx in _ID_METHOD:
            if rx.search(text) and name not in methods:
                methods.append(name)
        if not methods:
            methods = ["cert"]
    return {"required": required, "methods": methods}


def region_restriction(e):
    flag = e.get("is_restricted")
    restricted = True if flag is True else False if flag is False else None
    reason = e.get("restriction_reason") if restricted else e.get("restriction_note")
    regions = []
    if restricted:
        for m in _REGION_NAME.finditer(reason or ""):
            name = m.group(0)
            if _REGION_BAD.search(name) or name in regions:
                continue
            regions.append(name)
    return {"restricted": restricted, "regions": regions, "reason": reason or None}


def ineligible(e, text, today):
    """응모하면 안 되는 이유. 패턴이 없으면 blocked=false(확인된 불가 사유 없음)."""
    reasons = []
    if e.get("status") == "ended" or (e.get("end") and today and e["end"] < today):
        reasons.append("ended")
    hits = " ".join(pay_required(text))
    if hits:
        if _PURCHASE.search(hits):
            reasons.append("purchase")
        elif _FEE.search(hits):
            reasons.append("fee")
        else:
            reasons.append("paid")
    if is_show_invite(text):
        reasons.append("show_invite")
    if _ACCOUNT.search(text):
        reasons.append("account_open")
    if _DONATE.search(text):
        reasons.append("donation")
    reasons = list(dict.fromkeys(reasons))
    return {"blocked": bool(reasons), "reasons": reasons}


def _keyword(text):
    for rx in _KW:
        m = rx.search(text or "")
        if not m:
            continue
        word = m.group(1).strip(" #'\"「」")
        if 1 <= len(word) <= 24 and word not in ("댓글", "이벤트", "정답", "참여"):
            return word
    return None


def _answer(text):
    m = _ANSWER.search(text or "")
    if not m:
        return None
    ans = m.group(1).strip(" '\"「」")
    if not ans or len(ans) > 40 or _ANSWER_BAD.search(ans):
        return None
    return ans


def _fields(text):
    return [k for k, rx in PERSONAL if rx.search(text or "")]


def _platform(text):
    named = [name for name, rx in _LOGIN_PLAT if rx.search(text or "")]
    if len(named) == 1:
        return {"naver": "naver", "google": "google", "instagram": "instagram", "youtube": "youtube", "kakao": "kakao", "x": "x"}[named[0]]
    return None


def _action(actions, platform):
    if "comment" in actions:
        return "comment"
    if "follow" in actions and platform == "youtube":
        return "subscribe"
    if "follow" in actions:
        return "follow"
    if "like" in actions:
        return "like"
    if "quiz" in actions:
        return "quiz"
    if "form" in actions or "survey" in actions:
        return "fill_form"
    if "share" in actions:
        return "share"
    if "watch" in actions:
        return "watch"
    if "signup" in actions:
        return "signup"
    if "login" in actions:
        return "login"
    return actions[0] if actions else "other"


def mission(e, text, today):
    keyword, answer, fields = _keyword(text), _answer(text), _fields(text)
    out = []
    for s in steps(e):
        plat = _platform(s["text"]) or _platform(text if len(steps(e)) == 1 else "")
        act = _action(s["actions"], plat)
        row = {"order": s["order"], "action": act, "platform": plat, "text": s["text"],
               "keyword": keyword if act == "comment" else None,
               "answer": answer if act == "quiz" else None,
               "fields": fields if act == "fill_form" else []}
        out.append(row)
    if not out and (keyword or answer or fields):
        # 번호 절차가 없어도 키워드·정답·입력 항목이 글에 있으면 그 행동만 남긴다
        acts = actions_of(text)
        plat = _platform(text)
        act = _action(acts, plat)
        if keyword and "comment" not in acts:
            act = "comment"
        if answer and act == "other":
            act = "quiz"
        out.append({"order": 1, "action": act, "platform": plat, "text": None,
                    "keyword": keyword if act == "comment" else None,
                    "answer": answer if act == "quiz" else None,
                    "fields": fields if act == "fill_form" else []})
    return {
        "steps": out,
        "deadline": agentfeed._at(e.get("end"), e.get("endTime"), end=True),
        "deadline_time_known": bool(e.get("end") and e.get("endTime")),
        "announce_at": agentfeed._at(e.get("announce")),
        "announce_methods": agentfeed.announce_methods(text),
    }


def canonical_form(url):
    """폼 주소를 아이디 기준의 응모 화면으로 맞춘다. 폼이 아니면 None."""
    k = form_key(url or "")
    if not k:
        return None
    kind, ident = k.split(":", 1)
    if kind == "google":
        published = re.search(r"/forms(?:/u/\d+)?/d/e/", url or "", re.I)
        base = "https://docs.google.com/forms/d/e/" if published else "https://docs.google.com/forms/d/"
        return base + ident + "/viewform"
    if kind == "naver":
        return f"https://form.naver.com/response/{ident}"
    if kind == "moa":
        return f"https://moaform.com/q/{ident}"
    if kind == "smore":
        return f"https://smore.im/form/{ident}"
    if kind == "typeform":
        return f"https://form.typeform.com/to/{ident}"
    if kind == "tally":
        return f"https://tally.so/r/{ident}"
    if kind == "walla":
        return f"https://walla.my/survey/{ident}"
    return None


def canonical_post(url):
    """게시물 주소면 (정규 주소, 종류). 아니면 (None, None)."""
    k = post_key(url or "")
    if not k:
        return None, None
    kind, ident = k.split(":", 1)
    if kind == "youtube":
        return f"https://www.youtube.com/watch?v={ident}", "youtube"
    if kind == "instagram":
        sort = "reel" if "/reel/" in (url or "") else "p"
        return f"https://www.instagram.com/{sort}/{ident}/", "instagram"
    if kind == "x":
        return (url or "").split("?")[0], "x"
    if kind == "naverblog":
        user, num = ident.split(":", 1)
        return f"https://blog.naver.com/{user}/{num}", "blog"
    if kind == "navercafe":
        club, num = ident.split(":", 1)
        return f"https://cafe.naver.com/{club}/{num}", "blog"
    return None, None


_KIND = {"google": "google_form", "naver": "naver_form", "moa": "other_form", "smore": "other_form",
         "typeform": "other_form", "tally": "other_form", "walla": "other_form"}


def direct_entry(e):
    """(entry_url, entry_kind, form_id, notice_url). 폼·게시물로 확정될 때만 entry_url을 채운다."""
    notice = e.get("original_url") or e.get("url")
    candidates = [e.get("form_url"), e.get("entry_url"), e.get("candidate_url"), e.get("url"), *(e.get("formLinks") or [])]
    for u in candidates:
        canon = canonical_form(u or "")
        key = form_key(u or "")
        if canon and key:
            kind = _KIND.get(key.split(":", 1)[0], "other_form")
            return canon, kind, key, _notice(e, canon, notice)
    for u in (e.get("entry_url"), e.get("candidate_url"), e.get("url")):
        canon, kind = canonical_post(u or "")
        if canon:
            return canon, kind, post_key(u or ""), _notice(e, canon, notice)
    return None, None, None, notice


def _notice(e, entry, notice):
    """응모 주소와 공지가 같으면, 따로 있는 목록·원문 주소를 공지로 둔다."""
    if notice and notice != entry:
        return notice
    for u in (e.get("original_url"), e.get("listUrl"), e.get("url")):
        if u and u != entry:
            return u
    return notice or entry


def _catalog_value(text):
    if _AMERICANO.search(text or ""):
        return 2000 if _CHEAP_COFFEE.search(text or "") else 4500
    if _CHICKEN.search(text or "") and _GIFTICON.search(text or ""):
        return 20000
    return None


def prize_tag(e):
    """(category, subtype, value_krw, value_basis). category: gifticon·giftcard·electronics·household·other."""
    items = prize_items(e)
    first = items[0] if items else (e.get("prize") or "")
    text = " ".join([first, e.get("prize") or ""])
    stated = prize_value(e)
    if e.get("elec") or _DEVICE.search(first):
        cat, sub = "electronics", (e.get("elec") or [None])[0]
    elif _CONV.search(text):
        cat, sub = "gifticon", "convenience"
    elif _CHICKEN.search(text):
        cat, sub = "gifticon", "chicken"
    elif _COFFEE.search(text):
        cat, sub = "gifticon", "coffee"
    elif _GIFTICON.search(text):
        cat, sub = "gifticon", "other"
    elif _GIFTCARD.search(text):
        cat, sub = "giftcard", None
    elif _HOME.search(text):
        cat, sub = "household", None
    else:
        cat, sub = "other", None
    if stated is not None:
        return cat, sub, stated, "stated"
    approx = _catalog_value(text)
    if approx is not None:
        return cat, sub, approx, "catalog"
    return cat, sub, None, None


def sources_of(e):
    """이 이벤트를 알린 주소. 같은 주소는 한 번만."""
    out, seen = [], set()

    def add(src, url, id_=None):
        if not url or url in seen:
            return
        seen.add(url)
        out.append({"src": src, "url": url, "id": id_})

    for s in e.get("sources") or []:
        add(s.get("src"), s.get("url"), s.get("id"))
    add(e.get("src"), e.get("url"), e.get("id"))
    add(e.get("src"), e.get("listUrl"), e.get("id"))
    for u in e.get("srcUrls") or []:
        add(e.get("src"), u, None)
    return out[:24]

