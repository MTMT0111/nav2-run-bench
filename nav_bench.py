"""Evaluate navigation attempts from ordered JSON Lines without a ROS installation."""

import argparse
from collections import Counter, defaultdict
from itertools import pairwise
import json
from math import dist, fsum, isfinite
from pathlib import Path
from statistics import median


OUTCOMES = ("succeeded", "rejected", "canceled", "timed_out", "aborted", "incomplete")
COMMON = {"run_id", "goal_id", "t_ns", "event"}
FIELDS = {
    "goal": {"map_id", "frame", "start", "target"},
    "accepted": set(),
    "pose": {"position", "frame"},
    "result": {"status"},
}


def validate(event: dict, line: int) -> None:
    """Reject ambiguous identifiers, invalid coordinates and unknown fields."""
    if not isinstance(event, dict) or event.get("event") not in tuple(FIELDS):
        raise ValueError(f"line {line}: expected goal, accepted, pose or result")
    kind = event["event"]
    expected = COMMON | FIELDS[kind]
    if kind == "result" and ("position" in event or "frame" in event):
        expected.update(("position", "frame"))
    if set(event) != expected:
        raise ValueError(f"line {line}: missing or unexpected fields {sorted(expected ^ set(event))}")
    for field in ("run_id", "goal_id", "frame", "map_id"):
        if field in event:
            value = event[field]
            if not isinstance(value, str) or not value.strip() or not value.isprintable():
                raise ValueError(f"line {line}: expected a printable {field}")
    if type(event["t_ns"]) is not int or not 0 <= event["t_ns"] < 2**63:
        raise ValueError(f"line {line}: expected non-negative int64 t_ns")
    for field in ("start", "target", "position"):
        if field in event:
            point = event[field]
            if (not isinstance(point, list) or len(point) != 2 or
                    any(type(x) not in (int, float) or not isfinite(x) for x in point)):
                raise ValueError(f"line {line}: expected finite [x,y] for {field}")
    if kind == "result" and event["status"] not in OUTCOMES[:-1]:
        raise ValueError(f"line {line}: unknown result status")


def attempt(records: list[tuple[int, dict]]) -> dict:
    """Audit one action lifecycle in observed order, never repairing it by sorting."""
    events = [event for _, event in records]
    first, last = events[0], events[-1]
    kinds = [event["event"] for event in events]
    goal = first if kinds[0] == "goal" else {}
    result = last if kinds[-1] == "result" else {}
    status = result.get("status")
    accepted = "accepted" in kinds
    issues = []
    if not goal:
        issues.append("missing_initial_goal")
    if not result:
        issues.append("missing_result")
    if any(a["t_ns"] > b["t_ns"] for a, b in pairwise(events)):
        issues.append("time_reversal")
    if goal and any(e["frame"] != goal["frame"] for e in events if "frame" in e):
        issues.append("frame_mismatch")

    # An attempt may time out while awaiting acceptance. A rejection cannot follow motion.
    expected = ["goal"] if goal else []
    if accepted:
        expected.append("accepted")
    expected.extend(["pose"] * kinds.count("pose"))
    if result:
        expected.append("result")
    if kinds != expected:
        issues.append("invalid_sequence")
    if not accepted and ("pose" in kinds or status in ("succeeded", "aborted", "canceled")):
        issues.append("missing_acceptance")
    if status == "rejected" and accepted:
        issues.append("rejected_after_acceptance")
    if not accepted and "position" in result:
        issues.append("position_without_acceptance")

    # A truncated but otherwise consistent trace still has an observed prefix.
    points = []
    if not issues or issues == ["missing_result"]:
        points = [goal["start"]] + [e["position"] for e in events if "position" in e]
    sampled = fsum(dist(a, b) for a, b in pairwise(points)) if len(points) >= 2 else None
    final = result.get("position") if not issues else None
    error = dist(final, goal["target"]) if final is not None else None
    if any(v is not None and not isfinite(v) for v in (sampled, error)):
        raise ValueError(f"line {records[0][0]}: distance exceeds floating-point range")
    return {
        "run_id": first["run_id"], "goal_id": first["goal_id"],
        "map_id": goal.get("map_id"), "frame": goal.get("frame"),
        "start": goal.get("start"), "target": goal.get("target"),
        "outcome": "incomplete" if issues else status,
        "issues": issues, "source_lines": [line for line, _ in records],
        "duration_s": None if issues else (last["t_ns"] - first["t_ns"]) / 1e9,
        "trace": points, "sampled_path_m": sampled, "ends_at_result": final is not None,
        "final_error_m": error,
    }


def distribution(values: list[float]) -> dict:
    """Report the denominator and nearest-rank upper tail, even on tiny samples."""
    values = sorted(v for v in values if v is not None)
    n = len(values)
    return {
        "n": n,
        "median": median(values) if n else None,
        "p95": values[(95 * n - 1) // 100] if n else None,
    }


def evaluate(events) -> dict:
    """Group even interleaved attempts by both keys. Count every observed key."""
    groups = defaultdict(list)
    for line, event in enumerate(events, 1):
        validate(event, line)
        groups[event["run_id"], event["goal_id"]].append((line, event))
    if not groups:
        raise ValueError("empty event log")
    rows = [attempt(group) for group in groups.values()]
    counts = Counter(row["outcome"] for row in rows)
    successes = [row for row in rows if row["outcome"] == "succeeded"]
    return {
        "summary": {
            "total": len(rows),
            "counts": {key: counts[key] for key in OUTCOMES},
            "success_rate": len(successes) / len(rows),
            "successful_only": {
                "duration_s": distribution([r["duration_s"] for r in successes]),
                "sampled_path_m": distribution([r["sampled_path_m"] for r in successes
                                                if r["ends_at_result"]]),
                "final_error_m": distribution([r["final_error_m"] for r in successes]),
            },
        },
        "attempts": rows,
    }


def unique_fields(items):
    obj = dict(items)
    if len(items) != len(obj):
        raise ValueError("duplicate JSON key")
    return obj


def read_events(path: Path):
    with path.open(encoding="utf-8-sig") as stream:
        for line, record in enumerate(stream, 1):
            try:
                yield json.loads(record, object_pairs_hook=unique_fields)
            except ValueError as exc:
                raise ValueError(f"line {line}: {exc}") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("events", type=Path, help="JSONL event log")
    parser.add_argument("--svg", type=Path, help="create an SVG report at a new path")
    parser.add_argument("--compare-goals", action="store_true",
                        help="plot all targets on a single map and frame (requires --svg)")
    parser.add_argument("--require-success", action="store_true",
                        help="exit 1 after reporting if any attempt did not succeed")
    args = parser.parse_args()
    if args.compare_goals and args.svg is None:
        parser.error("--compare-goals requires --svg")
    try:
        report = evaluate(read_events(args.events))
        output = json.dumps(report, indent=2, allow_nan=False)
        if args.svg:
            from run_plot import render
            svg = render(report, compare_goals=args.compare_goals)
            with args.svg.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(svg)
    except (OSError, ValueError, OverflowError) as exc:
        parser.error(str(exc))
    print(output)
    return int(args.require_success and report["summary"]["success_rate"] < 1)


if __name__ == "__main__":
    raise SystemExit(main())
