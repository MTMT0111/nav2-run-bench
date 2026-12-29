# Nav2 Run Bench

[![Navigation reports](https://github.com/MTMT0111/nav2-run-bench/actions/workflows/check.yml/badge.svg)](https://github.com/MTMT0111/nav2-run-bench/actions/workflows/check.yml) · [中文指南](README.zh-CN.md) · [Gazebo captures](examples/gazebo-runs.json) · [Humble adapter](nav2_events.py)

**How close did the robot get when Nav2 reported success?** Replay action events and measured positions offline. See each attempt, the route the robot took and the distance from its final measurement to the requested goal.

![Three Gazebo trajectories at 10 cm XY tolerance, with terminal errors between 7.73 and 9.19 cm](examples/gazebo.svg)

A TurtleBot3 Burger drove to three goals at two XY tolerances in Gazebo. All **12 actions** in two batches returned success. At every goal in both batches, tighter tolerance reduced observed endpoint error at a cost of **1.9–2.6 s** of simulation time.

### First batch

| Grid budget | 10 cm · time / error | 3 cm · time / error |
| --- | ---: | ---: |
| 1.25 m | 9.9 s / 7.73 cm | 11.8 s / 1.72 cm |
| 2.30 m | 15.8 s / 7.78 cm | 18.1 s / 2.58 cm |
| 4.30 m | 21.0 s / 9.19 cm | 23.3 s / 2.27 cm |

The budget selects the goal on a four-neighbor grid. Nav2 chooses its own path. Positions come from the latest world-referenced Gazebo odometry, translated into the map frame and sampled at 10 Hz. Simulation clock ticks and the final odometry stamps differ by up to 92 ms.

[10 cm events](examples/gazebo.jsonl) · [3 cm events](examples/gazebo-3cm.jsonl) · [3 cm plot](examples/gazebo-3cm.svg) · [Map and protocol](https://github.com/MTMT0111/ros2-turtlebot3-autonomous-robot/tree/main/experiments/gazebo) · [10 cm run](https://github.com/MTMT0111/ros2-turtlebot3-autonomous-robot/actions/runs/52521223461) · [3 cm run](https://github.com/MTMT0111/ros2-turtlebot3-autonomous-robot/actions/runs/52522224902)

### Repeat on the published workflow

| Grid budget | [10 cm events](examples/repeat-10cm.jsonl) · time / error | [3 cm events](examples/repeat-3cm.jsonl) · time / error |
| --- | ---: | ---: |
| 1.25 m | 9.9 s / 7.69 cm | 11.9 s / 1.55 cm |
| 2.30 m | 15.7 s / 8.31 cm | 18.3 s / 2.61 cm |
| 4.30 m | 21.3 s / 9.37 cm | 23.4 s / 2.26 cm |

The [10 cm repeat](https://github.com/MTMT0111/ros2-turtlebot3-autonomous-robot/actions/runs/52543171527) and [3 cm repeat](https://github.com/MTMT0111/ros2-turtlebot3-autonomous-robot/actions/runs/52543179328) used the same simulated world and parameters as their counterparts. The six endpoint cells matched those from the first batch. Two observations per combination on one static map do not establish a general success rate. Localization drift and hardware performance remain untested.

## Replay locally

Run from the repository root with Python 3.10+ and the standard library.

```bash
python3 nav_bench.py examples/gazebo.jsonl --compare-goals --svg baseline.svg
python3 nav_bench.py examples/gazebo-3cm.jsonl --compare-goals --svg tighter.svg
python3 -m unittest discover -s tests -v
```

JSON goes to stdout. Use a fresh SVG filename. A valid report exits 0. Add `--require-success` to exit 1 if any attempt falls short. Input or output errors exit 2.

## What counts as an attempt?

Rejections, cancellations, explicit timeouts, aborts and missing results all stay in the denominator.

![Two sampled paths on a synthetic map. Attempt A succeeded, B aborted. Two of seven attempts succeeded.](examples/synthetic.svg)

These seven attempts are hand-written examples. A and G take 12 and 15 seconds, giving a successful median of **13.5 s**. E has feedback but no end pose. F has only a goal. The chart compares A with B on the same task. No robot or simulator produced these numbers.

```bash
python3 nav_bench.py examples/synthetic.jsonl --svg report.svg
```

### Compare several targets

```bash
python3 nav_bench.py events.jsonl --compare-goals --svg routes.svg
```

Use your own log from one map and coordinate frame. The plot keeps each measured start, even when starts differ slightly. Numbered rings locate requested targets. Each line ends at the last observed position. Attempts without a path remain in the table. This option requires `--svg` and leaves the JSON unchanged.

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
- **Sampled path** sums distances between recorded positions, starting with the measured start. Sparse samples can miss turns. An asterisk marks a prefix ending at feedback. The default plot overlays up to two traces with matching map, frame, start and target.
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

This check serializes generated action messages. The [Gazebo client](https://github.com/MTMT0111/ros2-turtlebot3-autonomous-robot/blob/main/experiments/gazebo/trial.py) shows how to collect separate odometry samples and action results during a live simulation.
