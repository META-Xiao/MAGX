import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from mpl_toolkits.mplot3d import Axes3D  # noqa: F401


MU0 = 4e-7 * np.pi
MM = 1e-3
DEFAULT_CENTER_MM = 17.5
DEFAULT_DIAMOND_RADIUS_MM = 10.0
DEFAULT_LOOP_Z_MM = 5.0
DEFAULT_SENSOR_SPACING_MM = 0.675
DEFAULT_CURRENT_MA = 10.0
DEFAULT_SENSOR_TO_CURRENT_MM = 0.275
# Reserved for future height sweep analysis.
# DEFAULT_Z_SWEEP_MM = np.arange(1.0, 21.0, 1.0)
DEFAULT_SENSOR_ROWS = 64
DEFAULT_SENSOR_COLS = 64


class MQFrameInterpolator:
    def __init__(self, a, nr=DEFAULT_SENSOR_ROWS, nc=DEFAULT_SENSOR_COLS, epsilon=None):
        self.a = a
        self.nr = nr
        self.nc = nc
        self.eps = epsilon if epsilon is not None else 1.0 / a
        row_idx = np.arange(nr)
        col_idx = np.arange(nc)
        xs, ys = np.meshgrid(row_idx * a, col_idx * a, indexing="ij")
        self.sensor_pts = np.stack([xs.ravel(), ys.ravel()], axis=-1)

        diff = self.sensor_pts[:, np.newaxis, :] - self.sensor_pts[np.newaxis, :, :]
        dist_mat = np.sqrt(np.sum(diff**2, axis=-1))
        self.A = np.sqrt(1.0 + (self.eps * dist_mat) ** 2)
        self.A_inv = np.linalg.inv(self.A)
        self.weights = None

    def update(self, B_sensor_output):
        b_flat = B_sensor_output.reshape(self.nr * self.nc, -1)
        self.weights = self.A_inv @ b_flat

    def query(self, x, y):
        if self.weights is None:
            raise ValueError("Weights have not been calculated")
        p = np.array([x, y], dtype=float)
        dis = np.sqrt(np.sum((p - self.sensor_pts) ** 2, axis=1))
        varphi = np.sqrt(1.0 + (self.eps * dis) ** 2)
        res = varphi @ self.weights
        return res if res.size > 1 else res.item()


def build_diamond_loop(center_xy_m, radius_m, z_m):
    cx, cy = center_xy_m
    vertices = np.array(
        [
            [cx, cy - radius_m, z_m],
            [cx + radius_m, cy, z_m],
            [cx, cy + radius_m, z_m],
            [cx - radius_m, cy, z_m],
            [cx, cy - radius_m, z_m],
        ],
        dtype=float,
    )
    return vertices


def sample_loop_segments(vertices, samples_per_edge):
    starts = vertices[:-1]
    ends = vertices[1:]
    centers = []
    dls = []
    for start, end in zip(starts, ends):
        ts = (np.arange(samples_per_edge) + 0.5) / samples_per_edge
        edge_vec = end - start
        centers.append(start + ts[:, None] * edge_vec[None, :])
        dls.append(np.repeat((edge_vec / samples_per_edge)[None, :], samples_per_edge, axis=0))
    return np.concatenate(centers, axis=0), np.concatenate(dls, axis=0)


def magnetic_field_from_segments(points_xyz, segment_centers, segment_dls, current_a, air_decay_per_m=0.0):
    points_xyz = np.asarray(points_xyz, dtype=float)
    r = points_xyz[:, None, :] - segment_centers[None, :, :]
    distance = np.linalg.norm(r, axis=-1)
    safe_distance = np.maximum(distance, 1e-12)
    cross_term = np.cross(segment_dls[None, :, :], r, axis=-1)
    if air_decay_per_m > 0:
        attenuation = np.exp(-air_decay_per_m * safe_distance)
    else:
        attenuation = np.ones_like(safe_distance)
    coeff = MU0 * current_a / (4.0 * np.pi)
    contribution = coeff * cross_term * attenuation[..., None] / (safe_distance[..., None] ** 3)
    return np.sum(contribution, axis=1)


def interpolate_component(component_samples, spacing_m, query_x, query_y, nr, nc):
    interpolator = MQFrameInterpolator(a=spacing_m, nr=nr, nc=nc)
    interpolator.update(component_samples)
    out = np.zeros_like(query_x)
    for i in range(query_x.shape[0]):
        for j in range(query_x.shape[1]):
            out[i, j] = interpolator.query(query_x[i, j], query_y[i, j])
    return out


def invert_current_from_bz(bz_grid, dx_m, dy_m, d_m):
    ny, nx = bz_grid.shape
    kx = 2.0 * np.pi * np.fft.fftfreq(nx, d=dx_m)
    ky = 2.0 * np.pi * np.fft.fftfreq(ny, d=dy_m)
    kx_grid, ky_grid = np.meshgrid(kx, ky)
    k = np.sqrt(kx_grid**2 + ky_grid**2)

    bz_k = np.fft.fft2(bz_grid)

    window_x = np.hamming(nx)
    window_y = np.hamming(ny)
    low_pass = np.outer(window_y, window_x)

    transfer = np.zeros_like(k, dtype=np.complex128)
    nonzero = k > 0
    transfer[nonzero] = (2.0 / MU0) * np.exp(k[nonzero] * d_m) * low_pass[nonzero] / k[nonzero]

    jx_k = 1j * ky_grid * transfer * bz_k
    jy_k = -1j * kx_grid * transfer * bz_k

    jx = np.fft.ifft2(jx_k).real
    jy = np.fft.ifft2(jy_k).real
    return jx, jy


# Empirical Wiener inversion is intentionally disabled for now.
# def invert_current_from_bz_wiener_empirical(...):
#     ...


def current_sheet_approximation(bx_grid, by_grid):
    kx = -(2.0 / MU0) * by_grid
    ky = (2.0 / MU0) * bx_grid
    return kx, ky


def rasterize_true_current(loop_vertices, grid_x, grid_y, line_width_m):
    current_map = np.zeros_like(grid_x)
    for start, end in zip(loop_vertices[:-1], loop_vertices[1:]):
        edge_xy = end[:2] - start[:2]
        edge_len2 = np.dot(edge_xy, edge_xy)
        rel = np.stack([grid_x - start[0], grid_y - start[1]], axis=-1)
        t = np.clip((rel[..., 0] * edge_xy[0] + rel[..., 1] * edge_xy[1]) / edge_len2, 0.0, 1.0)
        proj_x = start[0] + t * edge_xy[0]
        proj_y = start[1] + t * edge_xy[1]
        dist = np.sqrt((grid_x - proj_x) ** 2 + (grid_y - proj_y) ** 2)
        current_map = np.maximum(current_map, np.exp(-(dist / line_width_m) ** 2))
    return current_map


def normalize_map(data):
    data = np.asarray(data, dtype=float)
    data_min = np.min(data)
    data_max = np.max(data)
    if data_max - data_min < 1e-15:
        return np.zeros_like(data)
    return (data - data_min) / (data_max - data_min)


def compute_image_distance(candidate_map, reference_map):
    candidate_norm = normalize_map(candidate_map)
    reference_norm = normalize_map(reference_map)
    diff = candidate_norm - reference_norm
    rmse = np.sqrt(np.mean(diff**2))
    mae = np.mean(np.abs(diff))
    corr = np.corrcoef(candidate_norm.ravel(), reference_norm.ravel())[0, 1]
    if np.isnan(corr):
        corr = 0.0
    return {
        "nrmse": float(rmse),
        "mae": float(mae),
        "corr": float(corr),
    }


def plot_component_comparison(
    component_name,
    sensor_surface,
    physical_surface,
    sensor_x_mm,
    sensor_y_mm,
    sensor_values_ut,
    dense_x_mm,
    dense_y_mm,
    output_path,
):
    fig = plt.figure(figsize=(15, 6))
    titles = [
        f"{component_name} from 8x8 sensor + MQ RBF",
        f"{component_name} from direct physics calculation",
    ]
    surfaces = [sensor_surface, physical_surface]

    z_min = min(np.nanmin(sensor_surface), np.nanmin(physical_surface))
    z_max = max(np.nanmax(sensor_surface), np.nanmax(physical_surface))

    for idx, (surface, title) in enumerate(zip(surfaces, titles), start=1):
        ax = fig.add_subplot(1, 2, idx, projection="3d")
        ax.plot_surface(dense_x_mm, dense_y_mm, surface, cmap="viridis", edgecolor="none", alpha=0.92)
        ax.scatter(sensor_x_mm, sensor_y_mm, sensor_values_ut, s=14, c="red", depthshade=False)
        ax.set_title(title)
        ax.set_xlabel("x (mm)")
        ax.set_ylabel("y (mm)")
        ax.set_zlabel(f"{component_name} (uT)")
        ax.set_zlim(z_min, z_max)

    fig.tight_layout()
    fig.savefig(output_path, dpi=220, bbox_inches="tight")
    plt.close(fig)


def plot_component_heatmap_comparison(
    component_name,
    sensor_map,
    physical_map,
    dense_x_mm,
    dense_y_mm,
    output_path,
    unit_label,
):
    fig, axes = plt.subplots(1, 2, figsize=(14, 5), constrained_layout=True)
    titles = [
        f"{component_name} heatmap from 8x8 sensor + MQ RBF",
        f"{component_name} heatmap from direct physics calculation",
    ]
    vmin = min(np.min(sensor_map), np.min(physical_map))
    vmax = max(np.max(sensor_map), np.max(physical_map))
    contour_levels = np.linspace(vmin, vmax, 10)

    extent = [dense_x_mm.min(), dense_x_mm.max(), dense_y_mm.min(), dense_y_mm.max()]
    im = None
    for ax, data, title in zip(axes, [sensor_map, physical_map], titles):
        im = ax.imshow(
            data.T,
            origin="lower",
            extent=extent,
            cmap="viridis",
            aspect="equal",
            vmin=vmin,
            vmax=vmax,
        )
        cs = ax.contour(
            dense_x_mm,
            dense_y_mm,
            data,
            levels=contour_levels,
            colors="white",
            linewidths=0.7,
            alpha=0.85,
        )
        ax.clabel(cs, inline=True, fontsize=7, fmt="%.2f")
        ax.set_title(title)
        ax.set_xlabel("x (mm)")
        ax.set_ylabel("y (mm)")

    cbar = fig.colorbar(im, ax=axes, shrink=0.92)
    cbar.set_label(f"{component_name} ({unit_label})")
    fig.savefig(output_path, dpi=220, bbox_inches="tight")
    plt.close(fig)


def plot_current_heatmaps(
    sensor_mag,
    physical_mag,
    sheet_sensor_mag,
    reference_mag,
    dense_x_mm,
    dense_y_mm,
    sensor_jx,
    sensor_jy,
    physical_jx,
    physical_jy,
    sheet_sensor_kx,
    sheet_sensor_ky,
    output_path,
):
    fig, axes = plt.subplots(1, 4, figsize=(24, 5), constrained_layout=True)
    datasets = [
        ("Current from sensor Bx/By sheet approx.", sheet_sensor_mag, sheet_sensor_kx, sheet_sensor_ky),
        ("Current from sensor-interpolated Bz", sensor_mag, sensor_jx, sensor_jy),
        ("Current from direct-physics Bz", physical_mag, physical_jx, physical_jy),
        ("Reference loop path", reference_mag, None, None),
    ]
    for ax, (title, mag, jx, jy) in zip(axes, datasets):
        im = ax.imshow(
            mag,
            origin="lower",
            extent=[dense_x_mm.min(), dense_x_mm.max(), dense_y_mm.min(), dense_y_mm.max()],
            cmap="inferno",
            aspect="equal",
        )
        if jx is not None and jy is not None:
            stride = max(1, mag.shape[0] // 20)
            ax.quiver(
                dense_x_mm[::stride, ::stride],
                dense_y_mm[::stride, ::stride],
                jx[::stride, ::stride],
                jy[::stride, ::stride],
                color="white",
                scale_units="xy",
                scale=np.max(mag) * 6.0,
                width=0.003,
            )
        ax.set_title(title)
        ax.set_xlabel("x (mm)")
        ax.set_ylabel("y (mm)")
        cbar = fig.colorbar(im, ax=ax, shrink=0.86)
        cbar.set_label("Current density magnitude (A/m)")

    fig.savefig(output_path, dpi=220, bbox_inches="tight")
    plt.close(fig)

# Beta sweep plotting is intentionally disabled for now.
# def plot_beta_sweep_statistics(...):
#     ...


def plot_z_sweep_statistics(z_mm, sensor_nrmse, physical_nrmse, sensor_mae, physical_mae, sensor_corr, physical_corr, output_path):
    fig, axes = plt.subplots(3, 1, figsize=(9, 12), constrained_layout=True)
    series = [
        ("Normalized RMSE", sensor_nrmse, physical_nrmse),
        ("Mean Absolute Error", sensor_mae, physical_mae),
        ("Correlation", sensor_corr, physical_corr),
    ]
    for ax, (ylabel, sensor_values, physical_values) in zip(axes, series):
        ax.plot(z_mm, sensor_values, marker="o", linewidth=2.0, label="Sensor imaging vs reference loop")
        ax.plot(z_mm, physical_values, marker="s", linewidth=2.0, label="Physics inversion vs reference loop")
        ax.set_xlabel("Loop plane z (mm)")
        ax.set_ylabel(ylabel)
        ax.grid(True, alpha=0.3)
        ax.legend()
    axes[0].set_title("Imaging distance statistics versus loop plane height")
    fig.savefig(output_path, dpi=220, bbox_inches="tight")
    plt.close(fig)


def simulate_fields(sensor_spacing_m, nr, nc, grid_points, samples_per_edge, current_a, loop_z_m, center_xy_m, diamond_radius_m, air_decay_per_m):
    loop_vertices = build_diamond_loop(center_xy_m=center_xy_m, radius_m=diamond_radius_m, z_m=loop_z_m)
    segment_centers, segment_dls = sample_loop_segments(loop_vertices, samples_per_edge=samples_per_edge)

    sensor_x_axis = np.arange(nr, dtype=float) * sensor_spacing_m
    sensor_y_axis = np.arange(nc, dtype=float) * sensor_spacing_m
    sensor_x, sensor_y = np.meshgrid(sensor_x_axis, sensor_y_axis, indexing="ij")
    sensor_points = np.column_stack(
        [sensor_x.ravel(), sensor_y.ravel(), np.zeros(sensor_x.size, dtype=float)]
    )
    sensor_b = magnetic_field_from_segments(
        sensor_points,
        segment_centers=segment_centers,
        segment_dls=segment_dls,
        current_a=current_a,
        air_decay_per_m=air_decay_per_m,
    ).reshape(nr, nc, 3)

    dense_x_axis = np.linspace(0.0, (nr - 1) * sensor_spacing_m, grid_points)
    dense_y_axis = np.linspace(0.0, (nc - 1) * sensor_spacing_m, grid_points)
    dense_x, dense_y = np.meshgrid(dense_x_axis, dense_y_axis, indexing="ij")
    dense_points = np.column_stack(
        [dense_x.ravel(), dense_y.ravel(), np.zeros(dense_x.size, dtype=float)]
    )
    dense_b_true = magnetic_field_from_segments(
        dense_points,
        segment_centers=segment_centers,
        segment_dls=segment_dls,
        current_a=current_a,
        air_decay_per_m=air_decay_per_m,
    ).reshape(grid_points, grid_points, 3)

    dense_b_interp = np.zeros_like(dense_b_true)
    for axis_index in range(3):
        dense_b_interp[:, :, axis_index] = interpolate_component(
            sensor_b[:, :, axis_index],
            spacing_m=sensor_spacing_m,
            query_x=dense_x,
            query_y=dense_y,
            nr=nr,
            nc=nc,
        )

    return {
        "loop_vertices": loop_vertices,
        "sensor_x": sensor_x,
        "sensor_y": sensor_y,
        "sensor_b": sensor_b,
        "dense_x_axis": dense_x_axis,
        "dense_y_axis": dense_y_axis,
        "dense_x": dense_x,
        "dense_y": dense_y,
        "dense_b_true": dense_b_true,
        "dense_b_interp": dense_b_interp,
    }


def main():
    parser = argparse.ArgumentParser(description="Simulate a diamond current loop and 8x8 magnetic sensor array.")
    parser.add_argument("--sensor-spacing-mm", type=float, default=DEFAULT_SENSOR_SPACING_MM)
    parser.add_argument("--sensor-rows", type=int, default=DEFAULT_SENSOR_ROWS)
    parser.add_argument("--sensor-cols", type=int, default=DEFAULT_SENSOR_COLS)
    parser.add_argument("--grid-points", type=int, default=121)
    parser.add_argument("--samples-per-edge", type=int, default=300)
    parser.add_argument("--air-decay-per-m", type=float, default=0.0)
    parser.add_argument("--output-dir", type=str, default=str(Path("simulation") / "output"))
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    sensor_spacing_m = args.sensor_spacing_mm * MM
    nr = args.sensor_rows
    nc = args.sensor_cols
    current_a = DEFAULT_CURRENT_MA * 1e-3
    center_xy_m = np.array([DEFAULT_CENTER_MM, DEFAULT_CENTER_MM]) * MM
    diamond_radius_m = DEFAULT_DIAMOND_RADIUS_MM * MM
    sensor_to_current_m = DEFAULT_SENSOR_TO_CURRENT_MM * MM

    simulation = simulate_fields(
        sensor_spacing_m=sensor_spacing_m,
        nr=nr,
        nc=nc,
        grid_points=args.grid_points,
        samples_per_edge=args.samples_per_edge,
        current_a=current_a,
        loop_z_m=DEFAULT_LOOP_Z_MM * MM,
        center_xy_m=center_xy_m,
        diamond_radius_m=diamond_radius_m,
        air_decay_per_m=args.air_decay_per_m,
    )
    loop_vertices = simulation["loop_vertices"]
    sensor_x = simulation["sensor_x"]
    sensor_y = simulation["sensor_y"]
    sensor_b = simulation["sensor_b"]
    dense_x_axis = simulation["dense_x_axis"]
    dense_y_axis = simulation["dense_y_axis"]
    dense_x = simulation["dense_x"]
    dense_y = simulation["dense_y"]
    dense_b_true = simulation["dense_b_true"]
    dense_b_interp = simulation["dense_b_interp"]
    component_labels = ["Bx", "By", "Bz"]

    dx_m = dense_x_axis[1] - dense_x_axis[0]
    dy_m = dense_y_axis[1] - dense_y_axis[0]

    sensor_jx, sensor_jy = invert_current_from_bz(dense_b_interp[:, :, 2], dx_m=dx_m, dy_m=dy_m, d_m=sensor_to_current_m)
    physical_jx, physical_jy = invert_current_from_bz(dense_b_true[:, :, 2], dx_m=dx_m, dy_m=dy_m, d_m=sensor_to_current_m)
    # Signal-to-noise estimation is intentionally disabled for now.
    sheet_sensor_kx, sheet_sensor_ky = current_sheet_approximation(
        dense_b_interp[:, :, 0],
        dense_b_interp[:, :, 1],
    )
    sensor_jmag = np.sqrt(sensor_jx**2 + sensor_jy**2)
    physical_jmag = np.sqrt(physical_jx**2 + physical_jy**2)
    sheet_sensor_kmag = np.sqrt(sheet_sensor_kx**2 + sheet_sensor_ky**2)
    dense_b_interp_mag = np.linalg.norm(dense_b_interp, axis=2)
    dense_b_true_mag = np.linalg.norm(dense_b_true, axis=2)
    reference_current = rasterize_true_current(
        loop_vertices=loop_vertices,
        grid_x=dense_x,
        grid_y=dense_y,
        line_width_m=0.6 * sensor_spacing_m,
    )
    reference_current = reference_current / np.max(reference_current) * max(
        np.max(sensor_jmag), np.max(physical_jmag)
    )

    # Height sweep statistics are intentionally disabled for now.
    # z_sweep_mm = DEFAULT_Z_SWEEP_MM.copy()
    # sensor_nrmse = []
    # physical_nrmse = []
    # sensor_mae = []
    # physical_mae = []
    # sensor_corr = []
    # physical_corr = []
    #
    # for loop_z_mm in z_sweep_mm:
    #     sweep = simulate_fields(
    #         sensor_spacing_m=sensor_spacing_m,
    #         grid_points=args.grid_points,
    #         samples_per_edge=args.samples_per_edge,
    #         current_a=current_a,
    #         loop_z_m=loop_z_mm * MM,
    #         center_xy_m=center_xy_m,
    #         diamond_radius_m=diamond_radius_m,
    #         air_decay_per_m=args.air_decay_per_m,
    #     )
    #     sweep_dense_axis = sweep["dense_axis"]
    #     sweep_dx_m = sweep_dense_axis[1] - sweep_dense_axis[0]
    #     sweep_dy_m = sweep_dx_m
    #     sweep_sensor_jx, sweep_sensor_jy = invert_current_from_bz(
    #         sweep["dense_b_interp"][:, :, 2],
    #         dx_m=sweep_dx_m,
    #         dy_m=sweep_dy_m,
    #         d_m=sensor_to_current_m,
    #     )
    #     sweep_physical_jx, sweep_physical_jy = invert_current_from_bz(
    #         sweep["dense_b_true"][:, :, 2],
    #         dx_m=sweep_dx_m,
    #         dy_m=sweep_dy_m,
    #         d_m=sensor_to_current_m,
    #     )
    #     sweep_sensor_jmag = np.sqrt(sweep_sensor_jx**2 + sweep_sensor_jy**2)
    #     sweep_physical_jmag = np.sqrt(sweep_physical_jx**2 + sweep_physical_jy**2)
    #     sweep_reference = rasterize_true_current(
    #         loop_vertices=sweep["loop_vertices"],
    #         grid_x=sweep["dense_x"],
    #         grid_y=sweep["dense_y"],
    #         line_width_m=0.6 * sensor_spacing_m,
    #     )
    #
    #     sensor_stats = compute_image_distance(sweep_sensor_jmag, sweep_reference)
    #     physical_stats = compute_image_distance(sweep_physical_jmag, sweep_reference)
    #     sensor_nrmse.append(sensor_stats["nrmse"])
    #     physical_nrmse.append(physical_stats["nrmse"])
    #     sensor_mae.append(sensor_stats["mae"])
    #     physical_mae.append(physical_stats["mae"])
    #     sensor_corr.append(sensor_stats["corr"])
    #     physical_corr.append(physical_stats["corr"])

    dense_x_mm = dense_x / MM
    dense_y_mm = dense_y / MM
    sensor_x_mm = sensor_x.ravel() / MM
    sensor_y_mm = sensor_y.ravel() / MM

    for axis_index, label in enumerate(component_labels):
        sensor_component_ut = dense_b_interp[:, :, axis_index] * 1e6
        physical_component_ut = dense_b_true[:, :, axis_index] * 1e6
        plot_component_comparison(
            component_name=label,
            sensor_surface=sensor_component_ut,
            physical_surface=physical_component_ut,
            sensor_x_mm=sensor_x_mm,
            sensor_y_mm=sensor_y_mm,
            sensor_values_ut=sensor_b[:, :, axis_index].ravel() * 1e6,
            dense_x_mm=dense_x_mm,
            dense_y_mm=dense_y_mm,
            output_path=output_dir / f"{label.lower()}_comparison.png",
        )
        plot_component_heatmap_comparison(
            component_name=label,
            sensor_map=sensor_component_ut,
            physical_map=physical_component_ut,
            dense_x_mm=dense_x_mm,
            dense_y_mm=dense_y_mm,
            output_path=output_dir / f"{label.lower()}_heatmap_comparison.png",
            unit_label="uT",
        )

    plot_component_heatmap_comparison(
        component_name="|B|",
        sensor_map=dense_b_interp_mag * 1e6,
        physical_map=dense_b_true_mag * 1e6,
        dense_x_mm=dense_x_mm,
        dense_y_mm=dense_y_mm,
        output_path=output_dir / "b_magnitude_heatmap_comparison.png",
        unit_label="uT",
    )

    plot_current_heatmaps(
        sensor_mag=sensor_jmag,
        physical_mag=physical_jmag,
        sheet_sensor_mag=sheet_sensor_kmag,
        reference_mag=reference_current,
        dense_x_mm=dense_x_mm,
        dense_y_mm=dense_y_mm,
        sensor_jx=sensor_jx,
        sensor_jy=sensor_jy,
        physical_jx=physical_jx,
        physical_jy=physical_jy,
        sheet_sensor_kx=sheet_sensor_kx,
        sheet_sensor_ky=sheet_sensor_ky,
        output_path=output_dir / "current_density_comparison.png",
    )
    # Wiener beta sweep is intentionally disabled for now.

    # Height sweep statistics plot is intentionally disabled for now.
    # plot_z_sweep_statistics(
    #     z_mm=z_sweep_mm,
    #     sensor_nrmse=np.array(sensor_nrmse),
    #     physical_nrmse=np.array(physical_nrmse),
    #     sensor_mae=np.array(sensor_mae),
    #     physical_mae=np.array(physical_mae),
    #     sensor_corr=np.array(sensor_corr),
    #     physical_corr=np.array(physical_corr),
    #     output_path=output_dir / "z_sweep_image_distance_statistics.png",
    # )

    np.savez(
        output_dir / "simulation_data.npz",
        sensor_spacing_m=sensor_spacing_m,
        sensor_positions_m=np.stack([sensor_x, sensor_y], axis=-1),
        sensor_field_t=sensor_b,
        dense_positions_m=np.stack([dense_x, dense_y], axis=-1),
        dense_field_true_t=dense_b_true,
        dense_field_interp_t=dense_b_interp,
        dense_field_true_mag_t=dense_b_true_mag,
        dense_field_interp_mag_t=dense_b_interp_mag,
        sensor_jx=sensor_jx,
        sensor_jy=sensor_jy,
        physical_jx=physical_jx,
        physical_jy=physical_jy,
        sheet_sensor_kx=sheet_sensor_kx,
        sheet_sensor_ky=sheet_sensor_ky,
    )

    print(f"Outputs saved to: {output_dir.resolve()}")
    print(f"Sensor array: {nr} x {nc}")
    print(f"Sensor spacing: {args.sensor_spacing_mm:.3f} mm")
    print(f"Loop current: {DEFAULT_CURRENT_MA:.3f} mA")
    print(f"Loop height: {DEFAULT_LOOP_Z_MM:.3f} mm")
    print(f"Inversion distance d: {DEFAULT_SENSOR_TO_CURRENT_MM:.3f} mm")
    print(f"Air attenuation coefficient: {args.air_decay_per_m:.6f} 1/m")
    print("Note: all physics calculations use SI units internally; inputs in mm/mA are converted to m/A.")


if __name__ == "__main__":
    main()
