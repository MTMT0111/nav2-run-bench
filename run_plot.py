"""Produce a deterministic trace comparison and a row for every attempt."""

from math import ceil, floor, isfinite, log10
from xml.sax.saxutils import escape

INK, MUTED = "#12334a", "#4b6475"
GREEN, ORANGE = "#006f66", "#b43e18"


def chart_rows(rows):
    """Compare one trace with a contrasting outcome on the same map and task."""
    eligible = [r for r in rows if len(r["trace"]) >= 2]
    if not eligible:
        return []
    first = next((r for r in eligible if r["outcome"] == "succeeded"), eligible[0])
    same = [r for r in eligible if r is not first and all(
        r[k] == first[k] for k in ("map_id", "frame", "start", "target"))]
    different = [r for r in same if r["outcome"] != first["outcome"]]
    return [first] + (different or same)[:1]


def compact(value, length):
    return value if len(value) <= length else value[:length - 1] + "…"


def number(value):
    if value is None:
        return "—"
    if 0 < value < .005:
        return "<0.01"
    if value >= 1e4:
        return f"{value:.1e}"
    return f"{value:.2f}"


def render(report):
    rows, summary = report["attempts"], report["summary"]
    selected = chart_rows(rows)
    height = max(604, 289 + 45 * len(rows))
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="{height}" '
        f'viewBox="0 0 1200 {height}" font-family="Arial, sans-serif">',
        '<title>Navigation outcomes and sampled positions by run and goal</title>',
        '<rect width="1200" height="100%" fill="#f4f8fa"/>',
        '<rect x="20" y="20" width="564" height="564" rx="16" fill="#12334a"/>',
    ]

    def text(x, y, content, size=18, color=INK, weight=400, anchor="start"):
        out.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
                   f'font-weight="{weight}" text-anchor="{anchor}">{escape(str(content))}</text>')

    def circle(x, y, r, color, fill=INK, width=2.5):
        out.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{r}" fill="{fill}" '
                   f'stroke="{color}" stroke-width="{width}"/>')

    text(48, 64, "SAMPLED POSITIONS   /   METRES", 16, "#78e6ce", 700)
    if selected:
        label = f'{selected[0]["map_id"]}   ·   {selected[0]["frame"]}'
        text(48, 102, compact(label, 32), 26, "#ffffff", 700)
        points = [p for r in selected for p in r["trace"]] + [selected[0]["target"]]
        xs, ys = zip(*points)
        span_x, span_y = max(xs) - min(xs), max(ys) - min(ys)
        if not isfinite(span_x) or not isfinite(span_y):
            raise ValueError("coordinate span exceeds plotting range")
        scale = 1 / max(span_x / 422, span_y / 260, 0.000001)
        mx, my = min(xs) + span_x / 2, min(ys) + span_y / 2

        def project(p):
            return 320 + (p[0] - mx) * scale, 287 - (p[1] - my) * scale

        # Isotropic scaling, plus shared 1/2/5 grid steps chosen from the span.
        base = 10 ** floor(log10(67 / scale))
        step = next(base * k for k in (1, 2, 5, 10) if base * k * scale >= 66.99)
        for center, half, axis in ((mx, 234, "x"), (my, 158, "y")):
            index = ceil((center - half / scale) / step)
            for i in range(index, index + 9):
                value = i * step
                offset = (value - center) * scale
                if abs(offset) > half + .01:
                    continue
                label = f"{value:.4g}"
                if axis == "x":
                    pixel = 320 + offset
                    path = f"M{pixel:.2f} 129V445"
                    text(f"{pixel:.2f}", 469, label, 15, "#bcd4e0", anchor="middle")
                else:
                    pixel = 287 - offset
                    path = f"M86 {pixel:.2f}H554"
                    text(73, f"{pixel + 5:.2f}", label, 15, "#bcd4e0", anchor="end")
                out.append(f'<path d="{path}" stroke="#32546a"/>')

        for i, row in enumerate(selected):
            color = ("#61e1c2", "#ffa36b")[i]
            pts = [project(p) for p in row["trace"]]
            path = " ".join(f"{x:.2f},{y:.2f}" for x, y in pts)
            out.append(f'<polyline points="{path}" fill="none" stroke="{color}" '
                       'stroke-linecap="round" stroke-linejoin="round" stroke-width="5"/>')
            for x, y in pts[1:-1]:
                circle(x, y, 4, color)
            x, y = pts[-1]
            circle(x, y, 7, color, color)
            key = f'{row["run_id"]} / {row["goal_id"]}'
            text(48 + i * 265, 522, compact(key, 18), 21, color, 700)
            text(48 + i * 265, 553, row["outcome"].replace("_", " "), 18, "#ffffff")
        circle(*project(selected[0]["start"]), 6, "#ffffff", "#ffffff")
        circle(*project(selected[0]["target"]), 15, "#ffffff", "none")
        circle(402, 59, 4, "#ffffff", "#ffffff")
        text(415, 64, "Start", 16, "#ffffff")
        circle(488, 59, 7, "#ffffff")
        text(502, 64, "Goal", 16, "#ffffff")
    else:
        text(302, 296, "No sampled paths", 25, "#ffffff", 700, "middle")

    successes = summary["counts"]["succeeded"]
    text(618, 63, "OUTCOMES   /   ALL ATTEMPTS", 16, GREEN, 700)
    text(618, 112, f'{successes:,} of {len(rows):,} succeeded', 37, INK, 700)
    for x, name in ((618, "Run / goal"), (760, "Outcome"), (967, "Time · s"),
                    (1070, "Path · m"), (1168, "Error · m")):
        text(x, 161, name, 16, MUTED, 700, "end" if x > 800 else "start")
    for index, row in enumerate(rows):
        y = 198 + 45 * index
        out.append(f'<path d="M618 {y - 27}H1168" stroke="#c8d8df"/>')
        name = f'{row["run_id"]} / {row["goal_id"]}'
        text(618, y, compact(name, 13), 17, INK, 700)
        state = row["outcome"]
        color = GREEN if state == "succeeded" else ORANGE if state == "aborted" else MUTED
        text(760, y, state.replace("_", " "), 17, color, 700)
        sampled = number(row["sampled_path_m"])
        if row["sampled_path_m"] is not None and not row["ends_at_result"]:
            sampled += "*"
        for x, value in ((967, number(row["duration_s"])), (1070, sampled),
                         (1168, number(row["final_error_m"]))):
            text(x, y, value, 17, INK, anchor="end")

    y = 171 + 45 * len(rows)
    median = summary["successful_only"]["duration_s"]["median"]
    out.append(f'<path d="M618 {y}H1168" stroke="#c8d8df"/>')
    text(618, y + 32, "Median time on success", 18, INK, 700)
    text(1168, y + 32, f"{number(median)} s" if median is not None else "—",
         20, GREEN, 700, "end")
    text(618, y + 73, "—   unavailable      *   path through last feedback only", 16, MUTED)
    out.append("</svg>")
    return "\n".join(out) + "\n"
