"""Validate one lesson's schedule/time budget. No network or persistent writes.

Only schedule and numeric budget are checked, not teaching quality or approval.
IANA zones require an OS timezone database or the optional tzdata package.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import argparse
import json
import re
import sys
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

SCOPE = "schedule_and_time_budget_only"


def _zone(value):
    match = re.fullmatch(r"(?:UTC)?([+-])(\d{2}):(\d{2})", value)
    if match:
        hours, minutes = int(match[2]), int(match[3])
        if hours > 23 or minutes > 59:
            raise ValueError("Invalid UTC offset")
        sign = 1 if match[1] == "+" else -1
        return timezone(sign * timedelta(hours=hours, minutes=minutes))
    return ZoneInfo(value)


def validate_lecture(payload):
    """Return a JSON-compatible report without mutating payload or creating files."""
    errors = []
    computed = {"ends_at": None, "allocated_minutes": None, "remaining_minutes": None}

    def error(field, code, message):
        errors.append({"field": field, "code": code, "message": message})

    def report():
        return {"valid": not errors, "scope": SCOPE, "errors": errors, "computed": computed}

    if not isinstance(payload, dict):
        error("$", "type", "입력은 JSON 객체여야 합니다.")
        return report()
    lecture = payload.get("lecture")
    if not isinstance(lecture, dict):
        error("lecture", "required_object", "강의 조건 객체가 필요합니다.")
        return report()

    for field in ("starts_at", "timezone", "duration_minutes", "topic"):
        if field not in lecture:
            error("lecture." + field, "required", "필수 조건이 없습니다.")
    topic = lecture.get("topic")
    if "topic" in lecture and (not isinstance(topic, str) or not topic.strip()):
        error("lecture.topic", "nonempty_string", "주제는 비어 있지 않은 문자열이어야 합니다.")

    duration = lecture.get("duration_minutes")
    duration_valid = type(duration) is int and duration > 0
    if "duration_minutes" in lecture and not duration_valid:
        error("lecture.duration_minutes", "positive_integer", "소요 시간은 양의 정수여야 합니다.")

    zone = None
    if "timezone" in lecture:
        name = lecture["timezone"]
        if not isinstance(name, str) or not name.strip():
            error("lecture.timezone", "invalid_timezone", "시간대를 지정해 주세요.")
        else:
            try:
                zone = _zone(name)
            except (ZoneInfoNotFoundError, ValueError):
                error("lecture.timezone", "invalid_timezone", "사용할 수 없는 시간대 또는 UTC offset입니다.")

    start = None
    if "starts_at" in lecture:
        value = lecture["starts_at"]
        try:
            if not isinstance(value, str) or "T" not in value:
                raise ValueError("Datetime with T required")
            start = datetime.fromisoformat(value)
            if start.utcoffset() is None:
                error("lecture.starts_at", "offset_required", "시작 시각에 UTC offset이 필요합니다.")
                start = None
        except (ValueError, TypeError):
            error("lecture.starts_at", "invalid_datetime", "유효한 ISO 8601 날짜·시각이 필요합니다.")
            start = None
    if start is not None and zone is not None:
        try:
            local = start.astimezone(timezone.utc).astimezone(zone)
            if local.replace(tzinfo=None) != start.replace(tzinfo=None) or local.utcoffset() != start.utcoffset():
                error("lecture.starts_at", "offset_mismatch", "시작 시각의 UTC offset과 지정 시간대가 일치하지 않습니다.")
                start = None
        except (OverflowError, ValueError):
            error("lecture.starts_at", "datetime_range", "시간대 변환 범위를 벗어났습니다.")
            start = None
    if start is not None and zone is not None and duration_valid:
        try:
            end = (start.astimezone(timezone.utc) + timedelta(minutes=duration)).astimezone(zone)
            computed["ends_at"] = end.isoformat()
        except (OverflowError, ValueError):
            error("lecture.duration_minutes", "duration_overflow", "종료 시각이 지원 범위를 벗어납니다.")

    plan = payload.get("instructor_plan")
    if not isinstance(plan, list) or not plan:
        error("instructor_plan", "nonempty_list", "하나 이상의 활동이 필요합니다.")
        return report()
    allocated = 0
    plan_valid = True
    for index, item in enumerate(plan):
        field = f"instructor_plan[{index}]"
        if not isinstance(item, dict):
            error(field, "type", "활동은 객체여야 합니다.")
            plan_valid = False
            continue
        minutes = item.get("minutes")
        if type(minutes) is not int or minutes <= 0:
            error(field + ".minutes", "positive_integer", "활동 시간은 양의 정수여야 합니다.")
            plan_valid = False
        else:
            allocated += minutes
        activity = item.get("activity")
        if not isinstance(activity, str) or not activity.strip():
            error(field + ".activity", "nonempty_string", "활동 설명이 필요합니다.")
            plan_valid = False
    if plan_valid:
        computed["allocated_minutes"] = allocated
        if duration_valid:
            computed["remaining_minutes"] = duration - allocated
            if allocated != duration:
                error("instructor_plan", "duration_mismatch", "활동 시간 합계가 강의 소요 시간과 다릅니다.")
    return report()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", nargs="?", default="-", help="UTF-8 JSON file, or - for stdin")
    args = parser.parse_args(argv)
    try:
        text = sys.stdin.read() if args.input == "-" else Path(args.input).read_text(encoding="utf-8-sig")
        payload = json.loads(text)
    except (OSError, ValueError, UnicodeError, RecursionError):
        result = {
            "valid": False, "scope": SCOPE,
            "errors": [{"field": "$", "code": "input_error", "message": "읽을 수 있는 유효한 UTF-8 JSON 입력이 필요합니다."}],
            "computed": {"ends_at": None, "allocated_minutes": None, "remaining_minutes": None},
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2
    result = validate_lecture(payload)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
