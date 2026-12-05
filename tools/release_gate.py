"""Fail-closed exact-commit CI evidence check, NOT a production approval.

Consume GitHub Actions list-runs API pages obtained by a trusted operator.
This tool does not verify the authenticity of manually supplied JSON.
"""
import argparse
import json
from pathlib import Path
import re

REQUIRED = (".github/workflows/ci.yml", ".github/workflows/android.yml",
            ".github/workflows/ios.yml", ".github/workflows/desktop.yml")
MAX_INPUT = 16 * 1024 * 1024
MANUAL_GATES = (
    "physical Android, iOS and desktop acceptance",
    "signed release packages and trusted signing identity",
    "installation, upgrade, rollback and recovery acceptance",
    "independent security review and dependency reproducibility",
    "documented supported scope and maintainer approval",
)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON field")
        result[key] = value
    return result


def evaluate(pages, commit):
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("full lowercase source SHA required")
    if isinstance(pages, dict):
        pages = [pages]
    if not isinstance(pages, list) or not pages:
        raise ValueError("GitHub API pages required")
    runs = {}
    totals = set()
    for page in pages:
        if not isinstance(page, dict) or type(page.get("total_count")) is not int:
            raise ValueError("invalid API response")
        totals.add(page["total_count"])
        items = page.get("workflow_runs")
        if not isinstance(items, list):
            raise ValueError("invalid run collection")
        for run in items:
            if not isinstance(run, dict) or type(run.get("id")) is not int or run["id"] <= 0:
                raise ValueError("invalid workflow run")
            if run["id"] in runs:
                raise ValueError("duplicate workflow run; fetch fresh complete pages")
            runs[run["id"]] = run
    if totals != {len(runs)}:
        raise ValueError("incomplete or inconsistent API pagination")
    result = []
    for path in REQUIRED:
        matches = [r for r in runs.values() if r.get("path") == path
                   and r.get("head_sha") == commit and r.get("head_branch") == "main"
                   and r.get("event") == "push"]
        if not matches:
            result.append({"workflow": path, "status": "missing", "passed": False})
            continue
        for r in matches:
            if any(type(r.get(k)) is not int or r[k] <= 0 for k in ("run_number", "run_attempt")):
                raise ValueError("invalid run ordering metadata")
        latest = max(matches, key=lambda r: (r["run_number"], r["run_attempt"], r["id"]))
        passed = latest.get("status") == "completed" and latest.get("conclusion") == "success"
        result.append({"workflow": path, "run_id": latest["id"],
                       "run_attempt": latest["run_attempt"], "status": latest.get("status"),
                       "conclusion": latest.get("conclusion"), "passed": passed})
    return {"format": "nexus-ci-evidence-v1", "commit": commit, "checks": result,
            "ci_passed": all(r["passed"] for r in result),
            "production_approved": False, "manual_gates_not_assessed": list(MANUAL_GATES)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--commit", required=True)
    p.add_argument("--runs-json", required=True, type=Path)
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    try:
        with a.runs_json.open("rb") as stream:
            raw = stream.read(MAX_INPUT + 1)
        if len(raw) > MAX_INPUT:
            raise ValueError("API response too large")
        report = evaluate(json.loads(raw, object_pairs_hook=unique_object), a.commit)
        message = json.dumps(report, indent=2) + "\n"
        if a.output:
            with a.output.open("x", encoding="utf-8") as stream:
                stream.write(message)
        print(message, end="")
    except (OSError, ValueError) as error:
        p.exit(2, f"CI evidence rejected: {error}\n")
    return 0 if report["ci_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
