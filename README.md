# 시니어 스마트폰 강사 도우미

## 누구를 위한 에이전트이고, 어떤 업무를 돕나요?

복지관·교육기관에서 **시니어 스마트폰 수업을 준비하는 강사**를 위한 에이전트입니다. 다음 강의의 일정·시간·주제를 바탕으로 **강의안 초안 작성과 수정**을 돕고, 대화와 승인한 자료를 보존합니다. 강사는 같은 웹앱에서 실제 스마트폰 캡처로 그림 실습지를 직접 편집하고 수업에 활용할 수 있습니다.

## 진행 상황

### 지금 되는 것
- 이메일·비밀번호 로그인, 회원별 OpenAI API 키 등록·관리와 본인 자료 접근.
- 다음 강의 한 건의 강의안 초안 생성·수정 대화·보존·사용자의 최종 승인.
- 실제 캡처 업로드·누를 곳 표시·큰 글씨 문장 편집으로 그림 실습지 제작(최대 30단계).
- 그림 실습지 버전 승인, 수동 강의 화면·글씨 조절·확대, 중지 가능한 확정본 공유.

### 아직 안 되는 것
- 실제 앱 캡처의 자동 확보와 그림 실습지 자동 제작: 강사가 직접 캡처하고 편집해야 합니다.
- 서버 PDF 내보내기와 에이전트의 강의 시간·시간 배분 자동 검증.
- Hermes 세션 기반 대화 이력 통합과 GitHub 업로드 후 자동 운영 배포.

학습자 자료는 그림 실습지로 대체하며, 새 웹 요청에서는 별도 텍스트 학습자 실습지를 생성하지 않습니다.

## 폴더 구조

```text
senior-instructor/
├── skills/
│   ├── senior-smartphone-instructor/   # 기본 스킬·reference·template·validator
│   └── senior-learner-worksheet/       # 현재 웹 출력 정책
├── web/                               # Django·화면·기존 저장 모듈
├── deploy/                            # native worker·격리 실행·운영 검증
├── scripts/                           # 초기 설정·source-only ZIP 내보내기
├── tests/                             # 오프라인·native HTTP 검증
├── docs/DISTRIBUTION.md                # 설치·GitHub 준비·검증 범위
├── hermes-runtime.lock.json            # 현재 엔진 revision
├── requirements-auth.txt              # 웹앱 의존성
├── .env.example                       # 비밀값 없는 예제
└── data/                              # 실행 데이터, Git/소스 배포 제외
```

## 설치와 배포

[설치·배포 안내](docs/DISTRIBUTION.md)를 먼저 읽으세요. OS 의존성·Python·Hermes 공개 runtime 패키지는 설치가 필요하며, source ZIP에 설치된 브라우저·가상환경·엔진을 포함하지 않습니다. 현재 운영 서버의 인증이나 `.env`를 복사하지 마세요.

- 강의 모델: 기존 설정 `gpt-6.1-sol` 유지.
- Hermes revision: `hermes-runtime.lock.json`의 commit 유지.
- 웹앱과 runtime은 의존성이 다르므로 별도 환경을 사용합니다.
- 운영 설치를 단순히 폴더 전체 복사·`bootstrap` 재실행으로 덮어쓰지 마세요. 키 master와 기존 DB를 반드시 보존해야 합니다.


## 문서

- [설치·source 배포](docs/DISTRIBUTION.md): 현재 폴더 구조의 기준 문서.
- [에이전트 연결](AGENT-WEB.md): 연결·인증·승인·저장 경계와 이전 구현 기록.
- [그림 실습지](WORKSHEETS.md): 캡처·편집·강의·공유.
- [HTTPS 운영 기록](PUBLIC-DEPLOYMENT.md): 기존 서버의 운영 예제이며 다른 서버의 자동 설치 명령이 아닙니다.
