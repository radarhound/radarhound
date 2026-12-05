"""B22: one finding per root cause, with its sites and each site's trigger."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from radarhound import budget as budget_mod
from radarhound import config as config_mod
from radarhound.chunking import Chunk
from radarhound.engines.fake import FakeEngine
from radarhound.passes import group as group_mod
from radarhound.router import Decision
from radarhound.scope import ChangedFile, Scope


def _budget():
    return budget_mod.Budget(40, 30)


def _three_findings():
    return [
        {"severity": "Major", "category": "c", "file": "src/a.py",
         "line_start": 10, "line_end": 11, "title": "ticket spent early A",
         "body": "b1", "trigger": "T1", "evidence": ["src/a.py:10"],
         "verdict": "CONFIRMED", "lessons": []},
        {"severity": "Major", "category": "c", "file": "src/b.py",
         "line_start": 20, "line_end": 21, "title": "ticket spent early B",
         "body": "b2", "trigger": "T2", "evidence": ["src/b.py:20"],
         "verdict": "CONFIRMED", "lessons": []},
        {"severity": "Major", "category": "c", "file": "src/c.py",
         "line_start": 30, "line_end": 31, "title": "ticket spent early C",
         "body": "b3", "trigger": "T3", "evidence": ["src/c.py:30"],
         "verdict": "CONFIRMED", "lessons": []},
    ]


def _render(findings, grouping=None):
    from radarhound import output as output_mod

    scope = Scope(
        base_sha="b" * 40, head_sha="h" * 40, range_from="b" * 40,
        files=[ChangedFile(path="src/a.py", added=10, deleted=2,
                            status="M"),
               ChangedFile(path="src/b.py", added=10, deleted=2,
                            status="M"),
               ChangedFile(path="src/c.py", added=10, deleted=2,
                            status="M")],
    )
    decision = Decision(review=True, depth="deep", reason="r")
    chunks = [Chunk(files=["src/a.py", "src/b.py", "src/c.py"],
                    diff_lines=36)]
    payload = output_mod.build_payload(
        "r-b22", scope, decision, chunks, findings, [], [], [], [],
        None, {"hunt": "fake", "verify": "fake"}, 2.5,
        grouping=grouping,
    )
    return output_mod.render_markdown(payload, chunks, scope)


class PrefixTest(unittest.TestCase):
    def test_same_defect_class_rule_added(self):
        text = group_mod.load_group_prefix()
        self.assertIn("SAME defect class at different sites", text)
        self.assertIn("fixing one would fix the other", text)

    def test_a_shared_theme_across_unrelated_files_is_not_a_group(self):
        # #135: two scripts that each fail open were one group, so one
        # verdict covered an unrelated defect.
        text = group_mod.load_group_prefix()
        self.assertIn("A shared theme is not a root cause", text)
        self.assertIn("only when they share code", text)
        self.assertIn("restates a code defect", text)

    def test_head_choice_left_to_group_py(self):
        text = group_mod.load_group_prefix()
        self.assertNotIn("states the class best", text)


class GroupTriggerTest(unittest.TestCase):
    def test_also_carries_triggers_and_head_is_first(self):
        cfg = config_mod.default_config()
        tmp = Path(tempfile.mkdtemp(prefix="rh-test-b22-group-")).resolve()
        self.addCleanup(shutil.rmtree, str(tmp), True)
        fake = FakeEngine(
            responses=json.dumps({"groups": [[1, 2, 3]]}))
        findings = _three_findings()
        out, info, _records = group_mod.group_findings(
            findings, fake, "fake", cfg, str(tmp), _budget(),
            str(tmp / "calls.jsonl"), "r1",
            raw_dir=str(tmp / "raw"))
        self.assertIs(out, findings)
        # Same severity, so the head stays the first code member (id 1).
        self.assertEqual(
            [(item["group"], item["group_head"]) for item in findings],
            [(1, True), (1, False), (1, False)])
        head = findings[0]
        self.assertEqual(len(head["also"]), 2)
        self.assertEqual(head["also"][0]["trigger"], "T2")
        self.assertEqual(head["also"][1]["trigger"], "T3")
        self.assertEqual(head["also"][0]["kind"], "code")
        self.assertEqual(head["also"][1]["kind"], "code")

    def test_trigger_truncated_to_200_chars(self):
        cfg = config_mod.default_config()
        tmp = Path(tempfile.mkdtemp(prefix="rh-test-b22-trunc-")).resolve()
        self.addCleanup(shutil.rmtree, str(tmp), True)
        fake = FakeEngine(
            responses=json.dumps({"groups": [[1, 2]]}))
        findings = _three_findings()[:2]
        findings[1]["trigger"] = "x" * 500
        group_mod.group_findings(
            findings, fake, "fake", cfg, str(tmp), _budget(),
            str(tmp / "calls.jsonl"), "r1",
            raw_dir=str(tmp / "raw"))
        self.assertEqual(findings[0]["also"][0]["trigger"], "x" * 200)

    def test_missing_trigger_stored_empty(self):
        cfg = config_mod.default_config()
        tmp = Path(tempfile.mkdtemp(prefix="rh-test-b22-miss-")).resolve()
        self.addCleanup(shutil.rmtree, str(tmp), True)
        fake = FakeEngine(
            responses=json.dumps({"groups": [[1, 2]]}))
        findings = _three_findings()[:2]
        del findings[1]["trigger"]
        group_mod.group_findings(
            findings, fake, "fake", cfg, str(tmp), _budget(),
            str(tmp / "calls.jsonl"), "r1",
            raw_dir=str(tmp / "raw"))
        self.assertEqual(findings[0]["also"][0]["trigger"], "")


class RenderSitesTest(unittest.TestCase):
    def test_head_heading_and_also_triggers(self):
        cfg = config_mod.default_config()
        tmp = Path(tempfile.mkdtemp(prefix="rh-test-b22-render-")).resolve()
        self.addCleanup(shutil.rmtree, str(tmp), True)
        fake = FakeEngine(
            responses=json.dumps({"groups": [[1, 2, 3]]}))
        findings = _three_findings()
        _out, info, _records = group_mod.group_findings(
            findings, fake, "fake", cfg, str(tmp), _budget(),
            str(tmp / "calls.jsonl"), "r1",
            raw_dir=str(tmp / "raw"))
        text = _render(findings, info)
        heads = [line for line in text.splitlines()
                 if line.startswith("### Major: ticket spent early A")]
        self.assertEqual(len(heads), 1)
        self.assertTrue(heads[0].endswith("(3 sites)"), heads[0])
        also = [line for line in text.splitlines()
                if line.startswith("Also:")]
        self.assertEqual(len(also), 2)
        self.assertTrue(also[0].endswith(" - trigger: T2"), also[0])
        self.assertTrue(also[1].endswith(" - trigger: T3"), also[1])

    def test_head_without_also_has_no_suffix(self):
        finding = {
            "severity": "Major", "category": "c", "file": "src/a.py",
            "line_start": 10, "line_end": 11, "title": "lone defect",
            "body": "b1", "trigger": "T1", "evidence": ["src/a.py:10"],
            "verdict": "CONFIRMED", "lessons": [], "kind": "code",
        }
        text = _render([finding])
        heads = [line for line in text.splitlines()
                 if line.startswith("### Major: lone defect")]
        self.assertEqual(len(heads), 1)
        self.assertNotIn("sites", heads[0])

    def test_also_without_trigger_has_no_suffix(self):
        finding = {
            "severity": "Major", "category": "c", "file": "src/a.py",
            "line_start": 10, "line_end": 11, "title": "ticket root",
            "body": "b1", "trigger": "T1", "evidence": ["src/a.py:10"],
            "verdict": "CONFIRMED", "lessons": [], "kind": "code",
            "group": 1, "group_head": True, "group_severity": "Major",
            "also": [{
                "file": "src/b.py", "line_start": 20,
                "title": "ticket spent early B", "severity": "Major",
                "origin": None, "kind": "code",
            }],
        }
        text = _render([finding])
        also = [line for line in text.splitlines()
                if line.startswith("Also:")]
        self.assertEqual(len(also), 1)
        self.assertNotIn(" - trigger:", also[0])

    def test_unsure_head_suffix_comes_last(self):
        finding = {
            "severity": "Major", "category": "c", "file": "src/a.py",
            "line_start": 10, "line_end": 11, "title": "ticket root",
            "body": "b1", "trigger": "T1", "evidence": ["src/a.py:10"],
            "verdict": "CONFIRMED", "unsure": True, "lessons": [],
            "kind": "code",
            "group": 1, "group_head": True, "group_severity": "Major",
            "also": [
                {"file": "src/b.py", "line_start": 20,
                 "title": "ticket spent early B", "severity": "Major",
                 "origin": None, "kind": "code", "trigger": "T2"},
                {"file": "src/c.py", "line_start": 30,
                 "title": "ticket spent early C", "severity": "Major",
                 "origin": None, "kind": "code", "trigger": "T3"},
            ],
        }
        text = _render([finding])
        heads = [line for line in text.splitlines()
                 if line.startswith("### Major: ticket root")]
        self.assertEqual(len(heads), 1)
        self.assertTrue(heads[0].endswith("(unsure) (3 sites)"), heads[0])

    def test_only_code_members_count_as_sites(self):
        finding = {
            "severity": "Major", "category": "c", "file": "src/a.py",
            "line_start": 10, "line_end": 11, "title": "ticket root",
            "body": "b1", "trigger": "T1", "evidence": ["src/a.py:10"],
            "verdict": "CONFIRMED", "lessons": [], "kind": "code",
            "group": 1, "group_head": True, "group_severity": "Major",
            "also": [
                {"file": "src/b.py", "line_start": 20,
                 "title": "ticket spent early B", "severity": "Major",
                 "origin": None, "kind": "code", "trigger": "T2"},
                {"file": "tests/test_a.py", "line_start": 7,
                 "title": "ticket test restates", "severity": "Major",
                 "origin": None, "kind": "test", "trigger": "T3"},
            ],
        }
        text = _render([finding])
        heads = [line for line in text.splitlines()
                 if line.startswith("### Major: ticket root")]
        self.assertEqual(len(heads), 1)
        self.assertTrue(heads[0].endswith("(2 sites)"), heads[0])
        solo = {
            "severity": "Major", "category": "c", "file": "src/a.py",
            "line_start": 10, "line_end": 11, "title": "ticket solo",
            "body": "b1", "trigger": "T1", "evidence": ["src/a.py:10"],
            "verdict": "CONFIRMED", "lessons": [], "kind": "code",
            "group": 1, "group_head": True, "group_severity": "Major",
            "also": [{
                "file": "tests/test_a.py", "line_start": 7,
                "title": "ticket test restates", "severity": "Major",
                "origin": None, "kind": "test", "trigger": "T3",
            }],
        }
        solo_text = _render([solo])
        solo_heads = [line for line in solo_text.splitlines()
                      if line.startswith("### Major: ticket solo")]
        self.assertEqual(len(solo_heads), 1)
        self.assertNotIn("sites", solo_heads[0])


if __name__ == "__main__":
    unittest.main()
