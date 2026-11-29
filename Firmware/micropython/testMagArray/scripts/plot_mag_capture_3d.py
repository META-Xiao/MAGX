"""Render a 3D vector GIF from a MAGX .bin or .csv capture."""

import argparse
from io import StringIO
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation, PillowWriter
from matplotlib.colors import Normalize
import numpy as np
from scipy.interpolate import RBFInterpolator
from scipy.spatial import Delaunay

from mag_capture_to_csv import convert
from plot_mag_capture import COLS, ROWS, read_capture, read_capture_stream, smooth_frames, subtract_baseline

PITCH_MM = 6.0  # PCB1 layout: U5 at the origin, columns +X and rows -Y.
SUBDIVISIONS = 8


def load_capture(path):
    if path.suffix.lower() == ".csv":
        return read_capture(path)
    if path.suffix.lower() != ".bin":
        raise ValueError("expected a .bin or .csv capture")
    with path.open("rb") as source, StringIO(newline="") as rows:
        target, frames, last_us, counts, tail = convert(source, rows)
        print(f"{path.name}: {frames} frames, {last_us / 1e6:.3f} s / {target / 1e6:g} s; "
              + ", ".join(f"{k}={v}" for k, v in counts.items()), flush=True)
        if tail:
            print(f"Skipped {tail} bytes from an incomplete final frame", file=sys.stderr)
        rows.seek(0)
        return read_capture_stream(rows)


def surface_magnitude(positions, vectors, query, nearest):
    valid = np.isfinite(vectors).all(axis=1)
    samples = positions[valid]
    magnitude = np.full(len(query), np.nan)
    if len(samples) < 3 or np.linalg.matrix_rank(samples - samples[0]) < 2:
        return magnitude

    # Leave holes at invalid sensors, and never extrapolate beyond valid sensors.
    inside = np.ones(len(query), dtype=bool)
    if not valid.all():
        inside = valid[nearest] & (Delaunay(samples).find_simplex(query, tol=1e-9) >= 0)
    fit = RBFInterpolator(samples, vectors[valid], kernel="thin_plate_spline")
    magnitude[inside] = np.linalg.norm(fit(query[inside]), axis=1)
    return magnitude


def animate(numbers, times, field, output, fps, caption, delta):
    times = times - times[0]
    clock = np.arange(max(1, round(times[-1] * fps))) / fps
    indices = np.searchsorted(times, clock, side="right") - 1
    xy = np.meshgrid(np.arange(COLS), -np.arange(ROWS))
    positions = np.column_stack([coord.ravel() for coord in xy])
    dense_x = np.linspace(0, COLS - 1, (COLS - 1) * SUBDIVISIONS + 1)
    dense_y = np.linspace(0, 1 - ROWS, (ROWS - 1) * SUBDIVISIONS + 1)
    xx, yy = np.meshgrid(dense_x * PITCH_MM, dense_y * PITCH_MM)
    mids = [(axis[:-1] + axis[1:]) / 2 for axis in (dense_x, dense_y)]
    qx, qy = (v.ravel() for v in np.meshgrid(*mids))
    query = np.column_stack((qx, qy))
    nearest = (-np.rint(qy) * COLS + np.rint(qx)).astype(int)
    vectors = field[indices].reshape(len(indices), -1, 3)
    sensor_mag = np.linalg.norm(vectors, axis=-1)
    if not np.isfinite(sensor_mag).any():
        raise ValueError("no valid magnetic readings in the selected GIF frames")
    maps = np.array([surface_magnitude(positions, v, query, nearest) for v in vectors])
    lo = 0 if delta else float(np.nanmin(sensor_mag))
    hi = float(np.nanmax(sensor_mag))
    if np.isfinite(maps).any():
        lo = min(lo, float(np.nanmin(maps)))
        hi = max(hi, float(np.nanmax(maps)))
    norm = Normalize(lo, max(hi, lo + 0.1))
    arrow_scale = PITCH_MM / max(0.1, float(np.nanmax(sensor_mag)))
    cmap = plt.get_cmap("viridis").with_extremes(bad=(0, 0, 0, 0))

    fig = plt.figure(figsize=(9.2, 6.7), facecolor="#f8fafc")
    ax = fig.add_axes((0.035, 0.10, 0.78, 0.75), projection="3d", computed_zorder=False)
    ax.set_proj_type("ortho")
    ax.view_init(elev=33, azim=-58)
    ax.set(xlim=(-6, xx.max() + 6), ylim=(yy.min() - 6, 6), zlim=(-7, 7),
           xlabel="Board X (mm)", ylabel="Board Y (mm)", zlabel="Z (mm)",
           xticks=np.arange(0, xx.max() + 1, 12), yticks=np.arange(0, yy.min() - 1, -6),
           zticks=(-6, 0, 6))
    ax.set_box_aspect((xx.max() + 12, -yy.min() + 12, 14), zoom=1.08)
    ax.tick_params(labelsize=8)
    ax.set_facecolor(fig.get_facecolor())
    bar = fig.colorbar(matplotlib.cm.ScalarMappable(norm=norm, cmap=cmap),
                       cax=fig.add_axes((0.84, 0.29, 0.023, 0.44)))
    bar.set_label(r"$|\Delta\mathbf{B}|$ ($\mu$T)" if delta else r"$|\mathbf{B}|$ ($\mu$T)")
    fig.text(0.062, 0.936, "MAGX  /  Magnetic Field", fontsize=20, weight="bold", color="#18232b")
    fig.text(0.063, 0.889, caption, fontsize=10, color="#435663")
    status = fig.text(0.063, 0.848, "", fontsize=10, color="#435663")
    fig.text(0.063, 0.068, "Color: RBF on the sensor plane   |   Arrows: sensor XYZ at measured locations",
             fontsize=9, color="#435663")
    fig.text(0.063, 0.039, f"Fixed arrow scale: {1 / arrow_scale:.2g} uT/mm   |   Empty: no valid sample or outside coverage",
             fontsize=9, color="#435663")

    artists = []
    z = np.zeros_like(xx)

    def update(i):
        for artist in artists:
            artist.remove()
        artists.clear()
        colors = cmap(norm(maps[i].reshape(xx.shape[0] - 1, xx.shape[1] - 1)))
        artists.append(ax.plot_surface(xx, yy, z, rstride=1, cstride=1, facecolors=colors,
                                       linewidth=0, antialiased=False, shade=False, zorder=2))
        valid = np.isfinite(sensor_mag[i])
        x, y = (positions[valid] * PITCH_MM).T
        zeros = np.zeros_like(x)
        u, v, w = (vectors[i, valid] * arrow_scale).T
        if valid.any():
            artists.append(ax.scatter(x, y, zeros, color="#142933", edgecolors="white",
                                      linewidths=0.55, s=13, depthshade=False, zorder=3))
            artists.append(ax.quiver(x, y, zeros, u, v, w, color="#142933", linewidth=1.15,
                                     arrow_length_ratio=0.26, zorder=4))
        status.set_text(f"t = {times[indices[i]]:05.2f} s    /    FRAME {numbers[indices[i]]}    /    "
                        f"{valid.sum()}/{ROWS * COLS} VALID")

    try:
        animation = FuncAnimation(fig, update, frames=len(indices), cache_frame_data=False)
        animation.save(output, writer=PillowWriter(fps=fps), dpi=100)
    finally:
        plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("capture", type=Path, help=".bin from the board or a converted .csv")
    parser.add_argument("--baseline", type=Path, help="stationary .bin or .csv to subtract per-sensor XYZ medians")
    parser.add_argument("--smooth", type=int, default=1, help="odd moving-average window in capture frames (default: 1)")
    parser.add_argument("--fps", type=int, default=10, help="GIF playback rate (default: 10)")
    parser.add_argument("--output", type=Path, help="output .gif (default: beside the capture)")
    args = parser.parse_args()
    if args.fps < 1:
        parser.error("--fps must be positive")
    if args.smooth < 1 or not args.smooth % 2:
        parser.error("--smooth must be a positive odd number")
    suffix = "_3d_baseline.gif" if args.baseline else "_3d.gif"
    output = args.output or args.capture.with_name(args.capture.stem + suffix)
    if output.suffix.lower() != ".gif":
        parser.error("--output must end with .gif")
    if output.exists():
        parser.error(f"{output} already exists; use --output to choose another name")
    try:
        numbers, times, field, refs = load_capture(args.capture)
        caption = f"{args.capture.name}  /  Nominal field"
        if args.baseline:
            _, _, baseline, baseline_refs = load_capture(args.baseline)
            field = subtract_baseline(field, refs, baseline, baseline_refs)
            caption = f"{args.capture.name}  /  Background: {args.baseline.name}"
        if args.smooth > 1:
            caption += f"  /  {args.smooth}-frame mean"
        animate(numbers, times, smooth_frames(field, args.smooth), output, args.fps, caption, bool(args.baseline))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    print(output)


if __name__ == "__main__":
    main()
