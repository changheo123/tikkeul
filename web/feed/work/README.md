# 작업 피드 (schema 1.0)

피클처럼 이벤트를 대신 넣는 프로그램용이다. 화면 HTML을 읽지 않는다. 매시간 수집 뒤에 다시 만든다. 인증 없음. 시각은 한국 시간(`+09:00`).

## 주소

| 파일 | 내용 |
|---|---|
| `feed/work/practical.json` | 기프티콘·상품권·전자기기 + 응모 주소 있음 + 불가 아님 |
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

1. 처음에는 `practical.json`(또는 필요한 경품 파일)을 받는다.
2. `index.json`의 `cursor`를 저장한다.
3. 다음부터는 `cursor`의 날짜 이후 `changed/YYYY-MM-DD.json`만 받는다.
4. `updated_at`이 저장한 시각보다 늦지 않으면 건너뛴다. `id`로 같은 항목을 구분한다.

## 항목

`entry_url`은 폼이나 게시물이다. `notice_url`은 공지다. 둘은 다를 수 있다. 안내 페이지만 있으면 `entry_url`은 null이다.

`requires_login.required`, `requires_identity_verification.required`, `region_restriction.restricted`는 true/false/null이다. null은 글에서 확인하지 못한 것이다.

`ineligible.blocked`가 true면 `reasons`에 `ended`(종료), `paid`(유료), `purchase`(구매), `fee`(참가비), `show_invite`(공연초대), `account_open`(계좌·카드), `donation`(기부) 중 해당 값이 있다. 경품 파일에는 이 항목을 넣지 않는다.

`mission.steps`의 `action`은 `comment`, `subscribe`, `follow`, `like`, `fill_form`, `quiz` 등이다. 댓글 키워드는 `keyword`, 글에 적힌 퀴즈 정답은 `answer`, 입력 항목은 `fields`다. 정답은 글에 '정답은 …'처럼 적혀 있을 때만 채운다.

`prize.category`는 `gifticon`, `giftcard`, `electronics`, `household`, `other`다. 기프티콘 `subtype`은 `coffee`(커피), `convenience`(편의점), `chicken`(치킨), `other`다. `value_basis`가 `catalog`이면 글에 금액이 없어 흔한 상품 가격으로 어림한 값이다.

`sources`는 같은 폼·같은 게시물로 합친 출처 주소다. `form_id`가 같으면 한 건이다.

필드 이름과 열거값은 1.x에서 바꾸거나 지우지 않고 추가만 한다.
