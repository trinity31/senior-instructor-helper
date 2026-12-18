# AGENTS.md

시니어 스마트폰 강사용 수업 준비 서비스(seniors.trinityai.cloud). Django 6 + allauth, 템플릿은 `web/templates`, CSS는 `web/static`. 전체 구조는 README.md, 설치·배포는 docs/DISTRIBUTION.md.

## 지금 이어서 할 일

디자인 개편 중입니다. **먼저 `docs/DESIGN-SYSTEM.md`를 읽으세요.** 랜딩과 공통 헤더는 끝났고, 7번 '후속 작업' B → C → D → A → E 순서로 진행합니다.

## 꼭 지킬 것

- **CSP가 엄격합니다.** `style-src 'self'`, 랜딩·계정 화면은 `script-src 'none'` (`web/server/accounts/middleware.py`). 인라인 `style=""`, `<style>`, 인라인 스크립트, 외부 웹폰트·CDN을 쓰지 마세요.
- **정적 파일은 고정 라우트로만** 서빙합니다(`views.py`의 `product_css`, `auth_css` 등). 임의 경로를 여는 라우트를 만들지 마세요.
- 색·간격은 `design-tokens.css :root` 토큰만 씁니다. 새 하드코딩 색을 넣지 마세요.
- 문구는 바꾸기 전에 `grep -rn "<문구>" web/server tests deploy`로 테스트가 기대하는지 확인하세요.
- 운영 DB·`.env`·`data/`는 건드리지 마세요. 개발 DB는 `SENIOR_DB_PATH`로 /tmp에 둡니다.
- `SOURCE-MANIFEST.json`은 `scripts/export_source.py`가 ZIP을 만들 때 생성합니다. 손으로 고치지 마세요.

## 실행·검증

docs/DESIGN-SYSTEM.md 8번의 명령을 쓰세요. 지정한 테스트 묶음은 변경 전에도 13건 실패하므로, **변경 전후 실패 목록 비교**로 판단합니다. 화면 변경은 1280px·390px 스크린샷으로 확인하세요.
