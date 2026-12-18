# 디자인 시스템 — '수업 교안지'

시니어 강사 비서의 화면은 **강사가 책상 위에 펼쳐 둔 수업 교안**처럼 보여야 합니다. 서비스가 만드는 결과물이 강의안과 그림 실습지이므로, 화면도 종이의 언어(괘선, 서식 머리표, 빨간펜, 형광펜)를 씁니다. SaaS 랜딩 템플릿의 언어(눈썹 문구, 두 색 제목, 파스텔 상자 속 카드, 원 안의 01·02·03 배지, 아이콘 타일 로고)는 쓰지 않습니다.

- 원본 디자인 시스템(토큰·컴포넌트 미리보기): https://claude.ai/artifact/1qKvqDUy3PgoTzoog5pR1t
- 코드 기준: `web/static/product.css` (product_base.html을 쓰는 화면: 랜딩, 대시보드)

## 1. 원칙

1. **종이처럼.** 바탕 `--bg` 위에 시트 `--paper` 한 겹. 구분은 색 상자가 아니라 괘선(`--line`)으로.
2. **실제 결과물을 보여준다.** 기능 아이콘 카드 대신 강의안·실습지 시트 그대로.
3. **크게, 천천히.** 본문 17~18px, 버튼 높이 52px(헤더 44px). 터치 영역 44px 이상.
4. **표시는 아껴서.** 빨간펜·형광펜은 '여기를 보세요'라는 뜻일 때만. 한 화면에 동그라미 최대 2개.

## 2. 토큰 (product.css `:root`)

기존 변수 이름은 대시보드가 쓰고 있어 유지하고, 값만 바꿨습니다.

| CSS 변수 | 디자인 시스템 이름 | 값 | 쓰는 곳 |
| --- | --- | --- | --- |
| `--bg` | paper | `#f6f3ec` | 페이지 바탕, 헤더 |
| `--paper` | sheet | `#fffdf8` | 시트·카드·준비물 상자 |
| `--ink` | ink | `#1b1d1a` | 본문·제목, 포커스 링 |
| `--muted` | ink-muted | `#565951` | 보조 설명, 표 머리, 캡션 (4.5:1 이상) |
| `--line` | rule | `#d8d2c3` | 괘선, 시트 테두리 |
| `--rule-strong` | rule-strong | `#1b1d1a` | 표·목록 맨 윗줄 2px, 꼬리 윗선 |
| `--green` / `--on-green` | green | `#1f5a3f` / `#fff` | 주요 버튼, 진행표의 분(分) 숫자만 |
| `--soft` | green-tint | `#e2eadf` | 실습지 일러스트 면. **섹션 배경 금지** |
| `--redpen` | redpen | `#c23d1a` | 빨간펜 동그라미 전용. 버튼·오류색 금지 |
| `--highlight` | highlight | `#f3dc7a` | 형광펜 띠(`.hl`). 위 글자는 `--ink` |
| `--warm` | — | `#f7eacf` | 시스템 안내(`.notice`) |
| `--sheet-offset` | sheet-offset | `3px 3px 0 #d8d2c3` | 시트의 평평한 그림자. 흐림 그림자 금지 |

간격은 4·8·12·16·24·32·48·80px 단계, 모서리는 시트·표 0, 버튼·입력 4px, 실제로 둥근 것만 999px.

## 3. 글꼴

- 제목(h1~h3, `.brand`, 시트 제목, 실습지 문장): `var(--serif)` 명조 700/600.
- 본문·버튼: `var(--sans)`.
- 시간·쪽수: 같은 sans에 `font-variant-numeric: tabular-nums`.
- **웹폰트를 쓰지 않습니다.** CSP가 `default-src 'self'; style-src 'self'`라 Google Fonts를 못 불러옵니다. 현재는 기기 명조(Noto Serif CJK KR / AppleMyungjo / Batang)에 기대며, 기기마다 명조 모양이 조금 다릅니다. → 후속 작업 A 참고.
- 제목은 한 가지 색입니다. 둘째 줄만 초록으로 칠하거나 `<em>`으로 기울이지 않습니다.

## 4. 컴포넌트 (클래스)

| 이름 | 클래스 | 규칙 |
| --- | --- | --- |
| 주요 버튼 | `.btn` | 화면당 하나. 초록, hover 시 ink |
| 테두리 버튼 | `.btn.alt` | 보조 행동(로그인, 로그아웃) |
| 밑줄 링크 | `.textlink` | 두 번째 버튼 대신. hover 시 밑줄이 빨간펜색 |
| 빨간펜 동그라미 | `.pen` + `svg.pen-mark` | 감쌀 글자를 `.pen`에 넣고 landing.html의 SVG 경로를 그대로 복사 |
| 형광펜 | `mark.hl` | 한 문단에 한 번 |
| 시트 | `.sheet` (+ 뒤에 한 장 더: `.stack`) | 서식 라벨 `.sheet-kicker`, 머리표 `.sheet-meta`, 진행표 `.plan` |
| 준비물 | `dl.supplies` | 숨은 조건(API 키 등)을 앞에 체크 목록으로 |
| 준비 순서 | `ol.prep` | 번호·내용·'남는 것' 3칸 괘선 표. 원 배지 금지 |
| 탭 | `.sample-choice` 라디오 + `.tabs label` | 랜딩은 `script-src 'none'`이라 JS 없이 CSS로 전환 |

## 5. 글쓰기

- 강사에게: 합니다체. "가르칠 주제를 정하면 공식 자료를 확인하고…"
- 수강생 실습지: 해요체, 한 문장 한 동작. "사진을 고르는 버튼을 눌러요."
- 이모지·감탄사·과장("혁신적인 AI") 없음. 지어낸 숫자·후기·로고 띠 금지.

## 6. 이번에 바뀐 것 (branch `design/kyoan-landing`)

| 파일 | 내용 |
| --- | --- |
| `web/static/product.css` | 토큰 교체, 머리·버튼·랜딩 재작성. 대시보드 규칙(7번 구역)은 원본 그대로 |
| `web/templates/landing.html` | 눈썹 문구 제거, 한 색 명조 제목 + 빨간펜, 준비물 목록, 겹친 시트 예시, 괘선 준비 순서, 꼬리 |
| `web/templates/product_base.html` | 초록 타일 아이콘 로고 제거(명조 글자 이름), 비로그인 헤더에 '수업 자료 예시' 링크 |

## 7. 후속 작업 (Codex에게)

우선순위 순입니다. 각 작업 뒤에 8번 검증을 돌려 주세요.

- **B. 대시보드(home.html) 정리** — product.css 7번 구역의 하드코딩 색(`#e5efe4 #cedfce #f0f3ec #e1e9df #edf3eb #8c9a90 #f9fbf7 #225842 #694218`)을 토큰으로 바꾸고, `.next`(연두 상자)를 `.sheet` 스타일로, `.box`·`.balance`·`dialog`의 둥근 모서리(8~14px)를 0 또는 4px로. `.eyebrow`("강사 작업실", "새 수업")는 지우거나 `.sheet-kicker`처럼 바꾸기.
- **C. 계정 화면(auth.css, base.html)** — 로그인·회원가입·키 설정은 아직 예전 스타일. 같은 토큰을 auth.css `:root`에 맞추고, 템플릿의 영문 눈썹 문구("ACCOUNT · 안전한 시작")를 없애기. 문구 변경은 `tests.py`의 assertContains와 함께 확인.
- **D. 작업 화면(chat.css, worksheets.css)** — 강의 준비 대화·그림 실습지 편집기. 기능 화면이라 레이아웃은 건드리지 말고 색·모서리·글꼴 토큰만 맞추기. 실습지의 '누를 곳 표시'(marker)는 이미 빨간 원이므로 `--redpen`으로 통일.
- **A. 명조 웹폰트 자체 호스팅(선택)** — 기기별 명조 차이를 없애려면 Noto Serif KR 600/700을 한글 범위로 subset해 woff2로 저장하고, `views.py`의 고정 파일 라우트 방식(`product_css`처럼 경로 하나씩)으로 서빙. CSP의 `default-src 'self'`로 충분하며 `font-src`를 열 필요는 없음. 임의 경로를 서빙하는 라우트는 만들지 말 것.
- **E. 오래된 테스트 정리** — `test_reference_design.py`, `deploy/verify_landing_public.py`, `deploy/verify_password_signup.py`가 지금 랜딩에 없는 `.landing-start` 뒤 문단·`.eyebrow` 크기를 검사함. 새 구조(`.pen`, `.supplies`, `.prep`)에 맞춰 고치기.

### 공통 적용 위치

공통 토큰의 원본은 `web/static/design-tokens.css`입니다. 랜딩·홈, 계정·작업 화면, 읽기 전용 공유 실습지의 세 기본 템플릿이 이 파일을 개별 화면 CSS보다 먼저 로드합니다. 화면 CSS는 토큰만 참조하고, 편집기·인쇄·전체화면의 동작과 배치는 그대로 유지합니다.

## 8. 검증

```bash
export SENIOR_ENV=local SENIOR_SECRET_KEY=$(python3 -c 'import secrets;print(secrets.token_urlsafe(40))') \
  SENIOR_ALLOWED_HOSTS=127.0.0.1,localhost,testserver SENIOR_SITE_URL=http://127.0.0.1:8784 \
  SENIOR_EMAIL_VERIFICATION=none SENIOR_DB_PATH=/tmp/senior-dev/db.sqlite3
mkdir -p /tmp/senior-dev && python3 web/manage.py migrate
python3 web/manage.py test web.server.accounts.tests web.server.accounts.test_navigation_ux \
  web.server.accounts.test_password_only web.server.accounts.test_workspace_contract web.server.accounts.test_public_https
python3 web/manage.py runserver 127.0.0.1:8784   # / 와 /home/ 을 1280px·390px에서 확인
```

- 위 테스트 묶음은 **이번 변경 전에도 13건이 실패**합니다(세션 키·순서 비교 등 기존 문제). 변경 전후 실패 목록이 같으면 통과로 봅니다.
- 화면 확인: 가로 스크롤 없음(390px), 탭 전환이 JS 없이 됨, 키보드 Tab으로 탭·버튼에 2px 포커스 링, 콘솔 CSP 오류 없음.
- 인라인 `style=""`·`<style>`·인라인 스크립트를 넣지 말 것(CSP에 막힘).
