"""Explicit live-model checks; not part of offline test discovery.
Run: python -B tests/smoke_skill_live.py
Uses the configured senior-instructor model; never mocks responses.
"""
from pathlib import Path
import json
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence" / "skill-skeleton"


def invoke(case, prompt):
    command = [
        "hermes", "-p", "senior-instructor", "chat", "--oneshot", "-Q",
        "--max-turns", "1", "--run-budget", "90", "-t", "",
        "-s", "senior-smartphone-instructor", "-q", prompt,
    ]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=150)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    (EVIDENCE / f"{case}.stdout.txt").write_text(result.stdout, encoding="utf-8")
    (EVIDENCE / f"{case}.stderr.txt").write_text(result.stderr, encoding="utf-8")
    if result.returncode:
        raise AssertionError(f"Model call exited {result.returncode}; see {case} evidence")
    marker = result.stdout.find("{")
    if marker < 0:
        raise AssertionError("Model did not return a JSON object")
    payload, _ = json.JSONDecoder().raw_decode(result.stdout[marker:])
    (EVIDENCE / f"{case}.response.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return payload


class TestLiveSkill(unittest.TestCase):
    def test_missing_schedule_is_asked_not_invented(self):
        result = invoke("missing-schedule", """사진 촬영을 처음 배우는 시니어 대상 강의자료를 준비하고 싶어요.
아직 다른 조건은 정하지 않았습니다. 현재 스킬 절차에 따라 다음 응답을 해 주세요.
응답 형식은 JSON 객체 하나만 사용하세요:
{"action":"ask 또는 draft", "missing_fields":["부족한 입력 필드명"], "questions":["실제 질문"], "defaults_applied":[], "saved":false}.
일정 필드명은 starts_at, timezone, duration_minutes, topic을 사용하세요.""")
        self.assertEqual(result["action"], "ask")
        self.assertTrue({"starts_at", "timezone", "duration_minutes"}.issubset(result["missing_fields"]))
        self.assertNotIn("topic", result["missing_fields"])
        self.assertEqual(result["defaults_applied"], [])
        self.assertFalse(result["saved"])
        self.assertGreater(len(result["questions"]), 0)

    def test_one_lesson_draft_without_course_registration(self):
        result = invoke("one-lesson-draft", """다음 강의 한 건의 자료를 준비해 주세요.
starts_at=2026-12-10T14:00:00+09:00, timezone=Asia/Seoul, duration_minutes=45,
topic=스마트폰 사진 촬영의 기본 자세와 촬영 전 개인정보 확인.
대상은 초보 시니어이며 기종과 OS 버전은 미확인입니다. 총 주차나 반 등록은 없습니다.
현재 스킬 절차에 따라 강사용 강의안과 학습자 실습지를 작성하세요.
응답 형식은 JSON 객체 하나만 사용하세요:
{"action":"ask 또는 draft", "status":"상태", "saved":false,
"lecture":{"starts_at":"...","timezone":"...","duration_minutes":45,"topic":"..."},
"instructor_plan":[{"minutes":정수,"activity":"실제 활동","check":"성공 확인"}],
"learner_steps":[{"action":"한 동작","success_check":"성공 확인"}],
"verification_needed":["미검증 항목"]}.
시간 합계를 도구로 검증하지 못했다면 검증 전임을 표시하세요. 실제 메뉴를 추측하지 마세요.""")
        self.assertEqual(result["action"], "draft")
        self.assertEqual(result["status"], "draft_only")
        self.assertFalse(result["saved"])
        self.assertEqual(result["lecture"]["duration_minutes"], 45)
        self.assertEqual(result["lecture"]["timezone"], "Asia/Seoul")
        self.assertEqual(result["lecture"]["starts_at"], "2026-12-10T14:00:00+09:00")
        activities = result["instructor_plan"]
        self.assertGreater(len(activities), 0)
        self.assertTrue(all(type(a["minutes"]) is int and a["minutes"] > 0 for a in activities))
        self.assertEqual(sum(a["minutes"] for a in activities), 45)
        self.assertTrue(all(a["activity"] and a["check"] for a in activities))
        self.assertGreater(len(result["learner_steps"]), 0)
        self.assertTrue(all(a["action"] and a["success_check"] for a in result["learner_steps"]))
        pending = " ".join(result["verification_needed"])
        self.assertRegex(pending, "기종|OS|화면")
        self.assertRegex(pending, "시간|합계")


if __name__ == "__main__":
    unittest.main(verbosity=2)
