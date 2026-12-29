#!/usr/bin/env python3
"""Render the exact study weights and intervals exported by pool_effects.py."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

from render_from_registry import configure_matplotlib, inspect_export, sha256_file


def series(pool):
    level = pool["confidence_level"]
    scale = pool["analysis_scale"]
    if scale not in ("log", "identity", "fisher_z") or not 0 < level < 1:
        raise ValueError("invalid scale or level")
    transform = {"log": math.exp, "identity": float, "fisher_z": math.tanh}[scale]

    def natural(row):
        values = [row[k] for k in ("ci_lower", "estimate", "ci_upper")]
        if any(type(x) not in (float, int) or not math.isfinite(x) for x in values) or not values[0] <= values[1] <= values[2]:
            raise ValueError("invalid estimate or confidence interval")
        lo, est, hi = map(transform, values)
        if scale == "log" and lo <= 0:
            raise ValueError("log interval underflow")
        return {"lower":lo, "estimate":est, "upper":hi}

    rows = []
    for row in pool["study_estimates"]:
        weight = row["random_weight"]
        if type(weight) not in (float, int) or not 0 < weight <= 1:
            raise ValueError("invalid random-effects weight")
        rows.append({"study_id":row["study_id"], "label":str(row["label"]), "weight":weight,
                     "source_anchor":row.get("source_anchor"), **natural(row)})
    if (len(rows) != pool["k"] or len(rows) < 2 or len(set(pool["study_ids"])) != len(rows)
            or sorted(r["study_id"] for r in rows) != sorted(pool["study_ids"])
            or not math.isclose(sum(r["weight"] for r in rows), 1, abs_tol=1e-8)):
        raise ValueError("study IDs, count or weights do not reconcile")
    pooled = natural(pool["random_effects"])
    expected = sum(r["estimate"] * r["random_weight"] for r in pool["study_estimates"])
    if not math.isclose(expected, pool["random_effects"]["estimate"], rel_tol=1e-8, abs_tol=1e-10):
        raise ValueError("weights do not reconstruct the pooled estimate")
    return {"studies": rows, "pooled":pooled, "null":1 if scale == "log" else 0,
            "axis":"log" if scale == "log" else "linear", "measure":pool["effect_measure"],
            "level":level, "analysis_scale":scale}


def draw(source, output_dir, dpi=240):
    pool = json.loads(source.read_text(encoding="utf-8-sig"))
    data = series(pool)
    plt = configure_matplotlib()
    from matplotlib.patches import Polygon
    from matplotlib.ticker import FuncFormatter, MaxNLocator
    from matplotlib.font_manager import fontManager
    from matplotlib.ft2font import FT2Font

    k = len(data["studies"])
    if not 72 <= dpi <= 600 or k > 75:
        raise ValueError("use 72-600 dpi and at most 75 rows per forest panel")
    names = [p["label"] for p in data["studies"]]
    axis_label = data["measure"].replace("_", " ")
    strings = "".join(names)+axis_label
    labels_needed = {ord(c) for c in strings if not c.isspace()}
    font = None
    for name in ("DejaVu Sans", "Microsoft YaHei", "Noto Sans CJK SC", "Source Han Sans SC", "SimHei", "Arial Unicode MS", "PingFang SC"):
        if any(f.name == name and labels_needed <= set(FT2Font(f.fname).get_charmap()) for f in fontManager.ttflist):
            font = name
            break
    if font is None:
        raise ValueError("no installed font covers all study labels; use short IDs or install a suitable local font")
    if any(not s.strip() or "\n" in s for s in names) or len(set(names)) < len(names):
        raise ValueError("choose distinct, single-line study labels")
    plt.rcParams.update({"font.family":font, "svg.hashsalt":"zju-forest", "text.parse_math":False})
    height = 1.65 + 0.34 * (k + 1)
    width = 8.4
    figure = plt.figure(figsize=(width,height), dpi=100, facecolor="white")
    ax = figure.add_axes([.28, .62/height, .365, 1-1.00/height])
    ink, blue, accent = "#142C40", "#356A98", "#006C60"
    if data["axis"] == "log":
        ax.set_xscale("log")
    values = [p[t] for p in data["studies"]+[data["pooled"]] for t in ("lower","upper")] + [data["null"]]
    lo, hi = min(values), max(values)
    if not hi > lo:
        raise ValueError("no visible effect range")
    if data["axis"] == "log":
        margin = (hi / lo)**0.055
        ax.set_xlim(lo / margin, hi * margin)
        ticks = [lo * (hi/lo)**(i/4) for i in range(5)]
        ticks[min(range(len(ticks)), key=lambda i:abs(math.log(ticks[i])))] = 1.0
        ax.set_xticks(ticks)
        ax.minorticks_off()
    else:
        pad = (hi-lo)*.055
        ax.set_xlim(lo-pad, hi+pad)
        ax.xaxis.set_major_locator(MaxNLocator(nbins=5))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda v,_: f"{v:.3g}"))
    ax.spines[["top","right","left"]].set_visible(False)
    ax.spines["bottom"].set_color("#A0AAB7")
    ax.set_yticks([])
    ax.set_ylim(-.72, k+1.3)
    ax.tick_params(axis="x", length=3, colors=ink, labelsize=8)
    ax.set_xlabel(axis_label + (" (log axis)" if data["axis"] == "log" else ""), fontsize=9, labelpad=6)
    ax.axvline(data["null"], color="#9AAAB9", linewidth=1, linestyle=(0,(3,3)), zorder=0)
    ax.axhline(.5, xmin=-.71, xmax=1.87, color="#D5DDE4", clip_on=False, linewidth=.8)
    labels = []
    def text(x, y, label, *, bold=False, right=False, color=ink):
        artist = ax.text(x,y,label,transform=ax.get_yaxis_transform(), va="center",
                         fontsize=8.8, color=color, fontweight="bold" if bold else "normal",
                         ha="right" if right else "left", clip_on=False)
        labels.append(artist)
    text(-.69,k+.92,"Study", bold=True)
    text(1.10,k+.92,"Weight", bold=True)
    text(1.86,k+.92,f"Estimate ({100*data['level']:g}% CI)",right=True,bold=True)
    for i,row in enumerate(data["studies"] + [data["pooled"]]):
        y = k-i
        left, center, right = row["lower"], row["estimate"], row["upper"]
        text(-.69,y,row["label"] if y else "Random effects",bold=not y,color=ink if y else accent)
        text(1.86,y,f"{center:.3g}  [{left:.3g}, {right:.3g}]",right=True,bold=not y,color=ink if y else accent)
        if y:
            text(1.10,y,f"{row['weight']*100:.1f}%")
            ax.hlines(y,left,right,linewidth=1.2,color=blue)
            ax.scatter(center,y,marker="s",s=180*row["weight"],color=blue,zorder=3)
        else:
            ax.add_patch(Polygon([(left,y),(center,.22),(right,y),(center,-.22)],color=accent))
    exports = []
    try:
        figure.canvas.draw()
        bounds = figure.canvas.get_renderer()
        boxes = [label.get_window_extent(bounds) for label in labels]
        if any(box.x0 < 0 or box.x1 > figure.bbox.width or box.y0 < 0 or box.y1 > figure.bbox.height for box in boxes):
            raise ValueError("label outside the figure; shorten label or use a study ID")
        if any(a.overlaps(b) for i,a in enumerate(boxes) for b in boxes[i+1:]) or any(box.overlaps(ax.bbox) for box in boxes):
            raise ValueError("label collision; shorten study labels or use a custom layout")
        ticks = [t.get_window_extent(bounds) for t in ax.get_xticklabels() if t.get_visible()]
        if any(a.overlaps(b) for a,b in zip(ticks, ticks[1:])):
            raise ValueError("axis labels overlap; adjust units or use a custom layout")
        output_dir.mkdir(parents=True, exist_ok=True)
        for fmt, meta in (("png",{}), ("svg",{"Date":None}), ("pdf",{"CreationDate":None})):
            path = output_dir / f"forest.{fmt}"
            figure.savefig(path,dpi=dpi,metadata=meta)
            check = inspect_export(path, fmt, width_mm=width*25.4, height_mm=height*25.4, dpi=dpi)
            exports.append({"path":path.name, "sha256":sha256_file(path), "machine_check":check})
    finally:
        plt.close(figure)
    result = {"schema_version":"1.0","plot":"forest","source_sha256":sha256_file(source),
              "series":data,"model_selection":pool["model_selection"],"warnings":pool["warnings"],
              "individual_interval_method":pool["individual_interval_method"],"font":font,
              "exports":exports,"manual_inspection":"required"}
    (output_dir/"forest-manifest.json").write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pool",type=Path,required=True)
    parser.add_argument("--output-dir",type=Path,required=True)
    parser.add_argument("--dpi",type=int,default=240)
    args = parser.parse_args()
    try:
        if args.pool.resolve() in {(args.output_dir / ("forest"+s)).resolve() for s in ("-manifest.json",".svg",".png",".pdf")}:
            raise ValueError("input conflicts with an export path")
        draw(args.pool, args.output_dir, args.dpi)
        return 0
    except (TypeError, OSError, ValueError, KeyError, ArithmeticError) as exc:
        print(json.dumps({"valid":False,"error":str(exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
