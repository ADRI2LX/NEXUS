import unittest

from release_gate import evaluate, REQUIRED

SHA = "a" * 40


def run(path, i, **changes):
    return dict({"path": path, "id": i, "run_number": i, "run_attempt": 1,
                 "head_sha": SHA, "head_branch": "main", "event": "push",
                 "status": "completed", "conclusion": "success"}, **changes)


def page(items):
    return {"total_count": len(items), "workflow_runs": items}


class ReleaseGateTest(unittest.TestCase):
    def setUp(self):
        self.runs = [run(path, i) for i, path in enumerate(REQUIRED, 1)]

    def test_all_green_is_not_production_approval(self):
        report = evaluate(page(self.runs), SHA)
        self.assertTrue(report["ci_passed"])
        self.assertFalse(report["production_approved"])
        self.assertTrue(report["manual_gates_not_assessed"])

    def test_missing_or_wrong_source(self):
        for changes in ({"head_sha": "b" * 40}, {"event": "pull_request"}, {"head_branch": "dev"}):
            with self.subTest(changes=changes):
                items = self.runs[:-1] + [run(REQUIRED[-1], 4, **changes)]
                self.assertFalse(evaluate(page(items), SHA)["ci_passed"])
        self.assertFalse(evaluate(page(self.runs[:-1]), SHA)["ci_passed"])

    def test_failed_cancelled_and_pending(self):
        for status, conclusion in (("completed", "failure"), ("completed", "cancelled"),
                                   ("in_progress", None), ("queued", None), ("completed", "skipped")):
            with self.subTest(status=status, conclusion=conclusion):
                items = self.runs[:-1] + [run(REQUIRED[-1], 4, status=status, conclusion=conclusion)]
                self.assertFalse(evaluate(page(items), SHA)["ci_passed"])

    def test_newer_failure_supersedes_older_success(self):
        items = self.runs + [run(REQUIRED[0], 10, conclusion="failure")]
        self.assertFalse(evaluate(page(items), SHA)["ci_passed"])
        items[-1] = run(REQUIRED[0], 10, run_attempt=2)
        self.assertTrue(evaluate(page(items), SHA)["ci_passed"])

    def test_complete_pages_and_reject_duplicates(self):
        pages = [{"total_count": 4, "workflow_runs": self.runs[:2]},
                 {"total_count": 4, "workflow_runs": self.runs[2:]}]
        self.assertTrue(evaluate(pages, SHA)["ci_passed"])
        with self.assertRaises(ValueError):
            evaluate(pages[:1], SHA)
        with self.assertRaises(ValueError):
            evaluate(page(self.runs + self.runs[:1]), SHA)

    def test_bad_order_or_commit(self):
        with self.assertRaises(ValueError):
            evaluate(page(self.runs), "main")
        self.runs[0]["run_attempt"] = True
        with self.assertRaises(ValueError):
            evaluate(page(self.runs), SHA)
