# 에이전트용 안내

화면(HTML)은 사람이 보는 목록이다. 자동 응모 에이전트(피클)는 아래 JSON만 읽는다. 수집·분류·중복 제거는 규칙으로 하고 LLM을 쓰지 않는다.

## 받을 주소

사이트: `https://changheo123.github.io/tikkeul/`

| 파일 | 용도 |
|---|---|
| `feed/work/practical.json` | 기프티콘·상품권·전자기기이면서 응모 주소가 있고, 유료·종료 등 불가 사유가 없는 것. 먼저 이것을 읽는다 |
| `feed/work/gifticon.json` | 기프티콘(커피·편의점·치킨·그 외) |
| `feed/work/giftcard.json` | 상품권·페이·포인트 |
| `feed/work/electronics.json` | 전자기기 |
| `feed/work.json` | 진행 중 전체. 최신 등록순 |
| `feed/work/index.json` | `cursor`(생성 시각), 건수, 날짜 파일 목록 |
| `feed/work/changed/YYYY-MM-DD.json` | 그 날 등록되거나 내용이 바뀐 항목(종료로 바뀐 것도 포함) |
| `feed/work/days/YYYY-MM-DD.json` | 그 날 처음 등록된 진행 중 항목 |
| `feed/work/schema.json` | JSON Schema |
| `feed/work/README.md` | 필드 설명 |

이미 받아 둔 뒤에는 `index.json`의 `cursor`보다 나중 날짜의 `changed` 파일만 받고, 각 항목의 `updated_at`이 저장해 둔 시각보다 늦은 것만 처리한다. `id`는 바뀌지 않는다.

## 필드

- `entry_url`: 구글폼·네이버폼·유튜브 영상·인스타 게시물처럼 실제로 여는 주소. 안내 페이지뿐이면 `null`. `notice_url`은 공지 주소로 따로 둔다.
- `form_id`: `google:…`, `naver:…`, `youtube:…`처럼 맞춘 키. 같은 키는 한 건으로 합쳐져 있고 `sources`에 출처가 있다.
- `requires_login`: `{required, platforms}`. `platforms`는 `naver` `google` `instagram` `youtube` `kakao` `x`.
- `requires_identity_verification`: `{required, methods}`. `methods`는 `pass` `sms` `phone` `cert`.
- `region_restriction`: `{restricted, regions, reason}`.
- `ineligible`: `{blocked, reasons}`. `reasons`는 `ended` `paid` `purchase` `fee` `show_invite` `account_open` `donation`.
- `mission.steps[]`: `action`(`comment` `subscribe` `follow` `like` `fill_form` `quiz` …), `keyword`, `answer`, `fields`, `platform`. `mission.deadline`, `mission.announce_at`, `mission.announce_methods`.
- `prize.category`: `gifticon` `giftcard` `electronics` `household` `other`. 기프티콘 `subtype`은 `coffee` `convenience` `chicken` `other`. `value_krw`는 글에 적힌 금액(`stated`)이거나, 아메리카노·치킨처럼 흔한 상품의 대략값(`catalog`).
- `first_seen`, `updated_at`: 이 사이트에 처음 들어온 시각과 마지막으로 내용이 바뀐 시각. 없는 옛 항목은 등록일 0시다.

`null`은 확인하지 못했다는 뜻이다. `required: false`는 글에 '없이'라고 적혀 있을 때만이다.

응모 전에 `notice_url`의 조건을 확인하고, 로그인이 필요한 계정·본인인증은 사람 계정을 쓴다. `auto` 피드(`feed/auto.json`)는 사람 계정 없이 폼만으로 끝나는 더 좁은 목록이다.
