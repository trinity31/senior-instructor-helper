"""Replay an actual model artifact through internal storage; never creates members.

Developer evidence lives under evidence/storage-replay, not production users/.
"""
from pathlib import Path
from uuid import uuid4
import importlib.util
import json
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
VALIDATOR = ROOT / "skills/senior-smartphone-instructor/scripts/validate_lecture.py"
sys.path.insert(0, str(ROOT))
from web.server.storage.lecture_store import LectureStore, NotFound, VersionConflict, InvalidLecture


def validator():
    spec = importlib.util.spec_from_file_location("replay_lecture_validator", VALIDATOR)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.validate_lecture


def main():
    if len(sys.argv) == 5 and sys.argv[1] == "--read-back":
        bound = LectureStore(Path(sys.argv[2]), validator=validator()).for_user(sys.argv[3])
        print(json.dumps(bound.load(sys.argv[4]), ensure_ascii=False))
        return
    source = ROOT / "evidence/skill-skeleton/one-lesson-draft.response.json"
    original = json.loads(source.read_text(encoding="utf-8"))
    run_dir = ROOT / "evidence/storage-replay" / str(uuid4())
    run_dir.mkdir(parents=True)
    data_root = run_dir / "data"
    store = LectureStore(data_root, validator=validator())
    user_a, user_b = str(uuid4()), str(uuid4())
    bound = store.for_user(user_a)
    first = bound.create(original)
    readback = subprocess.run(
        [sys.executable, "-B", str(Path(__file__)), "--read-back", str(data_root), user_a, first["lecture_id"]],
        capture_output=True, text=True, check=True, timeout=15,
    )
    record = json.loads(readback.stdout)
    assert record["payload"] == original
    changed = json.loads(json.dumps(original))
    changed["lecture"]["topic"] += " — 수정본 테스트"
    second = bound.update(first["lecture_id"], changed, expected_version=1)
    assert bound.load(first["lecture_id"])["payload"] == changed
    assert bound.load(first["lecture_id"], version=1)["payload"] == original
    denied = False
    try:
        store.for_user(user_b).load(first["lecture_id"])
    except NotFound:
        denied = True
    assert denied
    stale_rejected = False
    try:
        bound.update(first["lecture_id"], changed, expected_version=1)
    except VersionConflict:
        stale_rejected = True
    assert stale_rejected
    invalid = json.loads(json.dumps(original))
    invalid["instructor_plan"][0]["minutes"] += 1
    invalid_rejected = False
    try:
        bound.update(first["lecture_id"], invalid, expected_version=2)
    except InvalidLecture:
        invalid_rejected = True
    assert invalid_rejected
    report = {
        "scope": "trusted_internal_storage_replay_not_web_auth",
        "source": str(source), "fixture_data_root": str(data_root),
        "fixture_user_a": user_a, "fixture_user_b": user_b,
        "lecture_id": first["lecture_id"],
        "create_receipt": first, "update_receipt": second,
        "fresh_process_roundtrip_equal": record["payload"] == original,
        "original_version_preserved": bound.load(first["lecture_id"], version=1)["payload"] == original,
        "versions": bound.list_versions(first["lecture_id"]),
        "other_scope_read_denied": denied, "stale_update_rejected": stale_rejected,
        "invalid_schedule_update_rejected": invalid_rejected,
        "files": sorted(str(path) for path in data_root.rglob("v*.json")),
    }
    output = run_dir / "report.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"report_path": str(output), "report": report}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
