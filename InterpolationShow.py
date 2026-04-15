import numpy as np
import matplotlib.pyplot as plt
from scipy.interpolate import RegularGridInterpolator
from mpl_toolkits.mplot3d import Axes3D

class MQFrameInterpolator:
    def __init__(self, a, epsilon=None):
        self.a = a
        self.eps = epsilon if epsilon is not None else 1.0 / a
        idx = np.arange(8)
        xs, ys = np.meshgrid(idx*a, idx*a)
        self.sensor_pts = np.stack([xs.ravel(), ys.ravel()], axis=-1)
        
        diff = self.sensor_pts[:, np.newaxis, :] - self.sensor_pts[np.newaxis, :, :]
        dist_mat = np.sqrt(np.sum(diff**2, axis=-1))
        self.A = np.sqrt(1 + (self.eps * dist_mat)**2)
      
        self.A_inv = np.linalg.inv(self.A)
        self.weights = None

    def update(self, B_sensor_output):
        B_flat = B_sensor_output.reshape(64, -1)
        self.weights = self.A_inv @ B_flat

    def query(self, x, y):
        if self.weights is None:
            raise ValueError("Weights have not been calculated")
        p = np.array([x, y])
        dis = np.sqrt(np.sum((p - self.sensor_pts)**2, axis=1))
        varphi = np.sqrt(1 + (self.eps * dis)**2)
        res = varphi @ self.weights
        return res if res.size > 1 else res.item()

# ==========================================
# 1. Setup Same Input Data (8x8 Grid)
# ==========================================
N_src = 8
x = np.linspace(0, 7, N_src)
y = np.linspace(0, 7, N_src)
X_src, Y_src = np.meshgrid(x, y)


Z_src = (
    2.0 * np.exp(-((X_src - 2.0)**2 + (Y_src - 2.0)**2) / 3.0) + 
    1.5 * np.exp(-((X_src - 5.5)**2 + (Y_src - 5.5)**2) / 2.5) +  
    0.8 * np.sin(0.5 * X_src) * np.cos(0.3 * Y_src) +              
    0.5 * np.random.normal(0, 0.1, (N_src, N_src))               
) 

points_src = np.column_stack([X_src.ravel(), Y_src.ravel()]) 
Z_src_flat = Z_src.ravel()

# ==========================================
# 2. Setup High-Res Target Grid (50x50)
# ==========================================
N_target = 50
x_target = np.linspace(0, 7, N_target)
y_target = np.linspace(0, 7, N_target)
X_target, Y_target = np.meshgrid(x_target, y_target)

# ==========================================
# 3. Perform Interpolations
# ==========================================

# Bilinear Interpolation Function
def Bilinear(x, y, a, B):
    if x < 0 or x >= 7*a or y < 0 or y >= 7*a:
        return np.nan
    i, j = int(x/a), int(y/a)
    if i < 0 or i > 6 or j < 0 or j > 6:
        return np.nan
    u, v = x/a - i, y/a - j
    # Clamp indices to avoid out of bounds
    i1 = min(i + 1, 7)
    j1 = min(j + 1, 7)
    return (1 - v) * (1 - u) * B[i][j] + u * (1 - v) * B[i1][j] + (1 - u) * v * B[i][j1] + u * v * B[i1][j1]

# Bicubic Interpolation Function
def Bicubic(x, y, a, B):
    if x < 0 or x >= 7*a or y < 0 or y >= 7*a:
        return np.nan
    i, j = int(x/a), int(y/a) 
    if i < 1 or i > 6 or j < 1 or j > 6:
        return np.nan
    u, v = x/a - i, y/a - j
    Q = np.zeros([4, 4])
    for r in range(4):
        for c in range(4):
            rr = min(max(i-1+r, 0), 7)
            cc = min(max(j-1+c, 0), 7)
            Q[r, c] = B[rr, cc]
    M = np.array([
        [-0.5, 1.5, -1.5, 0.5],
        [1, -2.5, 2, -0.5],
        [-0.5, 0, 0.5, 0],
        [0, 1, 0, 0]
    ])
    U = np.array([u**3, u**2, u, 1])
    V = np.array([v**3, v**2, v, 1])
    return U @ M @ Q @ M.T @ V

# --- A. Bilinear Interpolation (Custom) ---
Z_bilinear = np.zeros_like(X_target)
a = 1  # grid spacing
for i in range(N_target):
    for j in range(N_target):
        Z_bilinear[i, j] = Bilinear(X_target[i, j], Y_target[i, j], a, Z_src)

# --- B. Bicubic Interpolation (Custom) ---
Z_bicubic = np.zeros_like(X_target)
for i in range(N_target):
    for j in range(N_target):
        Z_bicubic[i, j] = Bicubic(X_target[i, j], Y_target[i, j], a, Z_src)

# Validate whether valid source points lie exactly on the interpolated surfaces
max_err_bilinear = 0.0
max_err_bicubic = 0.0
bad_bilinear = 0
bad_bicubic = 0
for i in range(7):
    for j in range(7):
        x0 = x[i]
        y0 = y[j]
        z_orig = Z_src[i, j]
        z_interp = Bilinear(x0, y0, a, Z_src)
        err = abs(z_interp - z_orig)
        max_err_bilinear = max(max_err_bilinear, err)
        if err > 1e-12:
            bad_bilinear += 1
            print(f'Bilinear mismatch at source ({i},{j}): orig={z_orig:.6f}, interp={z_interp:.6f}, err={err:.2e}')
for i in range(1, 7):
    for j in range(1, 7):
        x0 = x[i]
        y0 = y[j]
        z_orig = Z_src[i, j]
        z_interp = Bicubic(x0, y0, a, Z_src)
        err = abs(z_interp - z_orig)
        max_err_bicubic = max(max_err_bicubic, err)
        if err > 1e-12:
            bad_bicubic += 1
            print(f'Bicubic mismatch at source ({i},{j}): orig={z_orig:.6f}, interp={z_interp:.6f}, err={err:.2e}')
print(f'Bilinear valid-source max error = {max_err_bilinear:.2e}, bad count = {bad_bilinear}')
print(f'Bicubic valid-source max error = {max_err_bicubic:.2e}, bad count = {bad_bicubic}')

# --- C. RBF Interpolation (Multiquadric - Custom) ---
interpolator = MQFrameInterpolator(a=1)
interpolator.update(Z_src)
Z_rbf = np.zeros_like(X_target)
for i in range(N_target):
    for j in range(N_target):
        Z_rbf[i, j] = interpolator.query(X_target[i, j], Y_target[i, j])

# ==========================================
# 4. Visualization (Three separate windows)
# ==========================================

# Common function for consistent plotting
def plot_surface(X, Y, Z, title, fig_num, z_lims=None, show_boundary=False, src_mask=None):
    fig = plt.figure(fig_num, figsize=(10, 8))
    ax = fig.add_subplot(111, projection='3d')
    surf = ax.plot_surface(X, Y, Z, cmap='viridis', edgecolor='none', alpha=0.9, antialiased=True)
    
    if src_mask is not None:
        ax.scatter(X_src[src_mask], Y_src[src_mask], Z_src[src_mask], color='red', s=20, depthshade=False, label='Source Points')
    else:
        ax.scatter(X_src, Y_src, Z_src, color='red', s=20, depthshade=False, label='Source Points')
    
    # If standard bicubic window, explicitly show the 1-pixel loss boundary
    if show_boundary:
        lost_boundary_x = [1, 6, 6, 1, 1]
        lost_boundary_y = [1, 1, 6, 6, 1]
        z_min = np.min(Z_src) - 0.2
        ax.plot(lost_boundary_x, lost_boundary_y, z_min, color='cyan', linewidth=3, label='Active Bicubic Region')
        plt.legend()

    ax.set_title(title, fontsize=16)
    ax.set_xlabel('X (u)', fontsize=12)
    ax.set_ylabel('Y (v)', fontsize=12)
    ax.set_zlabel('Magnetic Field (Z)', fontsize=12)
    
    ax.set_xlim(-0.5, 7.5)
    ax.set_ylim(-0.5, 7.5)
    if z_lims:
        ax.set_zlim(z_lims[0], z_lims[1])
        
    return fig

z_min = np.min(Z_src)
z_max = np.max(Z_src)
z_lims = [z_min - 0.2, z_max + 0.2]

# Masks for valid regions
mask_bilinear = (X_target >= 0) & (X_target <= 6) & (Y_target >= 0) & (Y_target <= 6)
mask_bicubic = (X_target >= 1) & (X_target <= 6) & (Y_target >= 1) & (Y_target <= 6)
src_mask_bilinear = (X_src >= 0) & (X_src <= 6) & (Y_src >= 0) & (Y_src <= 6)
src_mask_bicubic = (X_src >= 1) & (X_src <= 6) & (Y_src >= 1) & (Y_src <= 6)

plot_surface(X_target, Y_target, Z_bilinear, 'Bilinear Interpolation ', 1, z_lims=z_lims, src_mask=src_mask_bilinear)
plot_surface(X_target, Y_target, Z_bicubic, 'Bicubic Interpolation ', 2, z_lims=z_lims, src_mask=src_mask_bicubic)
plot_surface(X_target, Y_target, Z_rbf, 'RBF Interpolation ', 3, z_lims=z_lims)

plt.show()