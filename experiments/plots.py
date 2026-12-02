"""Dependency-free SVG plots for the report."""

import argparse
import csv
import statistics as stats
from collections import defaultdict
from pathlib import Path

from common import REPO_ROOT

TIERS = ("easy", "medium", "hard")


def read_rows(path):
    with Path(path).open(encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def bar_chart(title, groups, path, colors=("#2563eb", "#dc2626")):
    width, height = 760, 420
    left, right, top, bottom = 70, 30, 60, 80
    plot_width = width - left - right
    plot_height = height - top - bottom
    maximum = max(value for series in groups.values() for value in series) or 1.0
    bar_group_width = plot_width / max(1, len(groups))
    bar_width = bar_group_width * 0.32
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">',
             f'<rect width="{width}" height="{height}" fill="white"/>',
             f'<text x="{width/2}" y="30" text-anchor="middle" font-family="sans-serif" '
             f'font-size="20" font-weight="bold">{title}</text>']
    for tick in range(6):
        value = maximum * tick / 5
        y = top + plot_height - plot_height * tick / 5
        parts.append(f'<line x1="{left}" y1="{y:.1f}" x2="{width-right}" y2="{y:.1f}" '
                     f'stroke="#e5e7eb"/>')
        parts.append(f'<text x="{left-8}" y="{y+4:.1f}" text-anchor="end" '
                     f'font-family="sans-serif" font-size="11">{value:.1f}</text>')
    labels = list(groups)
    for group_index, label in enumerate(labels):
        group_x = left + group_index * bar_group_width + bar_group_width * 0.12
        for series_index, value in enumerate(groups[label]):
            bar_height = plot_height * value / maximum
            x = group_x + series_index * bar_width * 1.15
            y = top + plot_height - bar_height
            parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_width:.1f}" '
                         f'height="{bar_height:.1f}" fill="{colors[series_index]}"/>')
            parts.append(f'<text x="{x+bar_width/2:.1f}" y="{y-5:.1f}" text-anchor="middle" '
                         f'font-family="sans-serif" font-size="10">{value:.1f}</text>')
        center = left + group_index * bar_group_width + bar_group_width / 2
        parts.append(f'<text x="{center:.1f}" y="{top+plot_height+22}" text-anchor="middle" '
                     f'font-family="sans-serif" font-size="13">{label}</text>')
    legend_y = height - 28
    parts.append(f'<rect x="{left}" y="{legend_y-11}" width="14" height="14" fill="{colors[0]}"/>')
    parts.append(f'<text x="{left+20}" y="{legend_y}" font-family="sans-serif" '
                 f'font-size="12">ours</text>')
    parts.append(f'<rect x="{left+100}" y="{legend_y-11}" width="14" height="14" fill="{colors[1]}"/>')
    parts.append(f'<text x="{left+120}" y="{legend_y}" font-family="sans-serif" '
                 f'font-size="12">greedy baseline</text>')
    parts.append("</svg>")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(parts), encoding="utf-8")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", default=str(REPO_ROOT / "out" / "results.csv"))
    parser.add_argument("--baseline", default=str(REPO_ROOT / "out" / "baseline_explicit.csv"))
    parser.add_argument("--output-dir", default=str(REPO_ROOT / "out" / "plots"))
    args = parser.parse_args(argv)
    output = Path(args.output_dir)

    ours = read_rows(args.results)
    baseline = {row["case_id"]: row for row in read_rows(args.baseline)}
    groups = {}
    for tier in TIERS:
        ours_group = [row for row in ours if row["difficulty"] == tier]
        baseline_group = [baseline[row["case_id"]] for row in ours_group if row["case_id"] in baseline]
        groups[tier] = [stats.mean(float(row["distance_km"]) for row in ours_group),
                        stats.mean(float(row["distance_km"]) for row in baseline_group)]
    bar_chart("Mean distance by tier (explicit edge_ids)", groups,
              output / "distance_by_tier.svg")

    groups = {}
    for tier in TIERS:
        ours_group = [row for row in ours if row["difficulty"] == tier]
        baseline_group = [baseline[row["case_id"]] for row in ours_group if row["case_id"] in baseline]
        groups[tier] = [stats.mean(float(row["makespan_minutes"]) for row in ours_group),
                        stats.mean(float(row["makespan_minutes"]) for row in baseline_group)]
    bar_chart("Mean makespan by tier (explicit edge_ids)", groups,
              output / "makespan_by_tier.svg")

    ablation_path = REPO_ROOT / "out" / "ablation.csv"
    if ablation_path.exists():
        rows = read_rows(ablation_path)
        grouped = defaultdict(list)
        for row in rows:
            if row["distance_km"] and row["complete"] == "True":
                grouped[row["method"]].append(float(row["distance_km"]))
        methods = ["A0e_explicit_fastest", "A1_explicit_shortest", "A2_insertion",
                   "A3_sa_tier1", "A4_sa_dynamic"]
        groups = {}
        for method in methods:
            if grouped.get(method):
                groups[method] = [stats.mean(grouped[method]), 0.0]
        if groups:
            bar_chart("Ablation: mean distance (all sampled tiers)", groups,
                      output / "ablation.svg", colors=("#2563eb", "#ffffff"))
    print(f"plots -> {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
