"""Animate the four 6x9 field maps from a MAGX capture CSV."""

import argparse
import csv
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation, PillowWriter
from matplotlib.ticker import MaxNLocator
import numpy as np

ROWS, COLS = 6, 9
FIELDS = ("x_raw", "y_raw", "z_raw")
UNIT = r"$\mu$T"
UT_PER_COUNT = 100 / 1000  # QMC6309, +/-32 G: 100 uT/G, 1000 counts/G.


def read_capture(path):
    with path.open(newline="", encoding="utf-8-sig") as source:
        return read_capture_stream(source)


def read_capture_stream(source):
    frames = {}
    times = {}
    refs = {}
    records = csv.DictReader(source)
    required = {"frame", "elapsed_us", "row", "col", "ref", "state", *FIELDS}
    if not required <= set(records.fieldnames or ()):
        raise ValueError("input must be a MAGX capture CSV")
    for record in records:
        frame, elapsed_us, row, col = (int(record[k]) for k in ("frame", "elapsed_us", "row", "col"))
        if not (0 <= row < ROWS and 0 <= col < COLS):
            raise ValueError(f"sensor outside the 6x9 matrix: row={row}, col={col}")
        if frame not in frames:
            frames[frame] = np.full((ROWS, COLS, 3), np.nan)
        times[frame] = min(times.get(frame, elapsed_us), elapsed_us)
        refs[row, col] = record["ref"]
        if record["state"] == "ok":
            frames[frame][row, col] = [int(record[k]) * UT_PER_COUNT for k in FIELDS]
    if not frames:
        raise ValueError("capture has no frames")
    numbers = sorted(frames)
    seconds = np.array([times[frame] for frame in numbers]) * 1e-6
    if (np.diff(seconds) < 0).any():
        raise ValueError("frame timestamps are out of order")
    return numbers, seconds, np.array([frames[frame] for frame in numbers]), refs


def limits(values, is_delta, is_magnitude):
    low, high = float(np.nanmin(values)), float(np.nanmax(values))
    if is_delta:
        extent = max(0.1, math.ceil(max(abs(low), abs(high)) * 10) / 10)
        return (0 if is_magnitude else -extent), extent
    low, high = 5 * math.floor(low / 5), 5 * math.ceil(high / 5)
    return low, max(high, low + 5)


def subtract_baseline(field, refs, baseline, baseline_refs):
    if any(baseline_refs.get(pos) != ref for pos, ref in refs.items()):
        raise ValueError("baseline sensor positions do not match the capture")
    offsets = np.ma.median(np.ma.masked_invalid(baseline), axis=0).filled(np.nan)
    return field - offsets


def smooth_frames(field, window):
    if window == 1:
        return field
    radius = min(window // 2, len(field) - 1)
    index = np.arange(len(field))
    left = np.maximum(index - radius, 0)
    right = np.minimum(index + radius + 1, len(field))
    valid = np.isfinite(field)

    def window_sum(values):
        prefix = np.pad(values.cumsum(axis=0), ((1, 0), (0, 0), (0, 0), (0, 0)))
        return prefix[right] - prefix[left]

    total = window_sum(np.where(valid, field, 0.0))
    count = window_sum(valid)
    return np.divide(total, count, out=np.full_like(field, np.nan), where=valid)


def animate(numbers, seconds, field, refs, output, fps, delta, caption):
    if not np.isfinite(field).any():
        raise ValueError("no valid magnetic readings to plot")
    maps = (*np.moveaxis(field, -1, 0), np.linalg.norm(field, axis=-1))
    names = [r"$B_x$", r"$B_y$", r"$B_z$", r"$|\mathbf{B}|$"]
    if delta:
        names = [r"$\Delta B_x$", r"$\Delta B_y$", r"$\Delta B_z$", r"$|\Delta\mathbf{B}|$"]
    fig, axes = plt.subplots(2, 2, figsize=(9, 6.3), layout="constrained")
    title = fig.suptitle("", fontsize=13, fontweight="medium")
    fig.supxlabel("Column  |  one tile per sensor  |  one fixed scale per panel", fontsize=9)
    fig.supylabel("Row", fontsize=9)
    images = []
    for i, (ax, values, name) in enumerate(zip(axes.flat, maps, names)):
        diverging = delta and i < 3
        cmap = plt.get_cmap("RdBu_r" if diverging else "viridis").with_extremes(bad="#e3e5e8")
        low, high = limits(values, delta, i == 3)
        image = ax.imshow(values[0], origin="upper", interpolation="nearest", cmap=cmap,
                          vmin=low, vmax=high)
        images.append(image)
        bar = fig.colorbar(image, ax=ax, shrink=0.85, pad=0.025)
        bar.set_label(UNIT, fontsize=9)
        bar.locator = MaxNLocator(nbins=5)
        bar.update_ticks()
        bar.ax.tick_params(labelsize=8)
        ax.set(title=name, xticks=range(COLS), yticks=range(ROWS))
        ax.tick_params(axis="both", which="both", length=0, labelsize=8)
        ax.set_xticks(np.arange(COLS + 1) - 0.5, minor=True)
        ax.set_yticks(np.arange(ROWS + 1) - 0.5, minor=True)
        ax.grid(which="minor", color="white", linewidth=0.6, alpha=0.4)
        for (row, col), ref in refs.items():
            ax.text(col, row, ref, ha="center", va="center", fontsize=6, color="#111820",
                    bbox=dict(facecolor="white", edgecolor="none", alpha=0.62, pad=0.6))

    duration = seconds[-1] - seconds[0]
    grid = np.linspace(seconds[0], seconds[-1], max(1, round(duration * fps)))
    indices = np.searchsorted(seconds, grid, side="right") - 1

    def update(frame):
        title.set_text(f"MAGX magnetic field  |  {caption}\n"
                       f"t = {seconds[frame]:05.2f} s  |  frame {numbers[frame]} / {numbers[-1]}")
        for image, values in zip(images, maps):
            image.set_data(values[frame])

    try:
        animation = FuncAnimation(fig, update, frames=indices, cache_frame_data=False)
        animation.save(output, writer=PillowWriter(fps=fps), dpi=100)
    finally:
        plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help="CSV from mag_capture_to_csv.py")
    parser.add_argument("--output", type=Path, help="GIF output (default: next to the CSV)")
    parser.add_argument("--fps", type=int, default=10, help="GIF playback frame rate (default: 10)")
    reference = parser.add_mutually_exclusive_group()
    reference.add_argument("--delta", action="store_true", help="subtract the first frame per axis and sensor")
    reference.add_argument("--baseline", type=Path, help="subtract per-sensor XYZ medians from a stationary CSV")
    parser.add_argument("--smooth", type=int, default=1, metavar="FRAMES",
                        help="centered moving average over an odd number of frames (default: 1, off)")
    args = parser.parse_args()
    if args.fps <= 0:
        parser.error("--fps must be positive")
    if args.smooth < 1 or args.smooth % 2 == 0:
        parser.error("--smooth must be a positive odd number")
    suffix = "_baseline.gif" if args.baseline else "_delta.gif" if args.delta else "_field.gif"
    output = args.output or args.capture.with_name(args.capture.stem + suffix)
    try:
        numbers, seconds, field, refs = read_capture(args.capture)
        caption = "Nominal field (uncalibrated)"
        if args.baseline:
            _, _, baseline, baseline_refs = read_capture(args.baseline)
            field = subtract_baseline(field, refs, baseline, baseline_refs)
            caption = f"Change from stationary baseline ({args.baseline.stem})"
        elif args.delta:
            field = field - field[0]
            caption = "Change from first frame"
        field = smooth_frames(field, args.smooth)
        if args.smooth > 1:
            caption += f" | {args.smooth}-frame mean"
        animate(numbers, seconds, field, refs, output, args.fps,
                bool(args.baseline or args.delta), caption)
    except (KeyError, OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    print(output)


if __name__ == "__main__":
    main()
