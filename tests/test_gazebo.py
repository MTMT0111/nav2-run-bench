"""Replay four Gazebo captures without installing ROS or a simulator."""

from hashlib import sha256
from itertools import pairwise
import json
from pathlib import Path
import unittest

from nav_bench import evaluate, read_events
from run_plot import render


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
METADATA = json.loads((EXAMPLES / "gazebo-runs.json").read_text(encoding="utf-8"))
RUNS = METADATA["experiments"] + METADATA["repeats"]


class GazeboCaptureTests(unittest.TestCase):
    def test_capture_matches_independent_trial_metadata(self):
        self.assertEqual([run["xy_tolerance_m"] for run in RUNS], [0.10, 0.03] * 2)
        for run in RUNS:
            path = EXAMPLES / run["events"]
            self.assertEqual(sha256(path.read_bytes()).hexdigest(), run["sha256"])
            events = list(read_events(path))
            rows = evaluate(events)["attempts"]
            self.assertEqual(len(rows), 3)
            for row, trial in zip(rows, run["trials"], strict=True):
                with self.subTest(file=path.name, run=row["run_id"]):
                    self.assertEqual(row["goal_id"], trial["goal_id"])
                    self.assertEqual(row["outcome"], trial["status"])
                    self.assertEqual(row["duration_s"], trial["duration_s"])
                    self.assertTrue(row["ends_at_result"])
                    self.assertEqual(row["trace"][-1], trial["result_position"])
                    samples = [events[i-1]["t_ns"] for i in row["source_lines"]]
                    self.assertLessEqual(max(b-a for a, b in pairwise(samples)), 100_000_000)
                    self.assertLess(abs(samples[-1] - trial["odom_stamp_ns"]), 100_000_000)
                    self.assertGreater(trial["feedback_messages"], 0)

    def test_same_three_tasks_have_distinct_action_ids(self):
        groups = [evaluate(read_events(EXAMPLES / r["events"]))["attempts"] for r in RUNS]
        self.assertEqual(len({row["goal_id"] for rows in groups for row in rows}), 12)
        for rows in groups[1:]:
            for a, b in zip(groups[0], rows, strict=True):
                for field in ("map_id", "frame", "target", "run_id"):
                    self.assertEqual(a[field], b[field])
                self.assertEqual((a["outcome"], b["outcome"]), ("succeeded", "succeeded"))

    def test_rebuild_both_multi_goal_plots(self):
        for run in METADATA["experiments"]:
            path = EXAMPLES / run["events"]
            report = evaluate(read_events(path))
            figure = render(report, compare_goals=True)
            self.assertIn("Error · cm", figure)
            self.assertEqual(figure, path.with_suffix(".svg").read_text(encoding="utf-8"))
