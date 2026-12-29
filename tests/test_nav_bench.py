"""Contract tests for action lifecycles, metric validity and report reproduction."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from xml.etree import ElementTree

from nav_bench import evaluate, read_events
from nav2_events import Nav2Events
from run_plot import chart_rows, render

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "synthetic.jsonl"


def record(kind, t, **fields):
    return dict(run_id="a", goal_id="g", event=kind, t_ns=t, **fields)


GOAL = record("goal", 0, map_id="yard", frame="map", start=[0, 0], target=[3, 4])
ACK = record("accepted", 1)
POSE = record("pose", 2, frame="map", position=[3, 0])
END = record("result", 3, status="succeeded", frame="map", position=[3, 4])


def first(events):
    return evaluate(events)["attempts"][0]


class TestAttempts(unittest.TestCase):
    def test_all_six_outcomes_and_source_lines(self):
        report = evaluate(read_events(EXAMPLE))
        summary = report["summary"]
        self.assertEqual(summary["total"], 7)
        self.assertEqual(summary["counts"], dict(succeeded=2, aborted=1, rejected=1,
                                                canceled=1, timed_out=1, incomplete=1))
        self.assertEqual(summary["success_rate"], 2 / 7)
        self.assertEqual(summary["successful_only"]["duration_s"],
                         dict(n=2, median=13.5, p95=15))
        self.assertEqual(report["attempts"][5]["source_lines"], [27])
        self.assertEqual(report["attempts"][5]["issues"], ["missing_result"])
        self.assertAlmostEqual(report["attempts"][0]["final_error_m"], .05)
        self.assertAlmostEqual(report["attempts"][1]["sampled_path_m"], 4.66, places=2)

    def test_interleaving_and_reused_ids_do_not_leak_results(self):
        events = [GOAL, dict(GOAL, run_id="b"), ACK, dict(GOAL, goal_id="h"), END,
                  dict(ACK, run_id="b"), dict(END, run_id="b", status="canceled")]
        report = evaluate(events)
        self.assertEqual([a["outcome"] for a in report["attempts"]],
                         ["succeeded", "canceled", "incomplete"])
        self.assertEqual(report["attempts"][0]["source_lines"], [1, 3, 5])
        self.assertEqual(report["summary"]["success_rate"], 1 / 3)

    def test_sampled_path_is_not_start_to_goal_distance(self):
        row = first([GOAL, ACK, POSE, END])
        self.assertEqual(row["duration_s"], 3e-9)
        self.assertEqual(row["sampled_path_m"], 7)
        self.assertEqual(row["final_error_m"], 0)
        self.assertTrue(row["ends_at_result"])

    def test_feedback_is_not_used_as_a_terminal_pose(self):
        report = evaluate([GOAL, ACK, POSE, record("result", 7, status="succeeded")])
        row = report["attempts"][0]
        self.assertEqual(row["outcome"], "succeeded")
        self.assertEqual(row["sampled_path_m"], 3)
        self.assertFalse(row["ends_at_result"])
        self.assertIsNone(row["final_error_m"])
        success = report["summary"]["successful_only"]
        self.assertEqual(success["duration_s"]["n"], 1)
        self.assertEqual(success["sampled_path_m"]["n"], 0)
        self.assertIsNone(success["final_error_m"]["median"])

    def test_explicit_deadline_is_distinct_from_silence(self):
        row = first([GOAL, ACK, POSE])
        self.assertEqual(row["outcome"], "incomplete")
        self.assertIsNone(row["duration_s"])
        self.assertEqual(row["sampled_path_m"], 3)
        for events in ([GOAL], [GOAL, ACK, POSE]):
            timed = first([*events, record("result", 100, status="timed_out")])
            self.assertEqual(timed["outcome"], "timed_out")
            self.assertIsNone(timed["final_error_m"])

    def test_rejection_has_no_invented_zero_length_trip(self):
        report = evaluate([GOAL, record("result", 1, status="rejected")])
        self.assertIsNone(report["attempts"][0]["sampled_path_m"])
        self.assertEqual(report["summary"]["successful_only"]["duration_s"],
                         dict(n=0, median=None, p95=None))
        self.assertIn("No sampled paths", render(report))

    def test_invalid_histories_are_counted_without_metric_credit(self):
        cases = [
            ([ACK, END], "missing_initial_goal"),
            ([GOAL, END], "missing_acceptance"),
            ([GOAL, POSE, ACK, END], "invalid_sequence"),
            ([GOAL, ACK, dict(POSE, t_ns=4), END], "time_reversal"),
            ([GOAL, ACK, dict(POSE, frame="odom"), END], "frame_mismatch"),
            ([GOAL, ACK, END, END], "invalid_sequence"),
            ([GOAL, GOAL, ACK, END], "invalid_sequence"),
            ([GOAL, ACK, record("result", 2, status="rejected")], "rejected_after_acceptance"),
        ]
        for events, issue in cases:
            with self.subTest(issue=issue):
                row = first(events)
                self.assertEqual(row["outcome"], "incomplete")
                self.assertIn(issue, row["issues"])
                self.assertIsNone(row["duration_s"])
                self.assertIsNone(row["sampled_path_m"])
                self.assertIsNone(row["final_error_m"])

    def test_invalid_schema_fails_without_dropping_lines(self):
        for fields in (dict(frame=" "), dict(t_ns=True), dict(t_ns=-1), dict(typo=0),
                       dict(start=[0]), dict(start=[1, float("nan")]), dict(target=[False, 0]),
                       dict(goal_id=""), dict(run_id=None), dict(event="timeout")):
            with self.subTest(fields=fields), self.assertRaisesRegex(ValueError, "line 2"):
                evaluate([GOAL, dict(GOAL, **fields)])
        for records in ([], [record("result", 0, status="incomplete")],
                        [record("result", 0, status="succeeded", position=[0, 0])]):
            with self.assertRaises(ValueError):
                evaluate(records)

    def test_different_maps_are_never_overlaid(self):
        other = [dict(e, run_id="b") for e in [dict(GOAL, map_id="field"), ACK, END]]
        rows = evaluate([GOAL, ACK, END, *other])["attempts"]
        self.assertEqual(len(chart_rows(rows)), 1)


class TestAdapter(unittest.TestCase):
    def test_callback_identity_and_start_frame(self):
        uid = SimpleNamespace(uuid=list(range(16)))
        adapter = Nav2Events("A", uid)
        self.assertEqual(adapter.response(1, SimpleNamespace(goal_id=uid, accepted=False))
                         ["status"], "rejected")
        self.assertEqual(adapter.timeout(5)["status"], "timed_out")
        with self.assertRaisesRegex(ValueError, "UUID"):
            adapter.feedback(2, SimpleNamespace(goal_id=SimpleNamespace(uuid=[0] * 16)))
        goal = SimpleNamespace(pose=SimpleNamespace(header=SimpleNamespace(frame_id="map")))
        with self.assertRaisesRegex(ValueError, "frames"):
            adapter.goal(1, goal, SimpleNamespace(header=SimpleNamespace(frame_id="odom")), "yard")


def cli(*args):
    return subprocess.run([sys.executable, str(ROOT / "nav_bench.py"), *args],
                          text=True, capture_output=True)


class TestCLI(unittest.TestCase):
    def test_compare_goals_requires_svg(self):
        run = cli(EXAMPLE, "--compare-goals")
        self.assertEqual(run.returncode, 2)
        self.assertIn("requires --svg", run.stderr)
        self.assertEqual(run.stdout, "")

    def test_compare_goals_shares_scale_and_keeps_observed_endpoints(self):
        # The first two paths move one metre along different axes. The third is a
        # feedback-only prefix. Requested goals must not be appended to any path.
        events = []
        for index, (name, target, sample) in enumerate([
                ("1.25m", [1.25, 0], [1, 0]), ("2.30m", [0, 2.3], [0, 1]),
                ("4.30m", [4.3, 0], [2, 1])]):
            goal = dict(GOAL, target=target, start=[.01 if index == 2 else 0, 0])
            rows = [goal, ACK, dict(POSE, position=sample)]
            if index != 2:
                rows.append(record("result", 3_000_000_000, status="succeeded"))
            events.extend(dict(e, run_id=name, goal_id=f"{index:032x}") for e in rows)
        with TemporaryDirectory() as folder:
            path = Path(folder) / "events.jsonl"
            chart = path.with_suffix(".svg")
            path.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
            run = cli(path, "--compare-goals", "--svg", chart, "--require-success")
            self.assertEqual(run.returncode, 1, run.stderr)
            self.assertEqual(json.loads(run.stdout), evaluate(events))
            tree = ElementTree.parse(chart)
            paths = tree.findall(".//{*}polyline")
            self.assertEqual(len(paths), 3)
            self.assertEqual(len({p.get("stroke") for p in paths}), 3)
            points = [[tuple(map(float, p.split(","))) for p in line.get("points").split()]
                      for line in paths]
            self.assertEqual([len(path) for path in points], [2, 2, 2])
            dx = points[0][1][0] - points[0][0][0]
            dy = points[1][0][1] - points[1][1][1]
            self.assertGreater(dx, 0)
            self.assertAlmostEqual(dx, dy, delta=.02)
            self.assertAlmostEqual(points[2][0][0] - points[0][0][0], dx * .01, delta=.02)
            labels = [node.text for node in tree.findall(".//{*}text")]
            for expected in ("1.25m", "2.30m", "4.30m", "incomplete", "2 of 3 succeeded", "—"):
                self.assertIn(expected, labels)

    def test_compare_goals_does_not_draw_rejected_or_missing_attempts(self):
        report = evaluate(read_events(EXAMPLE))
        svg = ElementTree.fromstring(render(report, compare_goals=True))
        self.assertEqual(len(svg.findall(".//{*}polyline")), 5)
        self.assertIn("rejected", list(svg.itertext()))
        self.assertIn("incomplete", list(svg.itertext()))

    def test_compare_goals_rejects_mixed_maps_or_frames_before_writing(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "mixed.jsonl"
            chart = path.with_suffix(".svg")
            for field in ("map_id", "frame"):
                events = [GOAL, dict(GOAL, goal_id="other", **{field: "other"})]
                path.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
                run = cli(path, "--svg", chart, "--compare-goals")
                self.assertEqual(run.returncode, 2)
                self.assertIn("one map_id and frame", run.stderr)
                self.assertFalse(chart.exists())
                self.assertEqual(run.stdout, "")

    def test_overflowing_plot_span_has_no_partial_output(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "wide.jsonl"
            out = path.with_suffix(".svg")
            events = [dict(GOAL, start=[-1e308, 0], target=[1e308, 0]), ACK,
                      dict(POSE, position=[-1e308, 0])]
            path.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
            result = cli(path, "--svg", out)
            self.assertEqual(result.returncode, 2)
            self.assertIn("coordinate span", result.stderr)
            self.assertFalse(out.exists())

    def test_default_report_and_optional_gate(self):
        run = cli(EXAMPLE)
        self.assertEqual(run.returncode, 0, run.stderr)
        gated = cli(EXAMPLE, "--require-success")
        self.assertEqual(gated.returncode, 1, gated.stderr)
        self.assertEqual(run.stdout, gated.stdout)
        self.assertEqual(json.loads(run.stdout), evaluate(read_events(EXAMPLE)))

    def test_bad_input_produces_no_metrics(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "bad.jsonl"
            for record_text in ['{"event":"goal","event":"accepted"}', "", "not JSON", "[]"]:
                path.write_text(json.dumps(GOAL) + "\n" + record_text + "\n", encoding="utf-8")
                run = cli(path)
                self.assertEqual(run.returncode, 2)
                self.assertIn("line 2", run.stderr)
                self.assertEqual(run.stdout, "")

    def test_figure_is_reproducible_and_existing_files_survive(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "chart.svg"
            run = cli(EXAMPLE, "--svg", path)
            self.assertEqual(run.returncode, 0, run.stderr)
            ElementTree.parse(path)
            self.assertEqual(cli(EXAMPLE, "--svg", path).returncode, 2)
            self.assertEqual(path.read_text(encoding="utf-8"),
                             EXAMPLE.with_suffix(".svg").read_text(encoding="utf-8"))

    def test_svg_encodes_identifiers_as_text(self):
        events = [dict(e, run_id="<a&b>") for e in (GOAL, ACK, END)]
        svg = render(evaluate(events))
        ElementTree.fromstring(svg)
        self.assertIn("&lt;a&amp;b&gt;", svg)
