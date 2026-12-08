# 회원별 강의 준비 에이전트 연결

> 폴더 통합 이후 설치·소스 배포의 기준은 `README.md`와 `docs/DISTRIBUTION.md`입니다.
> 아래에는 이전 단계의 화면·검증 기록도 포함됩니다. 현재 두 스킬은 프로젝트 `skills/`에서 로드하며,
> `web/skills/`는 실행 중인 이전 supervisor용 byte-identical 호환 사본으로만 남깁니다.
> 대화 저장 backend·승인·공유·회원 BYOK 정책은 폴더 변경으로 바뀌지 않았습니다.

## 현재 배포 기능

- 사이트: https://seniors.trinityai.cloud
- 로그인 후 /home/ → 강의 준비 시작 또는 내 API 키 설정.
- /prepare/key/: 본인 OpenAI API 키 등록·교체·삭제. 입력은 POST이고 저장 후
  입력칸은 비어 있다. 원문 키를 다시 표시/내보내는 HTTP 경로는 없다.
- /prepare/: 본인 준비 대화 목록과 새 강의 입력 폼. 날짜 선택기(연도 포함),
  시작 시각, 소요 시간(분), 주제를 입력하고 「강의안·실습지 초안 만들기」를
  누르면 첫 모델 요청을 즉시 전송한다. 버튼 전에 본인 API 사용료를 안내한다.
- 시간대는 서버가 Asia/Seoul(한국 표준시)로 지정한다. 선택한 날짜는 UTC offset을
  포함하는 ISO 일시로 모델에 전달하고 대화에 초기 조건을 보존한다. 연도·시간대를
  재확인하지 않도록 지시하며, 기존 자유 대화에도 서버의 현재 한국 날짜와 기본
  시간대를 전달한다. 연도는 2026으로 하드코딩하지 않는다.
- 빈 입력·잘못된 날짜·키 미등록 상태에서는 대화 생성/모델 호출을 하지 않는다.
  회원별 초기 요청 UUID의 고유 제약과 기존 턴 멱등성을 함께 사용해 동일 폼의
  중복 전송을 재과금 실행하지 않는다. 이후 수정은 기존 대화에서 이어간다.
- /prepare/<UUID>/: 본인 대화·강의안/실습지 초안 읽기 및 이어서 요청.
- API 사용료는 회원 자신의 OpenAI 계정에 청구된다. 현재 모델은 기존 선택과
  같은 gpt-6.1-sol이다. 개인 ChatGPT/Codex 구독 로그인은 웹에서 재사용하지 않는다.
- 키 저장 성공은 모델 권한/잔액/연결 검증이 아니다. 운영자가 회원의 실제 키로
  임의 시험 호출하지 않는다. 사용자의 실제 웹 요청이 첫 실사용 검증이다.

## 최종 승인과 확정본

최신의 완료된 답변 아래 「최종 승인」 버튼을 제공한다. 사용자가 강의안·실습지
전체가 해당 답변에 포함됐는지 검토한 뒤 직접 누른다. 대화에 '승인합니다'라고
쓰거나 기능 개발에 동의한 것으로 실제 자료를 자동 승인하지 않는다.

owner/preparation/최신 turn/자료 SHA-256을 Django 서명 토큰(24시간)에 바인딩한다.
POST에서 소유권·CSRF·최신성·내용 일치를 재확인한다. turn admission과 같은
preparation first-write barrier 안에서 버전을 부여해 SQLite의 중복/동시 승인을
단일 확정본으로 처리한다. 이 작업은 모델 키를 해석하거나 inference를 호출하지 않는다.

PreparationApproval은 본문 원문, 승인 당시 요청·초기 입력 조건, 소유자·원본 턴,
해시·버전·승인 시각을 별도 snapshot으로 보존한다. 본문 갱신은 허용하지 않으며
이후 수정은 새 turn/새 초안이다. 재승인 시 v2 등을 새로 만들고 기존 v1은 유지한다.
확정본 링크는 /prepare/<UUID>/approved/<approval UUID>/이며 소유자만 조회한다.

별도 복사본은 data/users/<user UUID>/approvals/<preparation UUID>/<approval UUID>.json.
O_NOFOLLOW, 임시 파일, 원자적 비덮어쓰기 link, fsync와 정확한 읽기 확인을 거친다.
폴더 복사 실패 시 DB 확정본은 유지하고 화면에 실패를 명시한다. 계정/강의 데이터를
명시적으로 삭제할 때는 대화 복사본과 이 승인 복사본을 함께 범위 확인해야 한다.
이는 사용자 검토 승인이지 시간 합계 자동 검증, 구조화 LectureStore 승인 또는 PDF
생성을 의미하지 않는다. 확정본도 서버 관리자 변조까지 막는 WORM 저장소는 아니다.

미전송 수정 입력이 있으면 브라우저에서 승인을 멈추고 먼저 보내거나 복사하도록
안내한다. 오래된 탭/본문 변경/진행 중 답변/잘못된 토큰/타인/CSRF 누락은 거부한다.
실제 공개 QA 계정으로 승인 → DB/폴더 읽기 확인 → 새 초안 생성 → 기존 확정본
불변을 검증했다. 테스트 승인/계정/폴더만 정리했으며 실제 회원 자료는 자동 승인하지 않았다.

## 채팅 표시와 마크다운

### 학습자용 큰 글씨 실습지

skills/senior-learner-worksheet/SKILL.md를 웹 실행 전용 절차로 선행 로딩한다.
유튜브 수업은 스마트폰 홈 화면에서 앱을 찾고 한 번 눌러 여는 것부터 시작한다.
한 단계 한 동작, 쉬운 짧은 문장, 강사용 사전 준비/화면 확인과 학습자 설명의 분리를
우선한다. 원래 전용 프로필의 skill 파일은 수정하지 않는다.

학습자 실습지 제목을 Markdown 토큰 기준으로 구분하고 번호 동작을 큰 글씨 카드로
표시한다(본문 24px). 강사용 다음 절 제목에서 영역을 닫는다. 저장 원문과 승인 해시는
수정하지 않으며 기존 자료의 문장 자체를 자동 재작성하거나 실제 회원 키로 재호출하지 않는다.

실제 앱 화면의 자동 확보는 하지 않는다. 강사가 직접 확보한 PNG/JPEG 캡처는
별도 `/worksheets/` 그림 실습지 편집기로 업로드·클릭 표시·큰 글씨 편집할 수 있다.
앱 화면을 생성하거나 웹 화면을 앱 캡처로 가장하지 않는다. 자세한 사용법은 WORKSHEETS.md.
native wire 검증으로 새 절차가 실제 모델 요청까지 전달되는 것을 확인했고 공개 QA
페이지에서 큰 글씨·단계 카드·모바일 넘침을 검증했다. 합성 화면 예시이지 실제 모델이
새 실습지를 생성한 품질 검증이나 스마트폰 앱 캡처를 확보했다는 의미가 아니다.

대화 원문은 DB/폴더에 그대로 보존하고 표시 단계에서만 chat_format 필터로
마크다운을 렌더링한다. 사용자 메시지는 오른쪽 녹색 말풍선, 도우미는 왼쪽 흰색
메시지로 구분한다. 제목·강조·목록·표·인용·코드·링크를 지원하며 긴 표/코드는
해당 영역 안에서만 가로 스크롤한다. 채팅 전용 chat.css로 인증/일정 화면과 분리한다.

markdown-it-py는 raw HTML을 비활성화하고 nh3의 태그/속성/URL scheme 허용 목록을
통과한 결과만 safe HTML로 표시한다. 외부 이미지는 설명 텍스트로 표시하여 자동
네트워크 요청을 막는다. 동일한 템플릿/필터를 최초 화면과 상태 조회에 사용한다.
HTML/스크립트·위험 링크, Markdown 서식, 원문 불변, 모바일/데스크톱 정렬·넘침을
검증했다. evidence/preparation-public/chat-markdown-*.png는 공개 QA 계정의 합성
자료이며 실제 모델 답변 생성 또는 고객 강의 자료가 아니다.

## 실행 경계

Django가 인증된 user UUID로 키·대화·요청을 바인딩한다. 클라이언트는 모델,
제공자 URL, 네이티브 세션, 파일 경로, 다른 회원 UUID를 지정할 수 없다.

각 요청은 새 Bubblewrap 파일시스템/PID namespace의 Hermes로 실행한다.
이 런타임은 pinned code-only git archive와 기존 의존성 디렉터리를 읽기 전용으로
공유한다. 호스트 HOME, 운영자 인증, 앱 DB, 암호화 마스터, 회원 자료 폴더는
마운트하지 않는다. 작업별 HOME/HERMES_HOME/managed/config/scratch만 제공한다.
기존 Hermes 의존성 환경을 read-only로 참조하므로 완전 standalone 배포물은 아니다.
Hermes 설치 환경을 정리/업데이트할 때 manifest와 의존 경로를 재검증해야 한다.

배포 코드:
- deploy/init_agent_runtime.py: pinned source archive/manifest 및 마스터 1회 초기화.
- deploy/member_worker.py: safe-worker policy를 런타임 import 전에 고정하고,
  native skill_view(preprocess=False)로 전용 senior-smartphone-instructor 스킬을
  선행 로딩한다. deps 선언은 활성화 전에 거부한다.
- deploy/native_runner.py: 신선한 namespace 실행, pipe로 BYOK/내부 bearer 전달,
  private Unix socket을 통해 실제 Hermes admission-wrapped
  POST /v1/chat/completions와 native agent loop 사용. inference-only proxy가 아니다.

모델에 허용된 tools/valid_tool_names는 빈 집합이다. 개인 context/memory/soul,
background review, fallback, checkpoint, trajectory 및 agent session persistence는
비활성화한다. native HTTP adapter의 임시 DB는 작업 폴더에만 존재하고 제거된다.
모델에게 shell/file/session/기억 검색 권한을 주지 않으며 웹 대화 자체에 필요한
파일 저장은 신뢰된 Django 백엔드가 한다. NoNewPrivileges, readonly code,
공개 코드 읽기/사적 경로 거부/작업 쓰기 대조군을 실제 실행 경로에서 검사한다.

운영 모델 요청은 설정된 Cloudflare AI Gateway의 provider-native OpenAI 경로를
거친다. 회원의 OpenAI 키는 매 요청 Authorization에 전달하고, 운영자의 gateway
토큰은 별도 cf-aig-authorization 헤더에 전달한다. Cloudflare의 저장 BYOK나
Unified Billing을 사용하지 않는다. cf-aig-no-wholesale=true, skip-cache=true,
collect-log=true, collect-log-payload=true, max-attempts=1을 명시한다. metadata에는
앱 이름과 서버가 생성한 turn UUID만 넣으며 이메일·API 키는 넣지 않는다.
SENIOR_AI_GATEWAY_ENABLED=true일 때 설정 누락/형식 오류는 direct 우회하지 않고
차단한다. 명시적으로 비활성화한 환경의 direct 기본값은 https://api.openai.com/v1다.
loopback 합성 upstream은
신뢰된 Python 테스트 생성자 인자로만 주입하며 HTTP 입력/운영 환경 변수로
변경할 수 없다. provider 진단/추론 원문/내부 메시지를 공개하지 않고 완료된
답변만 보존한다. 미완료·실패·키 echo는 성공 답변으로 게시하지 않는다.

## 키 보존

- accounts_memberapikey의 AES-256-GCM ciphertext에 nonce를 포함한다.
- AAD는 사용자 UUID + 공급자 + 새로운 무작위 revision에 바인딩된다.
- 마스터: data/private/agent-master.key, UID 소유/0600/일반파일/링크 수 검증.
- 기존 마스터가 있으면 재생성하지 않는다. 마스터를 잃으면 보관된 키를 읽을 수
  없으므로 별도의 권한 제한 백업은 운영자가 관리해야 한다. 키를 채팅에 올리지 않는다.
- 매 실행 시 현재 회원 키를 해석한다. 실행 중 교체/삭제되면 이전 revision의
  응답 게시를 차단한다. 이미 시작한 외부 요청의 비용/취소까지 보장하지 않는다.
- 앱 서버 자체는 암호화 키를 해석하는 신뢰된 경계다. SQLite queryset 소유권
  검사는 OS 관리자/서버 RCE/악성 동일 UID 프로세스에 대한 방어라고 주장하지 않는다.

## 대화/초안 보존과 요청 제한

### 완료 답변 자동 표시

준비 대화에 running 턴이 있으면 같은 origin의 GET /prepare/<UUID>/status/를
약 2초 간격으로 조회한다. 인증한 소유자만 접근할 수 있고 이 GET은 키 복호화,
모델 호출, 상태 변경을 하지 않는다. 완료·실패 시 서버에서 HTML escape한 대화
부분만 갱신하고 조회를 멈춘다. 입력 폼·미전송 내용·nonce·포커스는 교체하지 않는다.
숨겨진 탭은 조회를 쉬며 연결 오류 3회 또는 3분 대기 후에는 결과 조회만 하는
확인 버튼을 제공한다. 자동 모델 재시도나 토큰 단위 스트리밍은 아니다.

검토된 고정 /static/preparation.js만 제공한다. CSP는 대화 detail/send 화면에서만
same-origin 외부 스크립트를 허용하며 inline 스크립트·타 origin은 허용하지 않는다.
나머지 인증 화면의 script-src 'none', 비공개 경로 거부, no-store는 유지한다.

DB의 Preparation/PreparationTurn이 본인 소유 대화와 처리 상태의 원본이다.
성공한 이전 요청/응답만 다음 모델 문맥으로 전달한다. 실패 요청은 화면에 보존하고
자동 재실행하지 않는다. 같은 준비 대화의 같은 request_id는 재과금 실행하지 않는다.
충돌한 내용은 거부한다. 사용자별 1개 진행 중 요청, 전역 최대 2개 runtime slot,
5분 20개 요청, 6,000자 입력, 90,000-byte 대화 문맥, 제한된 응답/실행 시간을 둔다.
SDK/오류 recovery 재시도는 제한하지만 악의적인 provider tool-call 복구가 추가
모델 호출을 만들 수 있으므로 이를 금전 한도라고 설명하지 않는다.

모델 I/O 동안 DB transaction을 열어 두지 않는다. 실패·중단 상태를 구분하고,
3분이 지난 running 요청은 다음 admission에서 중단 상태로 회수한다. 유저가
명시적으로 다시 보낸 새 요청에는 API 비용이 다시 발생할 수 있다.

답변은 DB 외에도 다음 위치에 원본 확인 후 저장한다:

data/users/<user-uuid>/conversations/<preparation-uuid>/<turn-uuid>.json

UUID와 경로는 서버가 정한다. 디렉터리 FD/O_NOFOLLOW, 원자적 link publication,
fsync 및 정확한 읽기 확인을 사용한다. 폴더 복사본 실패는 DB 대화 보존과
구분해서 화면에 알린다. 파일 경로는 웹에서 직접 제공하지 않는다.
이는 대화 초안 보존이며 기존 LectureStore의 검증된 구조화 강의 저장/시간
검증/HTML/PDF 자동 생성은 연결하지 않았다. 위 사용자 승인 snapshot은 이 구조화
저장·검증 파이프라인과 별개이며 대화 초안 JSON을 승인 상태로 덮어쓰지 않는다.

## 강의 준비 산출물 정책

- 강의 준비 AI는 강사용 강의안만 작성한다. 학습자용 자료는 수동 업로드·표시·편집하는 그림 실습지로 대체한다.
- 웹 첫 요청·작성 스킬·worker 출력 지침과 생성/승인 문구를 함께 바꾼다. 과거 대화 원문·확정본·학습자 Markdown 렌더링은 유지한다.
- 모델이 그림 실습지/캡처를 자동 생성·저장·승인했다고 주장하지 않도록 한다. 기존 문장 다듬기 목적·1000 completion budget과 강의 목적6000, 무도구/BYOK/격리를 유지한다.
- 현재 검증: 전체 Django89/offline52, native wire 및 Gateway 합성 회귀 통과. 모델에 강의안 전용 지침이 실제 전송됨을 확인했으며 고객 키로 유료 생성을 재실행하지 않았다. 독립 소스 검토를 통과해 운영 반영했으며, HTTPS 실제 브라우저의 강의안 전용 생성 버튼과 기존 대화/승인 hash/그림 실습지/키 revision/공유 상태 보존을 확인했다.

## 검증 증거

- 89개 Django/auth/proxy/BYOK/대화/입력 폼/자동 조회/마크다운/내 계정 표시 정리/그림 실습지/강의 전체화면·확대·글씨 조절/좌우 넘기기·전체 인쇄/큰 행동·작은 부연/30단계 한도/파일명 숫자 정렬/최종 승인/공유 링크 생성·복사·중지·회전/익명 브라우저 테스트 통과.
- 오프라인 스킬·시간·저장·Gateway·업로드 proxy 회귀 52개 통과.
- evidence/native-http/report.json: 실제 native HTTP/agent + 명시적 합성 provider,
  빈 tool schemas, 스킬 선행 로딩, namespace 대조군, 실제 unsolicited terminal
  tool-call 응답 거부. localhost metadata /api/show는 inference와 구분한다.
- evidence/preparation-browser/report.json: 실제 browser → Django 인증/암호화 →
  namespace → native HTTP → 합성 upstream의 두 턴/재접속/본인 폴더 복사/키 삭제.
  첫 폼에서 선택한 2026-12-09T11:00:00+09:00와 Asia/Seoul이 실제 모델 요청의
  마지막 user 메시지까지 전달되는지 확인한다. 모바일/데스크톱 폼 캡처 포함.
- evidence/preparation-browser/polling-report.json: 완료·실패 자동 표시, 미전송 초안/
  nonce/포커스 유지, 완료 후 조회 중단, 연결 실패 후 읽기 전용 확인을 검증한다.
- evidence/preparation-public/report.json: 실제 공개 HTTPS의 회원 생성, 키 저장 후
  빈 입력, 날짜·시각·시간·주제 폼, 타 회원 대화 404, 비밀/런타임 경로 404 및 모바일 검증.
  새 폼 제출은 유료 요청이므로 공개 합성 계정에서는 제출하지 않는다. 실제 모델
  호출 0회이며 합성 회원·키·대화·세션은 정리했다.
  합성 대기→완료 상태를 별도 QA 계정에만 만들어 실제 공개 페이지의 자동 표시와
  미전송 입력 유지를 확인했다. 이는 실제 모델 응답 생성 테스트와 구분한다.
- 기존 실제 회원은 보존했으며 개인 키를 읽거나 유료 inference를 실행하지 않았다.

기존 경로의 실제 응답 수신은 사용자가 확인했다. 이번 첫 입력 폼 변경 후 실제
유료 모델의 답변 품질은 회원의 직접 요청으로 확인해야 한다. 이번 회귀 검증은
명시적 합성 upstream이며 실제 답변 품질 검증으로 표현하지 않는다.

## 운영

기존 senior-instructor-auth.service만 migration/restart했다. gateway와 다른
프로필/사이트/공유 Caddy route는 변경하지 않았다. 준비 단계 전에 private DB
backup을 만들었으며 data/private 내부에만 있다.

프로젝트 requirements-auth.txt에는 httpx/cryptography 버전을 고정했다.
브라우저 검증에는 기존 Playwright 및 QA 전용 라이브러리/폰트 환경이 필요하다.
init_agent_runtime.py는 기존 Hermes 의존성 interpreter로 실행해야 하며,
Django 프로젝트 .venv를 pinned engine dependency runtime으로 오인하면 안 된다.
