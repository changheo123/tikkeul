# 작업 피드 (schema 1.0)

피클처럼 이벤트를 대신 넣는 프로그램용이다. 화면 HTML을 읽지 않는다. 매시간 수집 뒤에 다시 만든다. 인증 없음. 시각은 한국 시간(`+09:00`).

## 주소

| 파일 | 내용 |
|---|---|
| `feed/work/practical.json` | 짧은 항목. 기프티콘·상품권·전자기기 + 응모 주소 있음 + 불가·현장 방문 아님. 마감 가까운 순, 같으면 금액 큰 순 |
| `feed/work/gifticon.json` | 기프티콘만 |
| `feed/work/giftcard.json` | 상품권·페이·포인트만 |
| `feed/work/electronics.json` | 전자기기만 |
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

`entry_url`은 폼이나 게시물이다. `notice_url`은 공지다. 둘은 다를 수 있다. 안내 페이지만 있으면 `entry_url`은 null이다. 짤짤보드에서 온 X 글은 `status` 주소이면서 리트윗·팔로우·인용일 때만 `entry_url`이 된다. 모음 계정이 퍼온 글은 그 조건을 못 채우면 빠진다.

`requires_login.required`, `requires_identity_verification.required`, `region_restriction.restricted`, `requires_visit.required`는 true/false/null이다. `basis`가 `stated`면 글에 적힌 것이고 `inferred`면 주소로 정한 것이다. null은 확인하지 못한 것이다. 지역 제한은 거주지만이다. 매장에 가야 하는 이벤트는 `requires_visit`이고 지역 제한이 아니다.

로그인 추론: 네이버 폼·블로그·카페는 네이버, 유튜브 참여는 유튜브, 인스타 게시물은 인스타, X 게시물은 X. 구글 폼은 파일 업로드·이메일 수집·구글 계정이 있을 때만 로그인, 아니면 불필요. 글에 '없이'라고 있으면 그 문장이 우선한다.

`ineligible.blocked`가 true면 `reasons`에 `ended`(종료), `paid`(유료), `purchase`(구매), `fee`(참가비), `show_invite`(공연초대), `account_open`(계좌·카드), `donation`(기부) 중 해당 값이 있다. 경품 파일에는 이 항목을 넣지 않는다.

`mission.steps`의 `action`은 `comment`, `subscribe`, `follow`, `like`, `fill_form`, `quiz` 등이다. 댓글 키워드는 `keyword`, 글에 적힌 퀴즈 정답은 `answer`, 입력 항목은 `fields`다. 정답은 글에 '정답은 …'처럼 적혀 있을 때만 채운다.

`prize.category`는 `gifticon`, `giftcard`, `electronics`, `household`, `other`다. 기프티콘 `subtype`은 `coffee`(커피), `convenience`(편의점), `chicken`(치킨), `other`다. `value_basis`가 `catalog`이면 글에 금액이 없어 흔한 상품 가격으로 어림한 값이다.

`sources`는 같은 폼·같은 게시물로 합친 출처 주소다. `form_id`가 같으면 한 건이다.

필드 이름과 열거값은 1.x에서 바꾸거나 지우지 않고 추가만 한다.
