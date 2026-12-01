# 광역·기초 지방자치단체 이름. 네트워크 없이 이 목록만 본다.
# 짧은 이름은 바로 뒤가 시민·도민·시·도일 때만 쓴다. 중구·서구처럼 여러 곳에 있는 이름은 구를 붙여야 한다.
import re

# (표기, 정규 이름, short=True면 시민/도민 또는 시/도가 바로 붙을 때만)
_METRO = [
    ("서울특별시", "서울특별시", False), ("서울시", "서울특별시", False), ("서울", "서울특별시", True),
    ("부산광역시", "부산광역시", False), ("부산시", "부산광역시", False), ("부산", "부산광역시", True),
    ("대구광역시", "대구광역시", False), ("대구시", "대구광역시", False), ("대구", "대구광역시", True),
    ("인천광역시", "인천광역시", False), ("인천시", "인천광역시", False), ("인천", "인천광역시", True),
    ("광주광역시", "광주광역시", False), ("광주시", "광주광역시", False), ("광주", "광주광역시", True),
    ("대전광역시", "대전광역시", False), ("대전시", "대전광역시", False), ("대전", "대전광역시", True),
    ("울산광역시", "울산광역시", False), ("울산시", "울산광역시", False), ("울산", "울산광역시", True),
    ("세종특별자치시", "세종특별자치시", False), ("세종시", "세종특별자치시", False), ("세종", "세종특별자치시", True),
    ("경기도", "경기도", False), ("경기", "경기도", True),
    ("강원특별자치도", "강원특별자치도", False), ("강원도", "강원특별자치도", False), ("강원", "강원특별자치도", True),
    ("충청북도", "충청북도", False), ("충북", "충청북도", True),
    ("충청남도", "충청남도", False), ("충남", "충청남도", True),
    ("전북특별자치도", "전북특별자치도", False), ("전라북도", "전북특별자치도", False), ("전북", "전북특별자치도", True),
    ("전라남도", "전라남도", False), ("전남", "전라남도", True),
    ("경상북도", "경상북도", False), ("경북", "경상북도", True),
    ("경상남도", "경상남도", False), ("경남", "경상남도", True),
    ("제주특별자치도", "제주특별자치도", False), ("제주도", "제주특별자치도", False), ("제주", "제주특별자치도", True),
]
_SI = """
수원 성남 고양 용인 부천 안산 안양 남양주 화성 평택 의정부 시흥 파주 김포 광명 군포 이천 오산
하남 양주 구리 안성 포천 의왕 여주 동두천 과천
춘천 원주 강릉 동해 태백 속초 삼척
청주 충주 제천
천안 공주 보령 아산 서산 논산 계룡 당진
전주 군산 익산 정읍 남원 김제
목포 여수 순천 나주 광양
포항 경주 김천 안동 구미 영주 영천 상주 문경 경산
창원 진주 통영 사천 김해 밀양 거제 양산
제주 서귀포
""".split()
_GUN = """
가평 양평 연천 강화 옹진
횡성 영월 평창 정선 철원 화천 양구 인제 고성 양양
보은 옥천 영동 증평 진천 괴산 음성 단양
금산 부여 서천 청양 홍성 예산 태안
완주 진안 무주 장수 임실 순창 고창 부안
담양 곡성 구례 고흥 보성 화순 장흥 강진 해남 영암 무안 함평 영광 장성 완도 진도 신안
군위 의성 청송 영양 영덕 청도 고령 성주 칠곡 예천 봉화 울진 울릉
의령 함안 창녕 남해 하동 산청 함양 거창 합천
""".split()
_GU = """
종로 용산 성동 광진 동대문 중랑 성북 강북 도봉 노원 은평 서대문 마포 양천 구로 금천 영등포
동작 관악 서초 강남 송파 강동
영도 부산진 동래 해운대 사하 금정 연제 수영 사상 기장
수성 달서 달성
미추홀 연수 남동 부평 계양
광산 유성 대덕 울주
""".split()
# 여러 광역에 같이 있는 구. '구'가 적힌 경우에만.
_AMBIG_GU = ["중구", "서구", "동구", "남구", "북구", "강서구"]

def _entries():
    """(표기, 정규 이름, short, suffixed). suffixed만 제목의 시·군·구·도로 쓴다.
    '청도'처럼 줄기 끝이 도·시인 이름은 접미가 아니다."""
    rows = [(s, c, short, (not short) and s.endswith(("시", "군", "구", "도"))) for s, c, short in _METRO]
    suffixed = set()

    def add(surface, canon, short, is_suffixed):
        rows.append((surface, canon, short, is_suffixed))
        if is_suffixed:
            suffixed.add(surface)

    for stem in _SI:
        add(stem + "시", stem + "시", False, True)
        add(stem, stem + "시", False, False)
    for stem in _GUN:
        add(stem + "군", stem + "군", False, True)
        add(stem, stem + "군", False, False)
    for stem in _GU:
        add(stem + "구", stem + "구", False, True)
        add(stem, stem + "구", False, False)
    for name in _AMBIG_GU:
        add(name, name, False, True)
    for surface, _canon, short, is_suffixed in list(rows):
        if is_suffixed:
            suffixed.add(surface)
    rows.sort(key=lambda r: len(r[0]), reverse=True)
    return rows, suffixed


_ENTRIES, _SUFFIXED = _entries()
_PEOPLE = r"시민|구민|군민|도민"
_AFTER = rf"(?:시|군|구|도)?(?:\s*{_PEOPLE}|시|군|구|도)"
# 주민센터·시민공원처럼 시설 이름에 들어간 말은 거주지 조건이 아니다.
_HARD = re.compile(r"시민|구민|군민|도민|거주|관내|주민등록|주민(?!\s*(?:센터|자치|회관))")
# '대상' 단독은 최우수상·금상 같은 상 이름에도 있다. 참여 대상·한정만 약한 단서로 본다.
_SOFT = re.compile(r"한정|(?:참여|응모|신청|모집)\s*대상|(?:시민|구민|군민|도민)\s*대상|만\s*(?:참여|응모|신청)")
_AWARD = re.compile(r"금상|은상|동상|최우수|우수상|장려|대상\s*[,·]")
_NATION = re.compile(r"전국|대한민국|거주지\s*무관|지역\s*제한\s*(?:없|없이)|누구나")
# '1만원'의 만은 지역 한정(시민만, 관내)이 아니다.
_LOCAL_LOCK = re.compile(r"한정|관내|거주|주민등록|(?:시민|구민|군민|도민|거주자)\s*만|만\s*(?:참여|응모|신청)")
_VENUE = re.compile(r"매장|지점|스토어|팝업|행사장|방문|에서\s*(?:진행|개최)|장소\s*[:：]|점\s*(?:에서|방문|매장)")
_STORE_BRACKET = re.compile(r"\[[^\]/]{1,8}/[^\]/]{1,8}\]")
_FACILITY_TAIL = re.compile(r"(?:시|군|구|도)?(?:청)?\s*(?:시민|구민|군민|도민)\s*(?:공원|회관|센터|체육|문화|복지)")
_OFFICE = re.compile(r"([가-힣]{2,8}?)(?:특별시|광역시|특별자치시|특별자치도|시청|구청|군청|도청)")


def _at_word(text, i):
    """앞 글자가 한글이면 더 긴 이름(강남구 안의 남구)의 일부다."""
    return i == 0 or not ("가" <= text[i - 1] <= "힣")


def _person_title(rest):
    """시장·도지사·구청장 같은 사람 직함. 제주도지사상은 지역 제한이 아니다."""
    return rest.startswith(("지사", "시장", "군수", "구청장", "교육감"))


def _hit(surface, text, short):
    """표기가 거주지 단서와 같은 자리에 있으면 시작 위치. 아니면 -1.
    '순천시민', '순천시청 시민', '이천시 거주자'를 같은 이름으로 본다."""
    tail = (
        r"(?:특별시|광역시|특별자치시|특별자치도|도|시)?(?:청)?\s*(?:시민|도민|거주|관내|주민)"
        if short else
        r"(?:시|군|구|도)?(?:청)?\s*(?:시민|구민|군민|도민|거주|관내|주민등록|주민)"
    )
    start = 0
    while True:
        i = text.find(surface, start)
        if i < 0:
            return -1
        rest = text[i + len(surface):]
        if rest.startswith("점") or not _at_word(text, i) or _person_title(rest):
            start = i + max(len(surface), 1)
            continue
        if re.match(tail, rest) and not _FACILITY_TAIL.match(rest):
            return i
        # '서울, 경기 거주'처럼 쉼표 뒤에 거주지 단서가 있는 짧은 이름
        if short and rest[:1] in ",·/)]" and _HARD.search(text):
            return i
        if surface in _SUFFIXED and _HARD.search(text[max(0, i - 6):i + len(surface) + 16]):
            return i
        start = i + max(len(surface), 1)


def _canon(surface, canon, text):
    """경기도 광주시는 광주광역시가 아니다."""
    if surface in ("광주시", "광주") and "경기" in (text or "") and "광주광역시" not in (text or ""):
        return "광주시"
    return canon


def names_in(text, hard_only=True):
    """문장 안의 자치단체 정규 이름. hard_only면 시민·거주 같은 단서가 있어야 한다."""
    if not text:
        return []
    if hard_only and not _HARD.search(text):
        return []
    found = []
    for surface, canon, short, _suffixed in _ENTRIES:
        if short and not hard_only:
            continue
        if hard_only:
            ok = _hit(surface, text, short) >= 0
        else:
            ok = surface in _SUFFIXED and _bounded_surface(text, surface)
        canon = _canon(surface, canon, text)
        if ok and canon not in found:
            found.append(canon)
    return found


def _bounded_surface(text, surface):
    start = 0
    while True:
        i = text.find(surface, start)
        if i < 0:
            return False
        rest = text[i + len(surface):]
        if _at_word(text, i) and not rest.startswith("점") and not _person_title(rest):
            return True
        start = i + max(len(surface), 1)


def residency_clauses(parts):
    """(지역 이름 목록, 근거 문장, basis). 없으면 ([], None, None).
    전국·매장·지점·장소만 있는 문장은 거주지 제한이 아니다."""
    stated_names, stated_reason = [], None
    inferred_names, inferred_reason = [], None
    for raw in parts:
        for clause in re.split(r"[\n.!?]", raw or ""):
            clause = clause.strip()
            if not clause or len(clause) > 180:
                continue
            body = _STORE_BRACKET.sub(" ", clause)
            if _NATION.search(body) and not _LOCAL_LOCK.search(body):
                continue
            if _VENUE.search(body) and not _HARD.search(body):
                continue
            if _AWARD.search(body) and not _HARD.search(body):
                continue
            if _HARD.search(body):
                for name in names_in(body, hard_only=True):
                    if name not in stated_names:
                        stated_names.append(name)
                if stated_names and stated_reason is None:
                    stated_reason = clause[:80]
            elif _SOFT.search(body):
                for name in names_in(body, hard_only=False):
                    if name not in inferred_names:
                        inferred_names.append(name)
                if inferred_names and inferred_reason is None:
                    inferred_reason = clause[:80]
    if stated_names:
        return stated_names, stated_reason, "stated"
    if inferred_names:
        return inferred_names, inferred_reason, "inferred"
    return [], None, None


def _nation_without_lock(text):
    return bool(_NATION.search(text or "") and not _LOCAL_LOCK.search(text or ""))


def suffixed_in(text):
    """'순천시'처럼 시·군·구·도가 붙은 이름. 지점·직함·더 긴 이름 속의 조각은 뺀다."""
    found = []
    text = text or ""
    for surface in sorted(_SUFFIXED, key=len, reverse=True):
        if not _bounded_surface(text, surface):
            continue
        canon = _canon(surface, next(c for s, c, _short, _suf in _ENTRIES if s == surface), text)
        if canon not in found:
            found.append(canon)
    return found


def from_title(title):
    """제목의 자치단체. (이름 목록, basis). 매장·장소·전국 문구만 있으면 빈 목록."""
    raw = _STORE_BRACKET.sub(" ", title or "")
    if _VENUE.search(raw) and not _HARD.search(raw):
        return [], None
    hard = names_in(raw, hard_only=True)
    if hard:
        return hard, "stated"
    if _nation_without_lock(raw):
        return [], None
    names = suffixed_in(raw)
    if names:
        return names, "inferred"
    return [], None


def host_region(org):
    """주최 이름이 자치단체·시청·구청이면 정규 이름. 지점 이름은 아니다."""
    name = office_name(org)
    if name:
        return name
    org = re.sub(r"\s+", "", org or "")
    if not org or "점" in org:
        return None
    for surface, canon, short, _suf in _ENTRIES:
        if short:
            continue
        if org == surface or org == canon:
            return canon
    return None


def detect(title, org, extra_texts):
    """(지역 이름, 근거 문장, basis). 시청이 전국 행사를 열면 주최만으로 제한하지 않는다."""
    stated, inferred = [], []
    why = None

    def add(names, basis, reason):
        nonlocal why
        if basis == "stated":
            for n in names:
                if n not in stated:
                    stated.append(n)
        else:
            for n in names:
                if n not in stated and n not in inferred:
                    inferred.append(n)
        if names and why is None and reason:
            why = reason[:80]

    tnames, tbasis = from_title(title)
    add(tnames, tbasis or "inferred", title)
    blob = "\n".join(x for x in (title, org, *(extra_texts or [])) if x)
    if not _nation_without_lock(blob):
        add(suffixed_in(org), "inferred", org)
        host = host_region(org)
        if host == "광주광역시" and "경기" in (org or "") and "광주광역시" not in (org or ""):
            host = "광주시"
        if host:
            add([host], "inferred", org)
    cnames, cwhy, cbasis = residency_clauses(extra_texts or [])
    if cbasis:
        add(cnames, cbasis, cwhy)
    if stated:
        return stated, why, "stated"
    if inferred:
        return inferred, why, "inferred"
    return [], None, None


def office_name(org):
    """시청·구청처럼 주최가 자치단체면 정규 이름. 아니면 None. 이것만으로 제한을 확정하지 않는다."""
    m = _OFFICE.search(org or "")
    if not m:
        return None
    stem = m.group(1)
    for surface, canon, _short, _suf in _ENTRIES:
        if surface == stem:
            return canon
    return None
