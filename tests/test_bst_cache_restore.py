"""Guard the BuildStream cache refill restore keys and pruning.

The refill workflow must reuse a usable older cache for the same architecture
when the cache for the current inputs does not exist. It does this by asking
actions/cache/restore to try the exact current-input key first and then fall
back to the architecture prefix. If the fallback is missing, an ARM64 refill
whose inputs changed starts cold even though an older ARM64 cache exists, and
the next refill repeats the hour-long cold build.

This check reads the real workflow and asserts the restore-keys list both
tokens in that order: the exact-input prefix, then the architecture prefix.
It fails against a workflow that only lists the exact-input prefix.

The prune step is also run against a fake gh: a cache that GitHub already
evicted must not fail the job, while any other delete error still must.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/bst-cache.yml"

EXACT_INPUT = "${{ steps.cache-key.outputs.inputs }}"
ARCH_PREFIX = "${{ env.CACHE_PREFIX }}"


# Lists two old caches and the one to keep; deleting id 1 fails with $DELETE_ERROR.
FAKE_GH = """#!/usr/bin/env bash
if [[ "$2" == list ]]; then
  printf '1 old-a\\n2 old-b\\n3 keep\\n'
elif [[ "$3" == 1 ]]; then
  echo "$DELETE_ERROR" >&2
  exit 1
fi
"""


def run_prune(delete_error):
    """Run the real prune script the way Actions does, with a fake gh."""
    workflow = yaml.load(WORKFLOW.read_text(), Loader=yaml.BaseLoader)
    script = next(
        s["run"]
        for s in workflow["jobs"]["refill"]["steps"]
        if s.get("name") == "Prune older BuildStream caches"
    )
    with tempfile.TemporaryDirectory() as tmp:
        gh = Path(tmp) / "gh"
        gh.write_text(FAKE_GH)
        gh.chmod(0o755)
        env = {
            "PATH": f"{tmp}{os.pathsep}{os.environ['PATH']}",
            "CACHE_PREFIX": "bst-",
            "GITHUB_REF": "refs/heads/main",
            "KEEP_KEY": "keep",
            "DELETE_ERROR": delete_error,
        }
        return subprocess.run(
            ["bash", "-e", "-c", script], env=env, capture_output=True, text=True
        )


class PruneTests(unittest.TestCase):
    def test_already_evicted_cache_does_not_fail_the_step(self):
        result = run_prune("X Could not find a cache matching 1 in owner/repo")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Deleting old-b", result.stdout)
        self.assertNotIn("Deleting keep", result.stdout)

    def test_other_delete_errors_still_fail_the_step(self):
        result = run_prune("HTTP 403: Resource not accessible by integration")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("HTTP 403", result.stdout + result.stderr)
        self.assertNotIn("Deleting old-b", result.stdout)


def restore_key_lines():
    """Return the non-empty restore-keys lines of the Restore step, top to bottom."""
    workflow = yaml.load(WORKFLOW.read_text(), Loader=yaml.BaseLoader)
    step = next(
        s
        for s in workflow["jobs"]["refill"]["steps"]
        if s.get("name") == "Restore BuildStream cache"
    )
    keys = step["with"]["restore-keys"]
    return [line.strip() for line in keys.splitlines() if line.strip()]


class RestoreKeyTests(unittest.TestCase):
    def test_restore_keys_have_exact_input_then_architecture_prefix(self):
        # The regression this guard exists for: a workflow that lists only the
        # exact-input prefix passes nothing to fall back on. This assertion
        # fails against that workflow and passes once the fallback is added.
        self.assertEqual(
            restore_key_lines(),
            [EXACT_INPUT, ARCH_PREFIX],
            "restore-keys must list the exact-input prefix first, then the "
            "architecture-prefix fallback",
        )

    def test_architecture_prefix_fallback_present(self):
        lines = restore_key_lines()
        self.assertIn(ARCH_PREFIX, lines)
        self.assertEqual(lines[0], EXACT_INPUT,
                         "exact-input prefix must keep top preference")
        self.assertEqual(lines.index(ARCH_PREFIX), 1,
                         "architecture prefix must follow the exact-input prefix")

    def test_no_extra_restore_tokens(self):
        self.assertEqual(len(restore_key_lines()), 2)


if __name__ == "__main__":
    unittest.main()
