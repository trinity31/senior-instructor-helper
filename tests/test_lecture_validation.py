"""Read-only schedule/time-budget validator tests (stdlib only)."""
from pathlib import Path
import importlib.util
import os
import copy
import json
import subprocess
import sys
import unittest

SCRIPT = Path(os.environ.get(
    "SENIOR_VALIDATOR_PATH",
    str(Path(__file__).resolve().parents[1] / "skills/senior-smartphone-instructor/scripts/validate_lecture.py"),
))


def sample():
    return {
        "lecture": {
            "starts_at": "2026-12-10T14:00:00+09:00",
            "timezone": "Asia/Seoul",
            "duration_minutes": 45,
            "topic": "스마트폰 기본 조작",
        },
        "instructor_plan": [
            {"minutes": 5, "activity": "도입"},
            {"minutes": 10, "activity": "시연"},
            {"minutes": 25, "activity": "실습"},
            {"minutes": 5, "activity": "정리"},
        ],
    }


class TestLectureValidation(unittest.TestCase):
    def validator(self):
        self.assertTrue(SCRIPT.is_file(), "validate_lecture.py is not implemented")
        spec = importlib.util.spec_from_file_location("lecture_validator", SCRIPT)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.validate_lecture

    def test_valid_single_lecture_calculates_end(self):
        report = self.validator()(sample())
        self.assertTrue(report["valid"], report["errors"])
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["computed"]["ends_at"], "2026-12-10T14:45:00+09:00")
        self.assertEqual(report["computed"]["allocated_minutes"], 45)
        self.assertEqual(report["computed"]["remaining_minutes"], 0)
        self.assertEqual(report["scope"], "schedule_and_time_budget_only")


    def test_invalid_inputs_are_reported_without_crashing(self):
        cases = []
        for missing in ("starts_at", "timezone", "duration_minutes", "topic"):
            data = sample()
            del data["lecture"][missing]
            cases.append(("missing_" + missing, data))
        for minutes in (0, -5, True, 12.5, "45", None):
            data = sample()
            data["lecture"]["duration_minutes"] = minutes
            cases.append(("duration_" + repr(minutes), data))
        for minutes in (0, -2, True, 2.5, "5", None):
            data = sample()
            data["instructor_plan"][0]["minutes"] = minutes
            cases.append(("activity_" + repr(minutes), data))
        for allocated in (44, 46):
            data = sample()
            data["instructor_plan"] = [{"minutes": allocated, "activity": "전체"}]
            cases.append(("sum_" + str(allocated), data))
        for field, value in (("starts_at", "not-a-date"),
                             ("starts_at", "2026-12-10T14:00:00"),
                             ("starts_at", "2026-02-30T14:00:00+09:00"),
                             ("timezone", "Invalid/Zone"),
                             ("timezone", "UTC+25:00"),
                             ("timezone", "America/New_York"),
                             ("topic", "   ")):
            data = sample()
            data["lecture"][field] = value
            cases.append((field + repr(value), data))
        for plan in ([], None, "not-a-list", [None], [{"minutes": 45}],
                     [{"minutes": 45, "activity": " "}]):
            data = sample()
            data["instructor_plan"] = plan
            cases.append(("plan_" + repr(plan), data))
        for payload in (None, [], {}, {"lecture": None}):
            cases.append(("payload_" + repr(payload), payload))
        for name, data in cases:
            with self.subTest(case=name):
                try:
                    report = self.validator()(data)
                except Exception as exc:
                    self.fail(f"Validator crashed instead of returning errors: {type(exc).__name__}")
                self.assertFalse(report["valid"])
                self.assertTrue(report["errors"])
                self.assertTrue(all(e["field"] and e["code"] and e["message"] for e in report["errors"]))


    def test_cli_supports_json_stdin(self):
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), "-"],
                                input=json.dumps(sample()), text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.strip(), "CLI did not emit a validation report")
        self.assertTrue(json.loads(result.stdout)["valid"])

    def test_cli_rejects_malformed_json(self):
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), "-"],
                                input="{not-json", text=True, capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)["errors"][0]["code"], "input_error")

    def test_cli_returns_failure_for_wrong_total(self):
        data = sample()
        data["instructor_plan"][0]["minutes"] = 6
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), "-"],
                                input=json.dumps(data), text=True, capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertFalse(json.loads(result.stdout)["valid"])

    def test_end_can_cross_midnight_without_recurrence(self):
        data = sample()
        data["lecture"]["starts_at"] = "2026-12-10T23:30:00+09:00"
        result = self.validator()(data)
        self.assertTrue(result["valid"])
        self.assertEqual(result["computed"]["ends_at"], "2026-12-11T00:15:00+09:00")

    def test_explicit_utc_offset_is_supported(self):
        for name in ("+09:00", "UTC+09:00"):
            with self.subTest(zone=name):
                data = sample()
                data["lecture"]["timezone"] = name
                self.assertTrue(self.validator()(data)["valid"])

    def test_dst_elapsed_time_and_ambiguous_offset(self):
        for starts, ends in (
            ("2026-03-08T01:45:00-05:00", "2026-03-08T03:30:00-04:00"),
            ("2026-11-01T01:45:00-04:00", "2026-11-01T01:30:00-05:00"),
            ("2026-11-01T01:45:00-05:00", "2026-11-01T02:30:00-05:00"),
        ):
            with self.subTest(starts=starts):
                data = sample()
                data["lecture"].update(starts_at=starts, timezone="America/New_York")
                result = self.validator()(data)
                self.assertTrue(result["valid"], result["errors"])
                self.assertEqual(result["computed"]["ends_at"], ends)

    def test_nonexistent_dst_wall_time_is_rejected(self):
        data = sample()
        data["lecture"].update(starts_at="2026-03-08T02:30:00-05:00", timezone="America/New_York")
        report = self.validator()(data)
        self.assertFalse(report["valid"])
        self.assertIn("offset_mismatch", [e["code"] for e in report["errors"]])

    def test_huge_duration_is_reported_not_crashed(self):
        data = sample()
        data["lecture"]["duration_minutes"] = 10 ** 100
        data["instructor_plan"] = [{"minutes": 10 ** 100, "activity": "전체"}]
        report = self.validator()(data)
        self.assertFalse(report["valid"])
        self.assertIn("duration_overflow", [e["code"] for e in report["errors"]])

    def test_user_duration_is_not_fixed_to_45_or_60(self):
        for minutes in (30, 75, 120):
            with self.subTest(minutes=minutes):
                data = sample()
                data["lecture"]["duration_minutes"] = minutes
                data["instructor_plan"] = [{"minutes": minutes, "activity": "사용자 지정 활동"}]
                report = self.validator()(data)
                self.assertTrue(report["valid"], report["errors"])
                self.assertEqual(report["computed"]["allocated_minutes"], minutes)

    def test_cli_reports_unreadable_input_without_traceback(self):
        result = subprocess.run([sys.executable, "-B", str(SCRIPT), str(SCRIPT.parent / "not-created-input.json")],
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)["errors"][0]["code"], "input_error")
        self.assertNotIn("Traceback", result.stderr)

    def test_input_is_not_mutated(self):
        data = sample()
        before = copy.deepcopy(data)
        self.validator()(data)
        self.assertEqual(data, before)


if __name__ == "__main__":
    unittest.main()
