import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
GUARD = ROOT / "scripts" / "guard_release.sh"


class ReleaseGuardTests(unittest.TestCase):
    def run_guard(self, output="", status=0, tag="v1.7.2"):
        with tempfile.TemporaryDirectory() as tmp:
            gh = Path(tmp) / "gh"
            gh.write_text(
                "#!/bin/sh\n"
                "printf '%s' \"$GH_FAKE_OUTPUT\"\n"
                "exit \"$GH_FAKE_STATUS\"\n",
                encoding="utf-8",
            )
            gh.chmod(0o755)
            env = {
                **os.environ,
                "PATH": f"{tmp}:{os.environ.get('PATH', '')}",
                "GH_FAKE_OUTPUT": output,
                "GH_FAKE_STATUS": str(status),
                "RELEASE_TAG": tag,
                "RELEASE_REPOSITORY": "owner/repo",
            }
            return subprocess.run(
                ["bash", str(GUARD)], env=env, text=True, capture_output=True, check=False
            )

    def test_draft_with_matching_tag_blocks_release(self):
        result = self.run_guard("v1.7.2\x1f123\x1ftrue\n")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("draft or published", result.stderr)

    def test_published_matching_tag_blocks_release(self):
        result = self.run_guard("v1.7.2\x1f456\x1ffalse\n")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("draft or published", result.stderr)

    def test_only_nonmatching_tags_allow_release(self):
        result = self.run_guard("v1.7.1\x1f123\x1ffalse\n")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_unbound_draft_warns_but_does_not_block_release(self):
        for entry in ("\x1f789\x1ftrue\n", "untagged-789\x1f789\x1ftrue\n"):
            with self.subTest(entry=entry):
                result = self.run_guard(entry)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("unrelated untagged draft", result.stderr)

    def test_unbound_published_release_does_not_block(self):
        result = self.run_guard("untagged-789\x1f789\x1ffalse\n")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_release_api_failure_fails_closed(self):
        result = self.run_guard("network error", status=1)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("refusing to publish", result.stderr)

    def test_pipe_in_tag_does_not_confuse_csv_parsing(self):
        result = self.run_guard("v1.7|2\x1f123\x1ffalse\n", tag="v1.7|2")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("draft or published", result.stderr)

    def test_release_job_checks_out_script_before_running_guard(self):
        workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        match = re.search(
            r"(?ms)^  release:\s*\n(?P<body>.*?)(?=^  [A-Za-z0-9_-]+:\s*$|\Z)",
            workflow,
        )
        self.assertIsNotNone(match, "release job not found")
        release_job = match.group("body")
        checkout = re.search(r"(?m)^\s*-\s+uses:\s*actions/checkout@[^\s#]+", release_job)
        guard = re.search(r"(?m)^\s*bash\s+scripts/guard_release\.sh\s*$", release_job)
        self.assertIsNotNone(checkout, "release job must checkout the repository")
        self.assertIsNotNone(guard, "release job must run guard_release.sh")
        self.assertLess(checkout.start(), guard.start())


if __name__ == "__main__":
    unittest.main()
