"""Static contract checks for the installed, profile-local skill skeleton."""
from pathlib import Path
import os
import re
import unittest

SKILL_ROOT = Path(os.environ.get(
    "SENIOR_SKILL_ROOT",
    str(Path(__file__).resolve().parents[1] / "skills/senior-smartphone-instructor"),
))


class TestSkillSkeleton(unittest.TestCase):
    def test_main_skill_contract(self):
        path = SKILL_ROOT / "SKILL.md"
        self.assertTrue(path.is_file(), "Profile-local SKILL.md has not been implemented")
        text = path.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"))
        front, sep, body = text[4:].partition("\n---\n")
        self.assertTrue(sep, "Missing closing YAML frontmatter")
        fields = dict(re.findall(r"^([a-z_]+):\s*(.+)$", front, re.M))
        self.assertEqual(fields["name"], "senior-smartphone-instructor")
        self.assertEqual(fields["version"], "0.3.0")
        description = fields["description"].strip('"')
        self.assertLessEqual(len(description), 60)
        self.assertTrue(description.endswith("."))
        for heading in ("## When to Use", "## Procedure", "## Pitfalls", "## Verification"):
            self.assertIn(heading, body)
        for field in ("starts_at", "timezone", "duration_minutes", "topic"):
            self.assertIn(field, body)
        self.assertIn("draft_only", body)
        self.assertIn("주 1회", body)
        self.assertIn("60분", body)
        self.assertIn("12주", body)
        self.assertNotIn("/home/hermes", text)


    def test_supporting_files_resolve(self):
        main = (SKILL_ROOT / "SKILL.md").read_text(encoding="utf-8")
        links = re.findall(r"\]\(((?:references|templates)/[^)]+)\)", main)
        self.assertEqual(len(links), 5)
        for relative in links:
            with self.subTest(file=relative):
                path = SKILL_ROOT / relative
                self.assertTrue(path.is_file(), f"Missing supporting file: {relative}")
                content = path.read_text(encoding="utf-8")
                self.assertGreater(len(content), 120)
                self.assertNotIn("/home/hermes", content)


if __name__ == "__main__":
    unittest.main()
