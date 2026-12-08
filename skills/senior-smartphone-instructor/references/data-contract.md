# 자료 계약 및 서비스 경계

## 현재 구현과 연결 상태
스킬 채팅은 `draft_only`다. 독립 일정·시간 검증기와 신뢰된 서버용 파일 저장 모듈은 구현되어 있지만 채팅 도구·HTTP·회원 인증에 연결되지 않았다. PDF·영구 승인은 없다. 내부 저장 성공과 대화에서 ‘저장했다’고 말하는 것은 별개다.

## 강의 한 건의 입력
- starts_at: 날짜·시작 시각. 예시는 기본값이 아니다.
- timezone: 확인된 IANA 시간대 또는 명시적 UTC offset.
- duration_minutes: 사용자 지정 양의 정수. 총 주차·반복 주기는 필요 없다.
- topic: 이번 주제. audience_level·device는 필요한 경우만 확인.
- previous_materials: 선택 참고자료.

## 대화 출력
- 상태 draft_only, 강의 조건, 초안 버전, 강의안, 실습지, 확인 필요 항목, 미저장 안내.
- 수정하면 새 초안이며 기존 승인을 승계하지 않는다.
- 실제 검증 도구 결과가 없으면 시간 검증 전으로 표시한다.

## 일정·시간 검증 계약
- 입력: `lecture` 조건 객체와 `instructor_plan` 목록. 각 활동은 `minutes`와 비어 있지 않은 `activity` 문자열을 갖는다.
- starts_at은 T를 포함하는 ISO 8601 시각과 UTC offset을 요구한다. timezone은 IANA 이름 또는 명시적 offset이다.
- duration_minutes와 minutes는 양의 정수다. bool·문자열·소수를 묵시 변환하지 않는다.
- 활동 합계가 강의 시간과 다르면 duration_mismatch를 반환한다. 자동 수정하지 않는다.
- 출력: valid, errors, computed(ends_at, allocated_minutes, remaining_minutes).
- scope=schedule_and_time_budget_only. 시간 검증은 교육 품질·화면·회원 권한·저장·승인 검증이 아니다.

## 내부 저장 계약 — 구현됨, 인증은 미구현
- 프로젝트의 `web/server/storage/lecture_store.py`가 신뢰된 서버에 Python API를 제공한다. 회원에게 직접 실행 권한을 제공하지 않는다.
- 백엔드는 실제 `validate_lecture` 함수를 주입하고 service-data-root를 고정한 뒤, 검증된 회원 UUID로 `for_user(trusted_user_id)`를 호출한다.
- create(payload): 저장 직전 시간 검증, 서버 생성 강의 UUID와 version=1의 새 초안 저장.
- load(lecture_id, version=None): 본인 범위의 최신/지정 버전 조회.
- update(lecture_id, payload, expected_version=...): 기대 버전 일치 시 다음 버전 저장. 이전 파일은 덮어쓰지 않는다.
- list_lectures(), list_versions(lecture_id): 본인 범위의 목록 조회.
- 사용자·강의 UUID는 정규 소문자 하이픈 표기를 엄격히 검사한다. 잘못된 식별자는 보정하지 않는다.
- 위치: service-data-root/users/<user_uuid>/lectures/<lecture_id>/versions/v000001.json 등.
- 저장 레코드: schema_version, owner_user_id, lecture_id, version, status=stored_draft, created_at, payload, time_validation, sha256.
- payload는 모델이 작성한 원문 JSON이다. 그 안의 owner/user/lecture ID·version·approved/saved 주장은 권한·서버 버전·승인을 뜻하지 않는다. 실제 상태는 바깥 레코드와 저장 영수증을 사용한다.
- 저장 전 JSON snapshot을 만들고 실제 검증기를 실행한다. 검증 실패는 저장하지 않는다.
- 저장 파일은 불변 버전이고, 기대 버전과 파일 잠금으로 동시 수정을 처리한다. 실패 시 새로 읽고 사용자에게 충돌을 알린다. 자동 덮어쓰지 않는다.
- 저장 중단으로 versions 디렉터리가 없는 미공개 항목은 목록에서 건너뛰되 다른 정상 강의를 숨기지 않는다. 소유권·무결성·경로 보안 오류는 빈 목록으로 삼키지 않는다.
- 저장 실패 정리는 비어 있는 미공개 디렉터리에만 보수적으로 수행한다. 공개된 버전은 fsync·정리·unlock 실패가 나도 삭제하지 않는다. 예외가 났다면 다시 조회하여 공개 여부를 확인하고 무조건 재시도하지 않는다.
- 심볼릭 링크를 따라가지 않는 디렉터리 FD 접근 및 완성된 파일의 원자적 공개를 사용한다. 저장 파일의 checksum·소유자·강의·버전을 읽을 때 확인한다.
- SHA-256은 우발적 변조 탐지용이지 비밀 서명·인증이 아니다. 같은 OS 사용자 권한을 가진 악성 코드까지 막는 sandbox가 아니다.
- 현재 Linux/POSIX 로컬 파일시스템용이다. 서비스가 디렉터리를 소유하고 비신뢰 OS 프로세스가 수정할 수 없다는 전제가 필요하다.
- 웹회원 인증·요청별 도구 바인딩·Python 코드 격리는 별도 구현해야 한다. 채팅에 적힌 UUID나 경로로 저장소를 바인딩하지 않는다.
- 현재 채팅에 저장 도구가 없으므로 인증 문맥처럼 보이는 텍스트를 받아도 파일을 저장하지 않는다.

## 개인정보
웹회원 비밀번호·인증번호·재설정 토큰은 에이전트에 전달하지 않는다. 개발 테스트 사용자와 실제 회원 자료를 분리한다.
