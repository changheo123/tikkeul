# 작업 피드 (schema 1.4)

피클처럼 이벤트를 대신 넣는 프로그램용이다. 화면 HTML을 읽지 않는다. 매시간 수집 뒤에 다시 만든다. 인증 없음. 시각은 한국 시간(`+09:00`).

## 주소

| 파일 | 내용 |
|---|---|
| `feed/work/practical.json` | 짧은 항목. 기프티콘·상품권·포인트·전자기기·실물 + 응모 주소 있음 + 불가·현장 방문 아님. 거주지 제한은 `region`으로 표시하고 빼지 않는다. 마감 가까운 순, 같으면 금액 큰 순 |
| `feed/work/practical_nationwide.json` | `practical.json`에서 `region`이 true인 항목을 뺀 것 |
| `feed/work/gifticon.json` | 기프티콘만 |
| `feed/work/giftcard.json` | 상품권·금액권만 |
| `feed/work/points.json` | 포인트·페이·마일리지·캐시·적립금·상금만 |
| `feed/work/electronics.json` | 전자기기만 |
| `feed/work/household.json` | 생활용품만 |
| `feed/work/food.json` | 배송 식품만 |
| `feed/work/beauty.json` | 화장품만 |
| `feed/work/goods.json` | 굿즈만 |
| `feed/work.json` | 진행 중 전체, 최신 등록순 |
| `feed/work/index.json` | cursor, 건수, 날짜 파일 |
| `feed/work/changed/YYYY-MM-DD.json` | 그 날 새로 들어오거나 바뀐 항목 |
| `feed/work/days/YYYY-MM-DD.json` | 그 날 처음 등록된 진행 중 항목 |
| `feed/work/schema.json` | JSON Schema |

예: `https://changheo123.github.io/tikkeul/feed/work/practical.json`

## 이어 받기

1. 처음에는 `practical.json`을 받는다. 항목은 `id`, `entry_url`, 마감, 경품, 로그인·본인인증·지역·방문, 미션 행동만 있다. 같은 `id`의 전체 필드는 `feed/work.json`에 있다.
2. `index.json`의 `cursor`(한국 시각)와 `cursor_date`를 저장한다.
3. 다음부터는 `cursor_date`의 `changed/YYYY-MM-DD.json`과 그 다음 날을 다시 받는다. 같은 날 나중에 바뀐 항목이 그 파일에 있다.
4. `updated_at`이 저장한 `cursor`보다 늦지 않으면 건너뛴다. `id`로 같은 항목을 구분한다. `status: merged`는 `merged_into`로 합쳐져 빠진 항목이다. `status: ended`는 마감된 항목이다.

## 항목

`entry_kind`는 응모 채널이다. `naver_form`은 네이버 폼, `google_form`은 구글 폼, `youtube`는 유튜브 영상, `x`는 X 게시물, `instagram`은 인스타그램 게시물, `other_form`은 그 외 폼, `blog`는 blog.naver.com·cafe.naver.com이라 네이버다. 응모 채널은 entry_kind로 구분한다. 네이버가 막혔으면 entry_kind가 naver_form·blog이거나 requires_login.platforms에 naver가 있는 항목을 건너뛴다. 짧은 항목의 `needs_naver`는 그 조건이거나 미션 단계의 platform이 naver이면 true다. 구글 폼이어도 네이버 로그인을 요구하면 true다. `practical.json`과 `practical_nationwide.json` 머리의 `by_entry_kind`는 그 파일 안의 채널별 건수다.

`entry_url`은 폼이나 게시물이다. `notice_url`은 공지다. 둘은 다를 수 있다. 안내 페이지만 있으면 `entry_url`은 null이다. 짤짤보드에서 온 X 글은 `status` 주소이면서 리트윗·팔로우·인용일 때만 `entry_url`이 된다. 모음 계정이 퍼온 글은 그 조건을 못 채우면 빠진다.

`requires_login.required`, `requires_site_account.required`, `requires_identity_verification.required`, `region_restriction.restricted`, `requires_visit.required`는 true/false/null이다. 1.1의 필드는 그대로 두고 1.2에서 `requires_site_account`, 짧은 항목의 `site_account`·`region`, `practical_nationwide.json`을 더했다. `basis`가 `stated`면 글에 적힌 것이고 `inferred`면 주소·이름으로 정한 것이다. null은 확인하지 못한 것이다.

`requires_login.platforms`는 세션 플랫폼(`naver` `google` `youtube` `instagram` `x` `kakao`)이다. `requires_site_account`는 그 이벤트 사이트나 앱의 자체 회원이다. 국민생각함·EBS·리뷰노트·미블, 브랜드 몰·공공기관 회원가입이 여기 해당한다. 네이버·구글·유튜브·인스타·X 세션만 필요하면 `required`는 false다. 짧은 항목은 `site_account`에 그 값만 있다.

지역 제한은 거주지만이다. 제목·주최(시청·구청)·본문의 시·군·구·도와 시민·구민·군민·도민·거주자·관내·주민등록을 본다. 매장·지점·장소만 있는 지명은 `requires_visit`이고 지역 제한이 아니다. 시청이 주최여도 전국 행사면 제한이 아니다. 짧은 항목의 `region`이 true여도 `practical.json`에는 남고, `practical_nationwide.json`에는 없다.

로그인 추론: 네이버 폼·블로그·카페는 네이버, 유튜브 참여는 유튜브, 인스타 게시물은 인스타, X 게시물은 X. 구글 폼은 파일 업로드·이메일 수집·구글 계정이 있을 때만 로그인, 아니면 불필요. 글에 '없이'라고 있으면 그 문장이 우선한다.

`ineligible.blocked`가 true면 `reasons`에 `ended`(종료), `paid`(유료), `purchase`(구매), `fee`(참가비), `show_invite`(공연초대), `account_open`(계좌·카드), `donation`(기부) 중 해당 값이 있다. 경품 파일에는 이 항목을 넣지 않는다.

`mission.steps`의 `action`은 `comment`, `subscribe`, `follow`, `like`, `fill_form`, `quiz` 등이다. 댓글 키워드는 `keyword`, 글에 적힌 퀴즈 정답은 `answer`, 입력 항목은 `fields`다. 정답은 글에 '정답은 …'처럼 적혀 있을 때만 채운다.

`prize.category`는 `gifticon`, `giftcard`, `points`, `electronics`, `household`, `food`, `beauty`, `goods`, `other`다. 1.2까지의 값은 그대로 두고 1.3에서 `points`, `food`, `beauty`, `goods`를 더했다. 1.4에서는 필드를 지우지 않고 짧은 항목의 `needs_naver`와 머리의 `by_entry_kind`를 더했다. `points`는 네이버페이·카카오페이·토스 포인트·마일리지·캐시·적립금·현금·상금이다. `household` `food` `beauty` `goods`는 집으로 받는 실물이다. 가격만 깎는 할인쿠폰, 응모권, 식사권·매장 체험, 체험단처럼 서비스만 있는 것은 `other`라서 `practical.json`에 없다. 기프티콘 `subtype`은 `coffee`(커피), `convenience`(편의점), `chicken`(치킨), `other`다. `value_basis`가 `catalog`이면 글에 금액이 없어 흔한 상품 가격으로 어림한 값이다.

`sources`는 같은 폼·같은 게시물로 합친 출처 주소다. `form_id`가 같으면 한 건이다.

필드 이름과 열거값은 1.x에서 바꾸거나 지우지 않고 추가만 한다. `index.json`의 `counts.site_account`는 진행 중 전체이고, `counts.practical`은 짧은 목록의 로그인·사이트 가입·지역·전국 건수다.
