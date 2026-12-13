"""Executable guardrails for the initial typed core payload contracts."""
import unittest
from typing import get_type_hints

from momo_player.core import jobs, media


class TestCorePayloadTypes(unittest.TestCase):
    def test_job_snapshot_fields_and_states_are_explicit(self):
        self.assertEqual(set(jobs.JobSnapshot.__annotations__), {
            "id", "kind", "key", "state", "stage", "error", "error_code",
            "result", "since", "updated", "committing",
        })
        self.assertEqual(jobs.JobState.__args__, (
            "queued", "running", "canceling", "done", "failed", "canceled",
        ))
        self.assertEqual(get_type_hints(jobs.get)["return"], jobs.JobSnapshot | None)
        self.assertEqual(get_type_hints(jobs.start)["return"], jobs.JobSnapshot)

    def test_probe_result_has_fixed_metadata_types(self):
        self.assertEqual(get_type_hints(media.ProbeResult), {
            "duration": float,
            "sampleRate": float,
            "channels": int,
        })
        self.assertEqual(get_type_hints(media.probe)["return"], media.ProbeResult)


if __name__ == "__main__":
    unittest.main()
