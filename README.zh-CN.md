# Nav2 导航评测

[English](README.md) · [仿真记录与版本](examples/gazebo-runs.json) · [测试](tests/test_gazebo.py)

**Nav2 报告成功时，机器人离目标还差多远？** 在 Gazebo 的九柱地图上，TurtleBot3 Burger 对三个目标分别跑了两种到点容差，每种组合重复两次。12 次动作都成功。收紧容差后，六组配对中的终点误差都下降了，每次多用 1.9 至 2.6 秒仿真时间。

## 首批结果

![10 厘米容差下的三次导航，圆环为目标，实心点为观测终点](examples/gazebo.svg)

| 离线网格预算 | [10 厘米容差](examples/gazebo.jsonl) · 用时 / 误差 | [3 厘米容差](examples/gazebo-3cm.jsonl) · 用时 / 误差 |
| --- | ---: | ---: |
| 1.25 米 | 9.9 秒 / 7.73 厘米 | 11.8 秒 / 1.72 厘米 |
| 2.30 米 | 15.8 秒 / 7.78 厘米 | 18.1 秒 / 2.58 厘米 |
| 4.30 米 | 21.0 秒 / 9.19 厘米 | 23.3 秒 / 2.27 厘米 |

预算用于在网格上选点，实际路线由 Nav2 规划。每 0.1 秒采样一次转换到地图坐标的仿真里程计，动作返回时取最近一次观测。终点观测与客户端时钟的时间戳最大相差 92 毫秒。

[收紧容差后的轨迹图](examples/gazebo-3cm.svg) · [地图和实验方法](https://github.com/MTMT0111/ros2-turtlebot3-autonomous-robot/blob/main/PORTFOLIO.md) · [第一组日志](https://github.com/MTMT0111/ros2-turtlebot3-autonomous-robot/actions/runs/52521223461) · [第二组日志](https://github.com/MTMT0111/ros2-turtlebot3-autonomous-robot/actions/runs/52522224902)

## 主分支复跑

| 离线网格预算 | [10 厘米容差](examples/repeat-10cm.jsonl) · 用时 / 误差 | [3 厘米容差](examples/repeat-3cm.jsonl) · 用时 / 误差 |
| --- | ---: | ---: |
| 1.25 米 | 9.9 秒 / 7.69 厘米 | 11.9 秒 / 1.55 厘米 |
| 2.30 米 | 15.7 秒 / 8.31 厘米 | 18.3 秒 / 2.61 厘米 |
| 4.30 米 | 21.3 秒 / 9.37 厘米 | 23.4 秒 / 2.26 厘米 |

[10 厘米复跑](https://github.com/MTMT0111/ros2-turtlebot3-autonomous-robot/actions/runs/52543171527)和[3 厘米复跑](https://github.com/MTMT0111/ros2-turtlebot3-autonomous-robot/actions/runs/52543179328)的六个终点都落在与首批对应的网格内。每种组合只有两次观测，不能推断整体成功率，也没有评估定位漂移或实车表现。

## 本地复现

在仓库根目录使用 Python 3.10 以上版本，无需安装 ROS。Windows 下可用 `python` 替换 `python3`。

```bash
python3 nav_bench.py examples/gazebo.jsonl --compare-goals --svg baseline.svg
python3 nav_bench.py examples/gazebo-3cm.jsonl --compare-goals --svg tighter.svg
python3 -m unittest discover -s tests -v
```

终端输出 JSON，图表要使用新文件名。正常生成报告时退出码为 0。加上 `--require-success` 后，只要有一次未成功就返回 1。输入或输出错误返回 2。

## 失败和缺失怎样统计

[七次手写样例](examples/synthetic.jsonl)中，A 和 G 成功，用时分别为 12 秒、15 秒。其余五次分别是执行中止、目标被拒、取消、超时和缺少结果。**成功率按全部七次计算，成功任务的耗时中位数为 13.5 秒。** 这组样例单独用于检查评测逻辑。

![左侧比较相同任务的两条采样轨迹，右侧列出七次尝试](examples/synthetic.svg)

## 对比多个目标

```bash
python3 nav_bench.py events.jsonl --compare-goals --svg routes.svg
```

把 `events.jsonl` 换成同一地图、同一坐标系下的记录。图中保留各次实测起点的微小差异，编号圆环标出目标，轨迹只画到最后一次实测位置。没有路径的尝试仍列入表格。`--compare-goals` 必须与 `--svg` 一起使用，JSON 结果保持不变。

## 准备自己的记录

每行写一个 JSON 对象，保留原始顺序。每次尝试使用唯一的 `run_id` 与 `goal_id` 组合。各次尝试可交错写入。同一次尝试的 `t_ns` 使用同一时钟，单位为纳秒，时间不能倒退。

1. 用 `goal` 记录地图编号、坐标系、实测起点和目标坐标。平面位置使用米。
2. 服务器接受目标后写 `accepted`。如果目标直接被拒，写 `result`，状态为 `rejected`。
3. 用 `pose` 记录同一坐标系的反馈位置。收到最终结果后写 `result`，状态可以是 `succeeded`、`aborted` 或 `canceled`。仅在客户端明确判定超时时写 `timed_out`。
4. 有实测终点才在结果中加入 `frame` 与 `position`。缺少结果、时间倒退、坐标系混用或状态冲突均归入 `incomplete`。可用 `source_lines` 找回原始行。

图上的路径长度累加相邻观测点间的直线距离，稀疏采样可能漏掉转弯。星号表示路径只算到最后一次反馈。E 的终点误差留空，F 只记录了出发请求。成功任务汇总按指标单列有效样本数、耗时或距离的中位数及第 95 百分位，路径汇总要求有实测终点。

接入 ROS 2 Humble 时，可在现有客户端中使用[消息转换器](nav2_events.py)。每个目标绑定一个 UUID，按[回调示例](README.md#connect-an-existing-ros-2-humble-client)记录事件。转换器不发送导航命令，记下超时也不会取消正在执行的目标。
