# 에이전트용 안내

화면(HTML)은 사람이 보는 목록이다. 자동 응모 에이전트(피클)는 아래 JSON만 읽는다. 수집·분류·중복 제거는 규칙으로 하고 LLM을 쓰지 않는다.

## 받을 주소

사이트: `https://changheo123.github.io/tikkeul/`

| 파일 | 용도 |
|---|---|
| `feed/work/practical.json` | 기프티콘·상품권·포인트·전자기기·실물(생활용품·식품·화장품·굿즈)이면서 응모 주소가 있고, 유료·종료·현장 방문이 아닌 것. 먼저 이것을 읽는다. 거주지 제한은 `region: true`로 표시만 하고 빼지 않는다 |
| `feed/work/practical_nationwide.json` | `practical.json`과 같고, `region`이 true인 항목만 뺀 것 |
| `feed/work/gifticon.json` | 기프티콘(커피·편의점·치킨·그 외) |
| `feed/work/giftcard.json` | 상품권·금액권 |
| `feed/work/points.json` | 포인트·페이·마일리지·캐시·적립금·상금 |
| `feed/work/electronics.json` | 전자기기 |
| `feed/work/household.json` | 생활용품 |
| `feed/work/food.json` | 배송되는 식품 |
| `feed/work/beauty.json` | 화장품 |
| `feed/work/goods.json` | 굿즈 |
| `feed/work.json` | 진행 중 전체. 최신 등록순 |
| `feed/work/index.json` | `cursor`(생성 시각), 건수, 날짜 파일 목록 |
| `feed/work/changed/YYYY-MM-DD.json` | 그 날 등록되거나 내용이 바뀐 항목(종료로 바뀐 것도 포함) |
| `feed/work/days/YYYY-MM-DD.json` | 그 날 처음 등록된 진행 중 항목 |
| `feed/work/schema.json` | JSON Schema |
| `feed/work/README.md` | 필드 설명 |

이미 받아 둔 뒤에는 `index.json`의 `cursor_date`에 해당하는 `changed` 파일과 그 다음 날을 다시 받고, 각 항목의 `updated_at`이 저장해 둔 `cursor`보다 늦은 것만 처리한다. 같은 날 나중에 바뀐 항목을 빠뜨리지 않기 위해서다. `id`는 바뀌지 않는다. `status: ended`는 마감, `status: merged`는 다른 `id`로 합쳐진 것이다.

## 필드

- `entry_kind`: 응모 채널. `naver_form` 네이버 폼, `google_form` 구글 폼, `youtube` 유튜브, `x` X, `instagram` 인스타, `other_form` 그 외 폼, `blog`는 blog.naver.com·cafe.naver.com이라 네이버다. 네이버가 막혔으면 `naver_form`·`blog`이거나 `requires_login.platforms`에 `naver`가 있는 항목을 건너뛴다. 짧은 항목의 `needs_naver`는 그 조건이거나 미션 단계에 `naver`가 있으면 true다.
- `entry_url`: 구글폼·네이버폼·유튜브 영상·인스타 게시물처럼 실제로 여는 주소. 안내 페이지뿐이면 `null`. `notice_url`은 공지 주소로 따로 둔다.
- `form_id`: `google:…`, `naver:…`, `youtube:…`처럼 맞춘 키. 같은 키는 한 건으로 합쳐져 있고 `sources`에 출처가 있다.
- `requires_login`: `{required, platforms, basis}`. `platforms`는 `naver` `google` `instagram` `youtube` `kakao` `x`. `basis`는 `stated`(글에 적힘) 또는 `inferred`(주소·플랫폼으로 정함). 세션이 있는 곳(네이버·구글·유튜브·인스타·X)의 로그인이다.
- `requires_site_account`: `{required, site, basis}`. 이벤트 사이트·앱의 자체 회원. 세션 플랫폼만 필요하면 `required`는 false다. `site`는 국민생각함·EBS·리뷰노트·미블처럼 알려진 곳이고, 없으면 null이다. 짧은 항목의 `site_account`는 이 `required`만 둔다.
- `requires_identity_verification`: `{required, methods, basis}`. `methods`는 `pass` `sms` `phone` `cert`.
- `region_restriction`: `{restricted, regions, reason, basis}`. 거주지 제한만이다. `regions`는 시·군·구·도 이름이다. 매장 방문·지점·장소만 있는 지명은 `requires_visit`이고 지역 제한이 아니다. 시청이 열어도 전국 행사면 false다. 짧은 항목의 `region`은 `restricted`와 같다.
- `requires_visit`: `{required, basis, reason}`. 현장에 가야 하면 true. `practical.json`에는 넣지 않는다.
- `ineligible`: `{blocked, reasons}`. `reasons`는 `ended` `paid` `purchase` `fee` `show_invite` `account_open` `donation`.
- `mission.steps[]`: `action`(`comment` `subscribe` `follow` `like` `fill_form` `quiz` …), `keyword`, `answer`, `fields`, `platform`. `mission.deadline`, `mission.announce_at`, `mission.announce_methods`.
- `prize.category`: `gifticon` `giftcard` `points` `electronics` `household` `food` `beauty` `goods` `other`. `points`는 네이버페이·카카오페이·토스 포인트·마일리지·캐시·적립금·현금·상금이다. `food` `beauty` `household` `goods`는 배송되는 실물이다. 기프티콘 `subtype`은 `coffee` `convenience` `chicken` `other`. `value_krw`는 글에 적힌 금액(`stated`)이거나, 아메리카노·치킨처럼 흔한 상품의 대략값(`catalog`). 경품이 여러 개면 그 가운데 실용 경품을 대표로 둔다. 가격만 깎는 할인쿠폰, 응모권, 식사권·매장 체험, 체험단 원고료는 `other`이고 `practical.json`에 넣지 않는다.
- `first_seen`, `updated_at`: 이 사이트에 처음 들어온 시각과 마지막으로 내용이 바뀐 시각. 없는 옛 항목은 등록일 0시(한국 시간). `id`는 같은 폼·게시물이 나중에 더 보여도 먼저 등록된 것을 유지한다.

`practical.json`은 짧은 항목만 있다. 마감이 가까운 순이고, 마감이 같으면 금액이 큰 순이다. `site_account`와 `region`은 참/거짓/미확인이다. 거주지 제한 항목도 여기 있고, 빼려면 `practical_nationwide.json`을 쓴다. 전체 필드는 `feed/work.json`에서 같은 `id`로 본다. `index.json`의 `counts.practical`에 로그인·사이트 가입·지역·전국 건수가 있다.

짤짤보드(`zzalzzalboard.xyz/api/events`)의 `entry_url`은 `applyUrl`이다. 인스타 게시물·구글폼·네이버폼은 그대로 받는다. X는 `x.com` 또는 `twitter.com`의 `status` 글이고 참여 방법이 리트윗·팔로우·인용일 때만 응모 주소로 쓴다. `@asyoopupa` 같은 모음 계정의 글과 `X 그록봇`이 퍼온 글은 그 조건을 못 채우면 넣지 않는다.

`null`은 확인하지 못했다는 뜻이다. `basis: stated`인 `required: false`는 글에 '없이'라고 적혀 있을 때다. `basis: inferred`는 규칙으로 정한 값이다. 네이버 폼·블로그·카페, 유튜브·인스타·X 참여는 로그인이 필요하고, 구글 폼은 파일 업로드·이메일 수집·구글 계정이 아니면 로그인 불필요로 본다.

응모 전에 `notice_url`의 조건을 확인하고, 로그인이 필요한 계정·본인인증은 사람 계정을 쓴다. `auto` 피드(`feed/auto.json`)는 사람 계정 없이 폼만으로 끝나는 더 좁은 목록이다.
