# 피클 작업 피드용 규칙 태깅. LLM을 쓰지 않는다.
# 글에 적힌 값은 basis=stated, 플랫폼으로 정한 값은 basis=inferred. 둘 다 없으면 null.
import re

from . import agentfeed, forms
from .cleanup import form_key, post_key
from .conditions import PERSONAL, actions_of, steps
from .enrich import prize_items, prize_value
from .extract import is_show_invite, pay_required
from .restrict import NEGATE, NATIONWIDE, OFFLINE_STRONG, REGION_STRONG, clauses as region_clauses
from . import regions as R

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
_ID_YES = re.compile(
    r"본인\s*인증|본인\s*확인|(?<![A-Za-z])PASS(?![A-Za-z])|패스\s*인증|간편\s*인증"
    r"|휴대폰\s*(?:본인\s*)?인증|핸드폰\s*인증|휴대전화\s*인증|문자\s*인증|(?<![A-Za-z])SMS(?![A-Za-z])\s*인증"
    r"|공동\s*인증|금융\s*인증|아이핀|성인\s*인증|카카오\s*인증서|네이버\s*인증서|토스\s*인증", re.I)
_ID_NO = re.compile(r"(?:본인|휴대폰|휴대전화|성인)\s*인증\s*(?:없이|불필요|필요\s*없|하지\s*않)|인증\s*없이")
_ID_METHOD = [
    ("pass", re.compile(r"(?<![A-Za-z])PASS(?![A-Za-z])|패스", re.I)),
    ("sms", re.compile(r"문자\s*인증|(?<![A-Za-z])SMS(?![A-Za-z])", re.I)),
    ("phone", re.compile(r"휴대폰|핸드폰|휴대전화")),
    ("cert", re.compile(r"본인\s*인증|간편\s*인증|공동\s*인증|금융\s*인증|아이핀|인증서")),
]
# 구글 폼은 보통 로그인 없이 연다. 파일 업로드·이메일 수집·구글 계정은 로그인이 필요하다.
_GOOGLE_LOGIN = re.compile(r"파일\s*(?:업로드|첨부|제출)|(?:사진|이미지|인증샷|캡처|스크린샷)\s*(?:을\s*)?(?:업로드|첨부)|폼에\s*업로드|구글\s*계정|이메일\s*(?:주소\s*)?수집")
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
    re.compile(r"(?:키워드|해시태그|댓글\s*문구|필수\s*문구|필수\s*댓글)\s*[:：은는]?\s*[#‘'\"「]?([^’'\"」#\n,]{1,24})"),
    re.compile(r"댓글(?:\s*창)?(?:로|에|으로)?\s*[‘'\"「]([^’'\"」]{1,24})[’'\"」]"),
    re.compile(r"[‘'\"「]([^’'\"」]{1,24})[’'\"」]\s*(?:이라고|라고|를|을)?\s*(?:댓글|남겨|달아|작성)"),
    re.compile(r"댓글에\s+([가-힣A-Za-z0-9]{2,12})\s*(?:이라고|라고)\s*(?:남겨|달아|작성)"),
]
_ANSWER = re.compile(r"정답(?:\s*은|\s*은\s*바로|:|：)\s*[‘'\"「]?([^’'\"」。\n]{1,40})")
_ANSWER_BAD = re.compile(r"댓글|확인|이벤트|참여|응모")

_DEVICE = re.compile(
    r"에어팟|갤럭시|아이패드|아이폰|맥북|노트북|버즈|닌텐도|플스|플레이스테이션|워치|모니터|로봇청소기"
    r"|냉장고|에어프라이|공기청정|가습기|이어폰|헤드폰|헤드셋|키보드|태블릿|스피커|드론|이북")
_CONV = re.compile(r"GS25|CU|세븐일레븐|이마트\s*24|emart24|편의점", re.I)
_CHICKEN = re.compile(r"치킨|교촌|굽네|bhc|BBQ|네네치킨|처갓집", re.I)
_COFFEE = re.compile(r"아메리카노|라떼|스타벅스|투썸|메가\s*(?:MGC|커피)?|컴포즈|이디야|할리스|빽다방|커피|할리스", re.I)
_CHEAP_COFFEE = re.compile(r"메가|컴포즈|빽다방|이디야")
_GIFTICON = re.compile(r"기프티콘|기프트콘|해피콘|교환권|모바일\s*(?:상품권|쿠폰|금액권)|금액권|배스킨|배라|파리바게|던킨|크리스피|도미노|피자헛|팝콘")
_GIFTCARD = re.compile(
    r"상품권|원\s*권|원권|네이버\s*페이|네이버\s*(?:모바일\s*)?포인트|카카오\s*페이|온누리|문화\s*상품권|기프트\s*카드|포인트|적립금"
    r"|배민|배달의\s*민족|여기어때|신세계|롯데|현대\s*백화점|이마트|홈플러스|쿠팡|요기요|컬쳐|해피머니"
    r"|도서\s*상품권|주유권|GS\s*칼텍스|모바일\s*상품권"
    r"|지니(?:\s*뮤직)?|멜론|넷플릭스|유튜브\s*프리미엄|CGV|메가박스")
_COUPON_MONEY = re.compile(r"(?:쿠폰|금액권|상품권).{0,12}\d|\d[\d,]*\s*(?:만\s*)?원.{0,12}(?:쿠폰|금액권|상품권|원\s*권)")
_HOME = re.compile(
    r"텀블러|에코백|수건|타월|세제|휴지|물티슈|우산|캐리어|파우치|샴푸|치약|칫솔|양말|다이어리|달력"
    r"|머그|식기|침구|이불|베개|러그|오븐웨어|손난로|내복|장갑|(?<!골든)글러브|조명|담요|방향제|비누|슬리퍼|채칼"
)
_POINTS = re.compile(
    r"네이버\s*페이|카카오\s*페이|토스\s*(?:페이|포인트)|삼성\s*페이|마일리지|적립금"
    r"|(?<![가-힣])포인트|(?<![가-힣])캐시(?!미어)(?![가-힣])|현금|상금"
)
_FOOD = re.compile(
    r"한우|과일|(?<![가-힣])사과(?![하합문])|딸기|귤|감귤|식품|스낵|과자|쿠키|초콜릿|(?<![가-힣])라면"
    r"|떡볶이|(?<![가-힣])빵|식빵|호빵|(?<![가-힣])쌀|삼겹|갈비"
    r"|수염차|민트티|녹차|홍차|쌍화|(?<![가-힣])꿀(?![가-힣팁잠벌])|김치|생수|우유|두유|유산균|영양제|콜라겐|닭불고기|밀키트"
    r"|반찬|새우젓|호떡|마카롱|팥죽|아이스크림|피자|치킨|맥심|원두|커피믹스|콜라(?!겐|보)"
)
_BEAUTY = re.compile(
    r"화장품|선크림|에센스|세럼|틴트|립밤|향수(?!\s*탐방)|마스크팩|미스트|핸드크림|로션|스킨케어|클렌저|토너"
    r"|파운데이션|쿠션|치크|퍼퓸|브러쉬|(?<!아이스)크림"
)
_GOODS = re.compile(
    r"굿즈|키링|스티커|인형|엽서|책갈피|아트북|포스터|뱃지|포토카드|피규어|미니어처|도서(?!관)|단행본"
    r"|골프볼|키캡|벽걸이|필통|여권케이스|북케이스|포켓북"
)
# 금액이 있어도 가격만 깎는 쿠폰, 추첨권, 관람권, 일당은 경품이 아니다.
_SKIP_PRIZE = re.compile(
    r"응모권|식사권|매장\s*체험|시식|초대권|예매권|입장권|관람\s*(?:권|티켓)|관람권"
    r"|워크숍|수강|출연료|제작\s*지원금|활동비|실증비"
)
_DISCOUNT = re.compile(r"할인\s*(?:쿠폰|권|코드)|%\s*할인|\d+\s*%[^.\n]{0,16}할인")
_SPENDABLE = re.compile(r"상품권|금액권|기프티콘|네이버\s*페이|카카오\s*페이|(?<![가-힣])포인트|적립금")
_AMERICANO = re.compile(r"아메리카노")
_EXPERIENCE = re.compile(r"체험\s*제공|체험단|원고료|식사권|매장\s*체험")
_ACCESSORY = re.compile(r"케이스|파우치|커버|거치대|필름|스트랩|키링|스티커")
_KIND_ACTION = {"댓글": "comment", "퀴즈": "quiz", "설문": "fill_form", "투표": "vote"}
_HINT = {"insta": "instagram", "yt": "youtube", "x": "x", "naver": "naver", "kakao": "kakao"}
# 피클이 이미 세션을 가진 곳. 이 로그인만 있으면 그 사이트 회원 가입은 아니다.
_SESSION = {"naver", "google", "youtube", "instagram", "x"}
_SITE_YES = re.compile(r"회원\s*가입|회원가입|사이트\s*가입|홈페이지\s*가입|앱\s*가입|신규\s*가입|회원만|가입\s*후")
_SITE_NO = re.compile(r"(?:회원\s*가입|회원가입|가입)\s*(?:없이|불필요|필요\s*없)|비회원(?:으로)?\s*(?:참여|응모|가능)")
_SESSION_WORD = re.compile(r"네이버|구글|google|유튜브|인스타|트위터|(?<![A-Za-z])X(?![A-Za-z])\s*(?:계정|로그인)", re.I)
# 자체 회원 체계가 있는 곳. 주소나 이름에 보이면 그 사이트 가입으로 본다.
_SITE_HOSTS = [
    ("국민생각함", re.compile(r"epeople\.go\.kr|국민\s*생각함")),
    ("EBS", re.compile(r"ebs\.co\.kr|(?<![A-Za-z])EBS(?![A-Za-z])")),
    ("리뷰노트", re.compile(r"reviewnote\.co\.kr|리뷰\s*노트")),
    ("미블", re.compile(r"mrblog\.net|미블")),
]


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


def entry_platform(e):
    """응모 화면에서 정해지는 로그인 플랫폼. 주소가 없으면 수집기가 붙인 플랫폼만 쓴다."""
    for u in (e.get("form_url"), e.get("entry_url"), e.get("candidate_url"), e.get("url")):
        if not u:
            continue
        key = form_key(u) or ""
        if key.startswith("naver") or "form.naver.com" in u or "blog.naver.com" in u or "cafe.naver.com" in u:
            return "naver"
        if key.startswith("google") or "docs.google.com/forms" in u or "forms.gle/" in u:
            return "google"
        post = post_key(u) or ""
        if post.startswith("youtube") or "youtube.com" in u or "youtu.be/" in u:
            return "youtube"
        if post.startswith("instagram") or "instagram.com" in u:
            return "instagram"
        if post.startswith("x") or "twitter.com" in u or re.search(r"https?://(?:www\.)?x\.com/", u):
            return "x"
    hint = _HINT.get(e.get("platHint") or "")
    if hint:
        return hint
    tags = " ".join(e.get("tags") or [])
    if "유튜브" in tags:
        return "youtube"
    if "인스타" in tags:
        return "instagram"
    if "카카오" in tags:
        return "kakao"
    return None


def _named_platforms(text):
    return [name for name, rx in _LOGIN_PLAT if rx.search(text or "")]


def requires_login(e, text):
    """stated는 글·태그, inferred는 플랫폼 규칙.
    네이버 폼·블로그·카페, 유튜브·인스타·X 참여는 로그인이 필요하다.
    구글 폼은 파일 업로드·이메일 수집·구글 계정이 아니면 로그인 불필요로 본다."""
    stated = _tri(text, _LOGIN_YES, _LOGIN_NO)
    if "로그인 필요" in (e.get("tags") or []) and stated is not False:
        stated = True
    plat = entry_platform(e)
    inferred, inferred_plats = None, []
    if plat == "google":
        if _GOOGLE_LOGIN.search(text or ""):
            inferred, inferred_plats = True, ["google"]
        else:
            inferred, inferred_plats = False, []
    elif plat in ("naver", "youtube", "instagram", "x", "kakao"):
        inferred, inferred_plats = True, [plat]
    if stated is True:
        named = _named_platforms(text)
        return {"required": True, "platforms": named or inferred_plats, "basis": "stated"}
    if stated is False:
        return {"required": False, "platforms": [], "basis": "stated"}
    if inferred is not None:
        return {"required": inferred, "platforms": inferred_plats, "basis": "inferred"}
    return {"required": None, "platforms": [], "basis": None}


def requires_identity(text, platform=None):
    """본인인증. 유튜브·인스타·X·구글 폼은 글에 없으면 불필요로 추론한다. 네이버 폼은 글이 없으면 null."""
    required = _tri(text, _ID_YES, _ID_NO)
    if required is True:
        methods = []
        for name, rx in _ID_METHOD:
            if rx.search(text or "") and name not in methods:
                methods.append(name)
        if not methods:
            methods = ["cert"]
        return {"required": True, "methods": methods, "basis": "stated"}
    if required is False:
        return {"required": False, "methods": [], "basis": "stated"}
    if platform in ("youtube", "instagram", "x", "google"):
        return {"required": False, "methods": [], "basis": "inferred"}
    return {"required": None, "methods": [], "basis": None}


def _regions_in(text):
    out = []
    for m in _REGION_NAME.finditer(text or ""):
        name = m.group(0)
        if _REGION_BAD.search(name) or name in out:
            continue
        out.append(name)
    return out


def _site_from_known(e, text):
    blob = " ".join([
        e.get("title") or "", e.get("org") or "", e.get("url") or "", e.get("entry_url") or "",
        e.get("form_url") or "", text or "",
    ])
    for name, rx in _SITE_HOSTS:
        if rx.search(blob):
            return name
    return None


def _site_phrase(text):
    """자체 회원 가입 문장. 네이버·구글·유튜브·인스타·X 가입만 적힌 문장은 세션이다."""
    saw_yes = saw_no = False
    for c in _clauses(text):
        if _SITE_NO.search(c):
            saw_no = True
            continue
        if not _SITE_YES.search(c):
            continue
        # '회원가입 문의 1666'처럼 상담 전화번호만 있는 문장은 가입 조건이 아니다.
        if re.search(r"가입\s*문의", c) and not re.search(r"가입\s*(?:후|하|필요|필수)", c):
            continue
        if _SESSION_WORD.search(c) and not any(rx.search(c) for _name, rx in _SITE_HOSTS):
            continue
        saw_yes = True
    if saw_yes:
        return True
    if saw_no:
        return False
    return None


def requires_site_account(e, text, login=None):
    """이벤트 사이트 자체 회원. 네이버·구글·유튜브·인스타·X 세션만 필요하면 false."""
    login = login if login is not None else requires_login(e, text)
    phrase = _site_phrase(text)
    site = _site_from_known(e, text)
    # 글에 '가입 없이'가 있으면 알려진 사이트보다 그 문장이 우선한다.
    if phrase is False:
        return {"required": False, "site": None, "basis": "stated"}
    if phrase is True or site:
        return {"required": True, "site": site, "basis": "stated" if phrase is True else "inferred"}
    plats = [p for p in (login.get("platforms") or []) if p]
    session = (login.get("required") is False) or (plats and all(p in _SESSION for p in plats)) or (
        entry_platform(e) in _SESSION and not plats)
    if session:
        return {"required": False, "site": None, "basis": "inferred"}
    return {"required": None, "site": None, "basis": None}


def region_restriction(e, text=""):
    """거주지 제한만. 매장 방문·지점 이름·장소만 있는 지명은 지역 제한이 아니다.
    시청이 주최여도 전국 행사면 제한으로 보지 않는다."""
    title, org = e.get("title") or "", e.get("org") or ""
    reason = e.get("restriction_reason") or ""
    blob = "\n".join(x for x in (title, org, text, reason) if x)
    names, why, basis = R.detect(title, org, [title, text or "", reason])
    strong = None
    for c in region_clauses(blob):
        if len(c) > 200 or NEGATE.search(c):
            continue
        if R._VENUE.search(c) and not R._HARD.search(c):
            continue
        if R._STORE_BRACKET.search(c) and not R._HARD.search(c):
            continue
        if any(rx.search(c) for rx in REGION_STRONG):
            strong = c
            break
    # 예전 분류가 '지역 거주'로 남긴 문장. 전국 행사 문장이 있으면 그 문장이 우선한다.
    legacy = reason.startswith("지역") and not (R._VENUE.search(reason) and not R._HARD.search(reason))
    if R._nation_without_lock(blob) and not names and not strong:
        legacy = False
    if names or strong or legacy:
        regions = list(names)
        for h in (strong, reason if legacy else ""):
            for name in R.names_in(h) or _regions_in(h):
                if name not in regions:
                    regions.append(name)
        return {
            "restricted": True,
            "regions": regions,
            "reason": (why or strong or (reason if legacy else "") or "")[:80] or None,
            "basis": basis or ("stated" if (strong or legacy) else "inferred"),
        }
    if NATIONWIDE.search(blob) or re.search(r"지역\s*제한\s*(?:없|없이)|거주지\s*무관", blob):
        return {"restricted": False, "regions": [], "reason": None, "basis": "stated"}
    return {"restricted": False, "regions": [], "reason": None, "basis": "inferred"}


def requires_visit(e, text=""):
    """현장에 가야 하면 true. 재택·배송은 false. 표현이 없으면 inferred false."""
    title = e.get("title") or ""
    if re.search(r"재택|배송\s*형|택배", title):
        return {"required": False, "basis": "stated", "reason": None}
    reason = e.get("restriction_reason") or ""
    tags = e.get("tags") or []
    if reason.startswith("현장") or "방문 필요" in tags or "현장 관람" in tags:
        return {"required": True, "basis": "stated", "reason": (reason or "현장 방문")[:80]}
    short = "\n".join([title, " ".join(e.get("needs") or []), " ".join(e.get("steps") or [])])
    for c in region_clauses(short):
        if len(c) > 160 or NEGATE.search(c):
            continue
        if any(r.search(c) for r in OFFLINE_STRONG):
            return {"required": True, "basis": "stated", "reason": c[:80]}
    return {"required": False, "basis": "inferred", "reason": None}


def _as_day(v):
    """YYYY-MM-DD. date·datetime·문자열을 같은 꼴로."""
    if hasattr(v, "isoformat"):
        return v.isoformat()[:10]
    return str(v or "")[:10]


def ineligible(e, text, today):
    """응모하면 안 되는 이유. 패턴이 없으면 blocked=false(확인된 불가 사유 없음)."""
    reasons = []
    end, day = _as_day(e.get("end")), _as_day(today)
    if e.get("status") == "ended" or (end and day and end < day):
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


def _numbered(text):
    """본문의 '1. …' '① …' 절차. 행동이 있는 줄만."""
    out = []
    for m in re.finditer(r"(?:^|\n)\s*(?:\d{1,2}\s*[.)]|[①-⑩])\s*([^\n]{2,80})", text or ""):
        line = m.group(1).strip(" -")
        if line and actions_of(line) and line not in out:
            out.append(line)
    return out[:6]


def _step_row(order, act, plat, text, keyword, answer, fields, basis):
    return {"order": order, "action": act, "platform": plat, "text": text,
            "keyword": keyword if act == "comment" else None,
            "answer": answer if act == "quiz" else None,
            "fields": fields if act == "fill_form" else [],
            "basis": basis}


def mission(e, text, today):
    keyword, answer, fields = _keyword(text), _answer(text), _fields(text)
    host = entry_platform(e)
    out = []
    known = steps(e)
    if known:
        for s in known:
            plat = _platform(s["text"]) or (host if len(known) == 1 else None) or _platform(text if len(known) == 1 else "")
            act = _action(s["actions"], plat)
            out.append(_step_row(s["order"], act, plat, s["text"], keyword, answer, fields, "stated"))
    else:
        lines = _numbered(e.get("rawText") or text)
        if lines:
            for i, line in enumerate(lines, 1):
                plat = _platform(line) or host
                act = _action(actions_of(line), plat)
                out.append(_step_row(i, act, plat, line, keyword, answer, fields, "stated"))
        elif e.get("kind") == "체험단" and re.search(r"후기|리뷰", " ".join(e.get("needs") or []) + (e.get("title") or "")):
            out.append(_step_row(1, "review", host, None, None, None, [], "inferred"))
        elif _KIND_ACTION.get(e.get("kind")) or keyword or answer or fields:
            act = _KIND_ACTION.get(e.get("kind"))
            basis = "inferred" if act else "stated"
            if not act:
                acts = actions_of(text)
                act = _action(acts, host)
                if keyword and "comment" not in acts:
                    act = "comment"
                if answer and act == "other":
                    act = "quiz"
                basis = "stated"
            out.append(_step_row(1, act, host, None, keyword, answer, fields, basis))
    return {
        "steps": out,
        "deadline": agentfeed._at(e.get("end"), e.get("endTime"), end=True),
        "deadline_time_known": bool(e.get("end") and clock_known(e.get("endTime"))),
        "announce_at": agentfeed._at(e.get("announce")),
        "announce_methods": agentfeed.announce_methods(text),
    }


def clock_known(time):
    from .common import clock_parts
    parts = clock_parts(time)
    return bool(parts) and parts != (24, 0, 0)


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
        sort = "reel" if re.search(r"/reels?/", url or "") else "p"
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


_URL = re.compile(r"https?://[^\s\"'<>)\]]+")


def _entry_urls(e, extra=""):
    found = []
    for u in (e.get("form_url"), e.get("entry_url"), e.get("candidate_url"), e.get("url"), *(e.get("formLinks") or [])):
        if u and u not in found:
            found.append(u)
    blob = "\n".join([*(e.get("needs") or []), *(e.get("steps") or []), (e.get("rawText") or "")[:4000], extra or ""])
    for u in _URL.findall(blob):
        u = u.rstrip(".,)")
        if u not in found:
            found.append(u)
    return found


def _as_form(url):
    key = form_key(url or "")
    canon = canonical_form(url or "")
    if key and canon:
        return canon, _KIND.get(key.split(":", 1)[0], "other_form"), key
    return None


def _entry_post(url):
    """응모로 여는 게시물. 네이버 블로그·카페 글은 공지라서 응모 주소로 쓰지 않는다."""
    canon, kind = canonical_post(url or "")
    if not canon or kind == "blog":
        return None
    return canon, kind, post_key(url)


def direct_entry(e, resolve=None, extra_text=""):
    """(entry_url, entry_kind, form_id, notice_url).
    폼·게시물이 하나로 정해질 때만 채운다. 서로 다른 폼이 둘이면 null. 단축 주소는 resolve가 폼을 돌려줄 때만.
    네이버 블로그·카페 글 주소는 notice_url로만 둔다."""
    notice = e.get("original_url") or e.get("url")
    urls = _entry_urls(e, extra_text)
    explicit = _as_form(e.get("form_url") or "")
    if explicit:
        return (*explicit, _notice(e, explicit[0], notice))
    forms_found, posts, shorts = [], [], []
    for u in urls:
        got = _as_form(u)
        if got:
            if got not in forms_found:
                forms_found.append(got)
            continue
        row = _entry_post(u)
        if row and row not in posts:
            posts.append(row)
            continue
        if forms.SHORT_HOST.match(u or ""):
            base = (u or "").split("?")[0]
            if base not in shorts:
                shorts.append(base)
    if len(forms_found) > 1:
        return None, None, None, notice
    if len(forms_found) == 1:
        return (*forms_found[0], _notice(e, forms_found[0][0], notice))
    if resolve and shorts:
        resolved, resolved_posts = [], []
        for u in shorts:
            final = resolve(u)
            got = _as_form(final or "")
            if got and got not in resolved:
                resolved.append(got)
                continue
            row = _entry_post(final or "")
            if row and row not in resolved_posts:
                resolved_posts.append(row)
        if len(resolved) > 1 or (not resolved and len(resolved_posts) > 1):
            return None, None, None, notice
        if len(resolved) == 1:
            return (*resolved[0], _notice(e, resolved[0][0], notice))
        if len(resolved_posts) == 1:
            return (*resolved_posts[0], _notice(e, resolved_posts[0][0], notice))
    for u in (e.get("entry_url"), e.get("candidate_url"), e.get("url")):
        row = _entry_post(u)
        if row:
            return (*row, _notice(e, row[0], notice))
    if len(posts) == 1:
        return (*posts[0], _notice(e, posts[0][0], notice))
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


def _experience_only(text):
    """식사권·체험 제공처럼 매장에서 받는 것은 기프티콘이 아니다. 금액권·쿠폰이 같이 있으면 경품으로 본다."""
    if not _EXPERIENCE.search(text or ""):
        return False
    return not (_GIFTICON.search(text or "") or _GIFTCARD.search(text or "") or _COUPON_MONEY.search(text or ""))


def _classify_prize(text, elec):
    """할인·응모권을 뺀 문구의 경품. 없으면 None."""
    if not text or not text.strip():
        return None
    # '드론으로 촬영'은 경품이 아니라 촬영 방법이다.
    device_text = re.sub(r"드론\s*으로", "", text)
    if (_DEVICE.search(device_text) or elec) and not _ACCESSORY.search(text):
        return "electronics", (elec or [None])[0]
    if _CONV.search(text):
        return "gifticon", "convenience"
    if _CHICKEN.search(text) and (_GIFTICON.search(text) or re.search(r"교촌|굽네|bhc|BBQ|네네|처갓집", text or "", re.I)):
        return "gifticon", "chicken"
    if _COFFEE.search(text):
        return "gifticon", "coffee"
    if _GIFTICON.search(text):
        return "gifticon", "other"
    if _POINTS.search(text) and not _DISCOUNT.search(text):
        return "points", None
    if (_GIFTCARD.search(text) or _COUPON_MONEY.search(text)) and not (_DISCOUNT.search(text) and not re.search(r"상품권|금액권", text)):
        return "giftcard", None
    # 화장품·생활용품·굿즈를 식품보다 먼저 본다. '콜라겐 파운데이션', '조명과 우유', '떡볶이 미니어처'가 식품으로 가지 않게.
    if _BEAUTY.search(text):
        return "beauty", None
    if _HOME.search(text):
        return "household", None
    if _GOODS.search(text):
        return "goods", None
    if _FOOD.search(text):
        return "food", None
    return None


def _one_prize(text, elec):
    """한 문구의 (category, subtype). 실용 경품이 아니면 None.
    같은 문구에 기기와 상품권이 같이 있으면 기기를 대표로 둔다. 케이스·거치대는 기기가 아니다.
    할인만 되는 쿠폰, 응모권, 식사권, 관람권은 경품으로 보지 않는다.
    그 문구 안에 다른 실물·금액권이 있으면 그 경품은 남긴다."""
    if not text or _experience_only(text):
        return None
    body = text
    if not _SPENDABLE.search(text):
        if _DISCOUNT.search(body):
            body = _DISCOUNT.sub(" ", body)
        if _SKIP_PRIZE.search(body):
            body = _SKIP_PRIZE.sub(" ", body)
            body = re.sub(r"CGV|메가박스|롯데\s*시네마", " ", body)
    return _classify_prize(body, elec)


def _prize_texts(e):
    texts = []
    for raw in [*(e.get("prizeAll") or []), e.get("prize") or ""]:
        if raw and raw not in texts:
            texts.append(raw)
    for item in prize_items(e):
        if item not in texts:
            texts.append(item)
    if not texts or all(re.fullmatch(r"(?:안내 페이지 확인 필요|경품|상품|선물)?", t or "") for t in texts):
        title = e.get("title") or ""
        if title:
            texts.append(title)
    return texts


def prize_tag(e):
    """(category, subtype, value_krw, value_basis). 여러 경품이면 첫 실용 경품을 대표로 쓴다."""
    elec = e.get("elec") or None
    chosen_text, cat, sub = None, "other", None
    for text in _prize_texts(e):
        got = _one_prize(text, elec if (elec and _DEVICE.search(text)) else None)
        if not got:
            continue
        # 기기가 있으면 그 경품을 대표로. 없으면 먼저 나온 실용 경품.
        if got[0] == "electronics" or chosen_text is None:
            chosen_text, cat, sub = text, got[0], got[1]
            if got[0] == "electronics":
                break
    if cat != "electronics" and elec:
        chosen_text = next((t for t in _prize_texts(e) if _DEVICE.search(t) and not _ACCESSORY.search(t)), e.get("prize") or "")
        cat, sub = "electronics", elec[0]
    if cat == "other":
        return cat, sub, None, None
    stated = prize_value({"prize": chosen_text or ""})
    if stated is None:
        stated = prize_value(e)
    if stated is not None:
        return cat, sub, stated, "stated"
    approx = _catalog_value(chosen_text or "")
    if approx is not None:
        return cat, sub, approx, "catalog"
    return cat, sub, None, None


def prize_name(e, category):
    """피드에 보여줄 경품 이름. 실용 경품이 뒤에 있으면 그 이름을 쓴다."""
    if category == "other":
        items = prize_items(e)
        return items[0] if items else (e.get("prize") or None)
    elec = e.get("elec") or None
    for text in _prize_texts(e):
        got = _one_prize(text, elec)
        if got and got[0] == category:
            return text
    items = prize_items(e)
    return items[0] if items else (e.get("prize") or None)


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

