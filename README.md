# Nav2 Run Bench

[![Navigation reports](https://github.com/MTMT0111/nav2-run-bench/actions/workflows/check.yml/badge.svg)](https://github.com/MTMT0111/nav2-run-bench/actions/workflows/check.yml) · [中文指南](README.zh-CN.md) · [Example events](examples/synthetic.jsonl) · [Humble adapter](nav2_events.py)

**How many attempts reached a recorded success?** This offline evaluator groups navigation events by run and goal. Rejections, cancellations, explicit timeouts, aborts and missing results all stay in the denominator.

![Two sampled paths on a synthetic map. Attempt A succeeded, B aborted. Two of seven attempts succeeded.](examples/synthetic.svg)

These seven attempts are hand-written examples. A and G take 12 and 15 seconds, giving a successful median of **13.5 s**. E has feedback but no end pose. F has only a goal. The chart compares A with B on the same task. No robot or simulator produced these numbers.

## Try the example

Run from the repository root with Python 3.10+ and the standard library.

```bash
python3 nav_bench.py examples/synthetic.jsonl --svg report.svg
python3 -m unittest discover -s tests -v
```

JSON goes to stdout. Use a fresh SVG filename. A valid report exits 0. Add `--require-success` to exit 1 if any attempt falls short. Input or output errors exit 2.

## Log an attempt

Write one JSON object per line in observed order. Give each attempt a unique `(run_id, goal_id)` pair. Use the same nondecreasing integer nanosecond clock within an attempt. Interleaved attempts are supported.

```jsonl
{"run_id":"A","goal_id":"dock","t_ns":0,"event":"goal","map_id":"yard","frame":"map","start":[0,0],"target":[3,4]}
{"run_id":"A","goal_id":"dock","t_ns":100000000,"event":"accepted"}
{"run_id":"A","goal_id":"dock","t_ns":5000000000,"event":"pose","frame":"map","position":[3,0]}
{"run_id":"A","goal_id":"dock","t_ns":11000000000,"event":"result","status":"succeeded","frame":"map","position":[3,4]}
```

| Event | What to record |
| --- | --- |
| `goal` | Map ID, frame, measured start and requested target in planar metres |
| `accepted` | Acceptance by the server before motion or a terminal action status |
| `pose` | Optional samples in the goal frame |
| `result` | One of `succeeded`, `aborted`, `canceled`, `rejected`, `timed_out`. Include `frame` and `position` together only for a measured terminal pose after acceptance. |

Rejection skips acceptance. A client deadline can expire before or after acceptance. A missing result stays `incomplete`. Out-of-order times, conflicting events and mixed frames also produce `incomplete` with reasons. Check `source_lines` against the original file, including for orphan results. A completely absent attempt cannot be counted.

## Read the metrics

- **Outcome** comes from the recorded lifecycle, independent of distance. Time spans dispatch to result.
- **Sampled path** sums distances between recorded positions, starting with the measured start. Sparse samples can miss turns. An asterisk marks a prefix ending at feedback. The plot overlays up to two traces with matching map, frame, start and target.
- **Final error** uses only an explicit terminal measurement. Missing metrics are `null`. Successful-only summaries give a separate sample count, median and nearest-rank p95 for each metric. Path summaries require a terminal measurement.

## Connect an existing ROS 2 Humble client

[Nav2Events](nav2_events.py) converts [NavigateToPose](https://github.com/ros-navigation/navigation2/blob/humble/nav2_msgs/action/NavigateToPose.action) messages into event dictionaries. Bind one adapter to each UUID passed to `send_goal_async`. Write the returned dictionaries to JSONL in callback order. Use one client clock for all timestamps.

| Client event | Call |
| --- | --- |
| Dispatch | `log = Nav2Events(run_id, goal_uuid)` then `log.goal(t_ns, request, start_pose, map_id)` |
| Goal handle ready | `log.response(t_ns, handle)` |
| Feedback | `log.feedback(t_ns, feedback_message)` |
| Terminal result wrapper | `log.result(t_ns, future.result(), final_pose=None)` |
| Explicit deadline | `log.timeout(t_ns)` |

The Humble action result lacks a final pose. Supply a separately measured `PoseStamped` when available. Record a single terminal event per attempt. Timeout logging does not cancel a goal. The adapter sends no commands.

With ROS 2 Humble and `ros-humble-nav2-msgs` installed, run the [synthetic message check](tests/ros_nav2_smoke.py).

```bash
source /opt/ros/humble/setup.bash
PYTHONPATH="$PWD:$PYTHONPATH" python3 tests/ros_nav2_smoke.py
```

The check serializes generated action messages. Gazebo and hardware trials remain open.
