# 디자인 시스템 — '수업 교안지'

수업공방의 화면은 **강사가 책상 위에 펼쳐 둔 수업 교안**처럼 보여야 합니다. 서비스가 만드는 결과물이 강의안과 그림 실습지이므로, 화면도 종이의 언어(괘선, 서식 머리표, 빨간펜, 형광펜)를 씁니다. SaaS 랜딩 템플릿의 언어(눈썹 문구, 두 색 제목, 파스텔 상자 속 카드, 원 안의 01·02·03 배지, 아이콘 타일 로고)는 쓰지 않습니다.

- 원본 디자인 시스템(토큰·컴포넌트 미리보기): https://claude.ai/artifact/1qKvqDUy3PgoTzoog5pR1t
- 적용 기준: 교안지 ZIP을 바탕으로 Juice HTML의 종이색·편집형 타이포그래피·여백을 반영합니다. HTML의 가짜 수업·버튼·오류 상태는 공개 페이지에 넣지 않습니다.
- 공통 토큰: `web/static/design-tokens.css`. 화면별 CSS는 기존 실제 기능과 구조에 토큰을 적용합니다.

## 1. 원칙

1. **종이처럼.** 바탕 `--bg` 위에 시트 `--paper` 한 겹. 구분은 색 상자가 아니라 괘선(`--line`)으로.
2. **실제 결과물을 보여준다.** 기능 아이콘 카드 대신 강의안·실습지 시트 그대로.
3. **크게, 천천히.** 기본 본문 18px, 버튼 높이 52px(헤더 44px). 터치 영역 44px 이상.
4. **표시는 아껴서.** 빨간펜·형광펜은 '여기를 보세요'라는 뜻일 때만. 한 화면에 동그라미 최대 2개.

## 2. 토큰 (`design-tokens.css`)

아래 표는 기본 종이 테마입니다. 첨부본의 밤 교실 팔레트는 화면에서 기기의 색상 모드 설정을 따릅니다. 인쇄는 흰 바탕과 어두운 글자를 유지합니다. 기존 변수 이름은 호환을 위해 유지합니다.

| CSS 변수 | 디자인 시스템 이름 | 값 | 쓰는 곳 |
| --- | --- | --- | --- |
| `--bg` | paper | `#f0eeea` | 페이지 바탕, 헤더 |
| `--paper` | sheet | `#faf8f5` | 시트·카드·준비물 상자 |
| `--ink` | ink | `#20211e` | 본문·제목, 포커스 링 |
| `--muted` | ink-muted | `#5f605a` | 보조 설명, 표 머리, 캡션 (4.5:1 이상) |
| `--line` | rule | `#d8d8d2` | 괘선, 시트 테두리 |
| `--rule-strong` | rule-strong | `#1b1d1a` | 표·목록 맨 윗줄 2px, 꼬리 윗선 |
| `--green` / `--on-green` | green | `#264c38` / `#fff` | 주요 버튼, 진행표의 분(分) 숫자만 |
| `--soft` | green-tint | `#e2eadf` | 실습지 일러스트 면. **섹션 배경 금지** |
| `--redpen` | redpen | `#c0472e` | 빨간펜 동그라미 전용. 버튼·오류색 금지 |
| `--highlight` | highlight | `#e8e542` | 형광펜 띠(`.hl`). 위 글자는 `--ink` |
| `--warm` | — | `#f7eacf` | 시스템 안내(`.notice`) |
| `--sheet-offset` | sheet-offset | `3px 3px 0 #d8d8d2` | 시트의 평평한 그림자. 흐림 그림자 금지 |

간격은 4·8·12·16·24·32·48·80px 단계, 모서리는 얇은 괘선과 6px 공통 모서리(편집기 버튼은 12px), 실제로 둥근 것만 999px.

## 3. 글꼴

- 제목(h1~h3, `.brand`, 시트 제목, 실습지 문장): `var(--serif)` 명조. 소개·계정·작업 화면의 큰 제목에는 가벼운 굵기를 적용하되 학습자 본문·실습 안내의 굵기는 유지.
- 본문·버튼: `var(--sans)`.
- 시간·쪽수·서식 라벨: `var(--mono)`에 `font-variant-numeric: tabular-nums`.
- **웹폰트를 쓰지 않습니다.** CSP가 `default-src 'self'; style-src 'self'`라 Google Fonts를 못 불러옵니다. Noto Serif KR, IBM Plex Sans KR, IBM Plex Mono는 기기에 설치되어 있을 때 사용하며, 없으면 기기 글꼴로 대체합니다. → 후속 작업 A 참고.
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

## 6. 첨부본을 실제 서비스에 적용하기

- 소개 화면은 기존 두 칸 구성과 실제 가입·로그인 경로를 유지하고, 강의안·그림 실습지·준비물 예시를 같은 종이 시트에서 보여줍니다. 강의안 예시의 대상 행을 추가했습니다.
- ZIP의 예시 탭 스크립트와 외부 폰트 CSS는 가져오지 않습니다. 탭은 기존 라디오와 CSS를 사용합니다.
- 학습자용 실습지의 스크린샷, 인쇄, 전체화면, 익명 공유 동작은 유지합니다.

## 7. 후속 작업

- 기기별 글꼴 차이를 줄일 필요가 있으면 폰트 라이선스와 파일 크기를 따로 검토해 동일 출처에서 제공할 수 있습니다.
- 과거 화면 전제를 검사하는 브라우저 검증 도구는 별도의 정리 대상으로 남겨 둡니다.

### 공통 적용 위치

공통 토큰의 원본은 `web/static/design-tokens.css`입니다. 랜딩·홈, 계정·작업 화면, 읽기 전용 공유 실습지의 세 기본 템플릿이 이 파일을 개별 화면 CSS보다 먼저 로드합니다. 공유 색상 토큰과 화면별 규칙을 함께 씁니다. 로그인 후 홈의 ‘내 계정’ 옆에서 밝게·어둡게·기기 설정 따르기를 고르며, 왼쪽 작업 메뉴에는 중복 토글을 넣지 않습니다. 인쇄·전체화면·공유 동작은 그대로 유지합니다.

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
