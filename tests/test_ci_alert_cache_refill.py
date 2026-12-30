"""A failed BuildStream cache refill on main must open an alert issue."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    path = ROOT / ".github/workflows" / name
    return yaml.load(path.read_text(), Loader=yaml.BaseLoader)


class CacheRefillAlertTests(unittest.TestCase):
    def test_refill_is_watched(self):
        alert = load("ci-alert.yml")
        refill_name = load("bst-cache.yml")["name"]
        self.assertIn(refill_name, alert["on"]["workflow_run"]["workflows"])
        self.assertIn("cache-refill-alert", alert["jobs"])
        condition = alert["jobs"]["cache-refill-alert"]["if"]
        self.assertIn(f"workflow_run.name == '{refill_name}'", condition)
        self.assertIn("workflow_run.head_branch == 'main'", condition)
        self.assertIn("workflow_run.conclusion == 'failure'", condition)
        self.assertIn("workflow_run.conclusion == 'timed_out'", condition)
        self.assertIn("workflow_run.conclusion == 'cancelled'", condition)
        self.assertIn("workflow_run.conclusion == 'success'", condition)

    def test_cancelled_runs_only_alert_when_near_timeout(self):
        alert = load("ci-alert.yml")
        step = alert["jobs"]["cache-refill-alert"]["steps"][1]
        self.assertEqual(
            step["env"]["RUN_ID"], "${{ github.event.workflow_run.id }}"
        )
        run_script = step["run"]
        match = re.search(r"--jq '([^']+)'", run_script)
        self.assertIsNotNone(match, "expected jq filter for cancelled runs")
        jq_filter = match.group(1)

        jq_bin = shutil.which("jq")
        if jq_bin is None:
            self.skipTest("jq not installed")

        def run_jq(jobs):
            proc = subprocess.run(
                [jq_bin, "-r", jq_filter],
                input=json.dumps({"jobs": jobs}),
                capture_output=True,
                text=True,
                check=True,
            )
            return proc.stdout.strip()

        # Cancelled after 360 minutes (hits timeout-minutes): should alert.
        self.assertEqual(
            run_jq([
                {
                    "conclusion": "cancelled",
                    "started_at": "2026-12-29T05:29:00Z",
                    "completed_at": "2026-12-29T11:29:00Z",
                }
            ]),
            "1",
        )
        # Job explicitly marked timed_out inside a cancelled run: should alert.
        self.assertEqual(
            run_jq([
                {
                    "conclusion": "timed_out",
                    "started_at": "2026-12-29T05:29:00Z",
                    "completed_at": "2026-12-29T05:30:00Z",
                }
            ]),
            "1",
        )
        # Cancelled early (e.g. concurrency replacement after 10 minutes): no alert.
        self.assertEqual(
            run_jq([
                {
                    "conclusion": "cancelled",
                    "started_at": "2026-12-29T05:29:00Z",
                    "completed_at": "2026-12-29T05:39:00Z",
                }
            ]),
            "0",
        )
        # Queued job cancelled before starting (null timestamps): no alert.
        self.assertEqual(
            run_jq([
                {
                    "conclusion": "cancelled",
                    "started_at": None,
                    "completed_at": None,
                }
            ]),
            "0",
        )

    def test_publish_alert_ignores_refill_runs(self):
        alert = load("ci-alert.yml")
        publish_name = load("registry-actions.yml")["name"]
        condition = alert["jobs"]["alert"]["if"]
        self.assertIn(f"workflow_run.name == '{publish_name}'", condition)

    def test_concurrency_is_scoped_per_workflow(self):
        group = load("ci-alert.yml")["concurrency"]["group"]
        self.assertIn("github.event.workflow_run.name", group)


if __name__ == "__main__":
    unittest.main()
