# 폴더 통합·GitHub 소스 배포 안내

## 이번 변경의 경계

이 단계는 **자체 소스가 하나의 프로젝트 폴더에 모이도록 정리**한다. Hermes 세션 저장으로의 이전, 스킬 정책 병합, DB migration, 디자인 변경, 서비스 재시작, Git 초기화·원격 생성·push는 포함하지 않는다.

- 새 실행 코드의 스킬 경로: `skills/senior-smartphone-instructor/`, `skills/senior-learner-worksheet/`.
- 두 스킬의 정의·보조 파일은 이동 전과 byte-identical이다. 기존 profile은 수정하지 않는다.
- `web/skills/`의 작은 호환 사본은 기존 supervisor를 보존하기 위해 남긴다. 별도의 변경 원본으로 관리하지 않는다.
- 실행 데이터와 공개 source를 분리한다. 모든 `data/`, `.env`, 브라우저·가상환경·검증 evidence·디자인 참고 원본은 제외한다.
- native sandbox에는 필요한 스킬·엔진·공개 의존성만 연결한다. 프로젝트 전체와 실제 회원 DB·키는 mount하지 않는다.
- 긴 설치 경로에서도 내부 Unix socket에 연결할 수 있도록, 호스트의 전체 socket 경로 대신 job directory의 `O_NOFOLLOW` descriptor를 사용한다. 프로세스 전체 cwd를 바꾸거나 sandbox 경계를 완화하지 않는다.

## source와 runtime의 차이

이 저장소에는 웹앱·프로젝트 스킬·연결 코드가 포함된다. Python, Bubblewrap, 고정 Hermes source, Hermes의 Python 의존성, 테스트용 Playwright/Chromium과 OS 라이브러리는 설치 대상이다. 따라서 **한 source 폴더**이지 OS 의존성까지 들어 있는 범용 실행 바이너리는 아니다.

현재 운영 runtime의 버전 정보는 `hermes-runtime.lock.json`에 기록한다. `deploy/init_agent_runtime.py`는 프로젝트 경로를 자체 해석하고, 기본적으로 `data/runtime/hermes-source`의 public checkout을 사용한다. 필요하면 명시적 `SENIOR_HERMES_SOURCE` 환경변수로 다른 공개 checkout을 지정한다. 운영자의 실제 profile/auth/config를 복사하지 않는다.

기존 운영 `data/runtime/manifest.json`은 이번 변경에서 다시 생성하지 않는다. 이 파일의 interpreter·dependencies는 현재 서버에 설치된 환경을 가리킬 수 있다. **다른 서버에서는 새 설치 환경으로 manifest를 생성해야 하며, 현재 manifest를 그대로 복사하면 안 된다.**

## 새 서버 설치 절차 — 기존 자료가 없는 환경 전용

아래는 설치 순서다. 이번 폴더 리팩토링에서 OS가 비어 있는 새 서버의 의존성 다운로드·전체 설치까지 검증했다고 주장하지 않는다. 테스트 결과는 별도 작업 보고에서 실제 실행 범위를 확인한다.

1. source를 원하는 설치 경로에 두고 해당 루트에서 작업한다. Linux의 Bubblewrap·setpriv·Git·인증서·시간대 데이터와 지원되는 Python을 준비한다. 현재 Hermes runtime에 사용한 Python 계열은 3.14다.
2. 앱 전용 `.venv`를 만들고 `requirements-auth.txt`를 설치한다. runtime 의존성과 앱 의존성은 같은 환경에 강제로 합치지 않는다.
3. `.venv/bin/python -B scripts/bootstrap_auth.py`로 새 `.env`·DB·cache를 초기화한다. 이 명령은 기존 `.env`를 덮어쓰지 않고, 출력에 비밀값을 표시하지 않는다.
4. 서버의 private `.env`에서 `.env.example`에 명시된 설정을 확인한다. 현재 승인된 서비스 방식은 `SENIOR_EMAIL_VERIFICATION=none`이다. 초기화 스크립트는 이전 preview 기본값을 유지하므로 이 값을 명시해야 한다. API 키를 채팅·Git에 입력하지 않는다.
5. `hermes-runtime.lock.json`의 public repository와 commit으로 `data/runtime/hermes-source` checkout을 준비한다. 최신 branch로 임의 변경하지 않는다. 해당 commit의 Hermes 의존성은 별도 runtime Python 환경에 설치한다.
6. **준비된 runtime 환경의 Python으로** `deploy/init_agent_runtime.py`를 실행한다. 현재 checkout HEAD가 lock commit과 다르면 private master나 manifest를 만들기 전에 중단한다. runtime Python으로 실행해야 올바른 public dependencies가 manifest에 기록된다. 이 스크립트가 private `.env`를 자동 로드한다고 가정하지 않는다. checkout 경로를 바꿀 때는 `SENIOR_HERMES_SOURCE`를 환경으로 명시한다.
7. 앱 환경에서 `web/manage.py check`를 실행하고 다음과 같이 loopback에 서버를 시작한다.

```bash
.venv/bin/python -m uvicorn web.server.authsite.asgi:application --host 127.0.0.1 --port 8784
```

8. 회원별 키는 웹의 키 설정 화면에서 각자가 입력한다. 모델에 실제 전송하는 동작만 유료 추론을 수행한다.
9. HTTPS 공개가 필요하면 hostname·secure cookie·CSRF·proxy 설정을 해당 서버에 맞게 별도 적용한다. 기존 운영 proxy 조정 스크립트는 현재 hostname을 대상으로 하므로 다른 서버에서 무작정 실행하지 않는다.

메일 확인 없이 가입하더라도 이메일 소유권이 확인된 것은 아니며, 정상 메일 발송이 준비되지 않은 password reset은 사용할 수 없다. `.env.example`의 Gateway 값은 모두 빈 예제이며 실제 운영 logging/billing 정책은 이번 변경에서 바꾸지 않는다.

## 기존 운영 서버의 업그레이드

- source 변경만으로 DB·승인본·키 master를 이동하거나 재생성하지 않는다.
- 기존 profile 스킬과 `web/skills/` 사본은 실행 중인 supervisor가 참조할 수 있으므로 지우지 않는다.
- 재시작이 필요하면 신규 추론을 먼저 막고 `PreparationTurn`, `WorksheetTextRequest`의 running 요청을 확인한 뒤 해당 앱만 대상으로 별도 전환 절차를 적용한다.
- 기존 운영자가 쓰는 Hermes 기본 profile·공용 Gateway·다른 앱·proxy route를 변경하지 않는다.
- `init_agent_runtime.py`는 기존 데이터 복구 도구가 아니다. 기존 encrypted key records가 있는데 master가 누락된 환경에서 새로 실행하지 말고 백업 master를 복구해야 한다.
- 이번 폴더 변경은 대화 저장 backend를 바꾸지 않는다. 과거 승인 snapshot/hash·공유 token·이미지 bytes·키 revision을 보존한다.

## GitHub 포함 범위

포함: `web/`, `skills/`, `deploy/`, `scripts/`, `tests/`, `docs/`, README와 기능 문서, requirements, `.env.example`, `.gitignore`, `.gitattributes`, runtime lock.

제외: `.env`와 실비밀값, `data/` 전체(DB·사용자 자료·원본 이미지·백업·key material·engine/job runtime 포함), `evidence/`, `.venv/`, `.browser-cache/`, `.browser-deps/`, `taste/`, `.hermes/`, pycache, 개인 자산.

디자인 참고 캔버스의 `taste/`는 앱 실행 필수 파일이 아니다. 이를 검사하는 `deploy/verify_reference_canvas.py`와 과거 model 응답을 재생하는 `tests/replay_storage.py`는 별도 로컬 참고 자산이 필요한 opt-in 도구로 남긴다. 일반 회귀 검사는 해당 비공개 evidence를 요구하지 않는다. `tests/smoke_skill_live.py`는 기존 프로필을 사용하는 과거 유료 진단이므로 자동 실행하지 않는다.

`.gitignore`는 이미 Git에 추적된 파일을 제거하지 않는다. 추후 Git 초기화·commit 전에 실제 대상 목록을 확인하고, 공개는 별도 승인 후 수행한다. `.gitattributes`는 Git archive 방어를 보완하지만 비밀값이 commit된 이력 자체를 지우지는 않는다.

## 소스 전용 ZIP

```bash
.venv/bin/python -B scripts/export_source.py
# 기존 ZIP을 보존하고 새 경로로 내보내려면:
.venv/bin/python -B scripts/export_source.py --output data/exports/source-next.zip
```

- source directory·파일 종류 allowlist만 선택한다. 개인 runtime·숨김 파일·비밀 확장자는 선택하지 않는다.
- 선택된 source 경로에 symlink나 특수 파일이 있으면 실패한다. 프로젝트 밖의 원본을 따라가지 않는다.
- 기존 output은 덮어쓰지 않는다. `SOURCE-MANIFEST.json`에 payload 파일 수와 상대 경로별 SHA-256을 기록한다. ZIP 결과의 `file_count`는 manifest 자체까지 포함한 실제 파일 수다.
- 제외가 filename 기준이라고 해서 source 안의 임의 비밀 literal까지 탐지된 것은 아니다. 실제 공개 전 내용 검토가 필요하다.
- ZIP 추출 후 manifest의 파일별 hash를 대조한다. 별도 경로에서 offline suite와 `web/manage.py check`를 실행해 source 독립성을 검증한다.
- 이 단계는 GitHub 업로드나 웹 호스팅 배포가 아니다.
