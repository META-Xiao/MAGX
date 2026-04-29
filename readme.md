> 某次看到声学可视化，即用麦克风组成相控阵，将声音转化为图像，很有意思。本项目就是其类似的衍生。

# MagCam

*Magnetic Camera* 磁场相机，本项目旨在利用简单的mcu和线性霍尔传感器，将磁场成像。

## 原理

对于空间中的磁场，我们知道正交系中磁感应强度的矢量表达式为：

$$
\vec{B}(x, y, z) = B_x(x, y, z)\hat{i} + B_y(x, y, z)\hat{j} + B_z(x, y, z)\hat{k}
$$

这里以单轴霍尔传感器 `DRV5055` 为例，对于其SOT-23封装自封装向上为正，其输出的模拟电压 $V_{OUT}$ 为：

![Single-axis_Hall_sensor_orientation](img\Single-axis_Hall_sensor_orientation.png)
![Single-axis_Hall_sensor_positive_direction](img\Single-axis_Hall_sensor_positive_direction.png)

$$
V_{OUT} = V_Q + B \times (\text{Sensitivity}_{(25^\circ\text{C})} \times (1 + S_{TC} \times (T_A - 25^\circ\text{C})))
$$

参数详解：
- $V_Q$ (静态输出电压)： 通常为供电电压 $V_{CC}$ 的一半
- $B$： 施加的磁通密度（单位通常为 mT）
- $\text{Sensitivity}_{(25^\circ\text{C})}$： 在 $25^\circ\text{C}$ 下的灵敏度，具体数值取决于器件的具体型号（后缀）和 $V_{CC}$
- $S_{TC}$ (灵敏度温度系数)：
    - DRV5055A1 - A4 系列： 灵敏度随温度漂移，通常为 $0.12\%/^\circ\text{C}$
    - DRV5055Z1 - Z4 系列： 灵敏度对温度不敏感，通常为 $0\%/^\circ\text{C}$
- $T_A$： 当前环境温度（单位为 $^\circ\text{C}$）

这样我们做一个霍尔传感器阵列 （8*8） 设每个都在 $xOy$ 平面上封装底对着-z轴，做个编码器逐行扫描就行，但这样有且仅可以得到z=0的分量大小 $B_z$ ，而且这个输出模拟信号的原件还需要ADC，十分不方便（主要是一个1￥+，穷逼买不起）。

之后找到一个更好的原件 `QMC6309` 三轴数字信号有符号16位输出（数值范围是 $[-32.768,+32.767] \text{Gauss}$ ）对于微小的磁场可视化（例如贴在工作的电路上看其工作磁场），还带自校准，而且售价也就 0.7￥ 一个非常实惠😋（主要原因是这个原本用在智能手机或者智能穿戴设备上的，所以产量多价格自然也低了） ~~就是WLP封装的原件还没焊过~~

![3-axis_Hall_sensor_orientation](img\3-axis_Hall_sensor_orientation.png)


那么现在目标明确了使用 8*8的三轴霍尔传感器对磁场进行重建，这比单轴的多出了另外两个方向和大小，最直接地，我们可以直接测量出该点的磁感应强度B的大小和方向，由于磁感线是连续而且符合微分方程：

$$
\frac{dx}{B_x}=\frac{dy}{B_y}=\frac{dz}{B_z}
$$

这里 $B_x \ , \ B_y \ , \ B_z$ 是根据 8*8 传感器矩阵测量出的数据后拟合多项式函数，那么其微分方程也非常好解决 ~~至少是工程意义上的~~


## 我们能得到什么

具体来说，我们记这个阵列上的每个测量结果为，

$$
B_x[i][j] \ , \ B_y[i][j] \ , \ B_z[i][j] \ (i,j\in{0,1\cdots 7})
$$

那么每个测量结果都对应了当前方格的磁感应强度

$$
B[i][j]=\sqrt{B_x[i][j]^2 + B_y[i][j]^2 + B_z[i][j]^2}
$$

然后考虑每个传感器的间隔为 $a$ ，那么在 $xOy$ 平面上传感器的位置坐标为：

$$
\begin{aligned}
(0,0) & , & (0,a) & , & \cdots & , & (0,7a) \\
(a,0) & , & (a,a) & , & \cdots & , & (a,7a) \\
\vdots & & \vdots & &\ddots & & \vdots \\
(7a,0) & , & (7a,a) & , & \cdots & , & (7a,7a)
\end{aligned}
$$

### 预处理

如果使用`QMC6309`芯片那么可以做以下设置：

- 开启 `SET/RESET` 功能：确保 `Register 0BH` 的 `SET/RESET MODE` 设置为 `00`（Set and reset on），保证数据不漂移的最重要设置，它能自动刷新 `Offset` 
- 利用过采样（OSR）：
  - 如果发现抖动大，调整 `Register 0AH` 的 `OSR1` 和 `OSR2` 。`OSR1` 设为 8（最高），可以获得最小的带内噪声 ，省去在软件层省去复杂的中值滤波

然后对于软件部分，需要先空载运行一段时间，存平均背景磁感应强度，然后工作时减去背景磁感应强度，这样能保证在测量时不会受到背景磁感应强度的影响。

### 插值

下面我们考虑如何使用这些离散的点插值变成函数，我们知道 $(i,j)\to(x,y)$ 有关系：

$$
\begin{cases}
x = i \times a \\
y = j \times a
\end{cases}
$$

但是这样显然是不够的，比如点 $(2.5a,3.4a)$ 我们是找不到其对应的磁感应强度，我们考虑在间距 $a$ 下的非整点可以表示为：

$$
\begin{cases}
x=(i+u)\cdot a \\ 
y=(j+v)\cdot a
\end{cases} \ , \ a,i,j\in \mathbf{Z} \ , \ u,v\in[0,1)
$$

也就是说我们取x和y在a进制下的小数部分，那么我们可以得到：

$$
\begin{cases}
u = \frac{x}{a} - \left \lfloor \frac{x}{a} \right \rfloor \\
v = \frac{y}{a} - \left \lfloor \frac{y}{a} \right \rfloor
\end{cases}
$$


接下来我们考虑这样的非整格顶点，其左上、左下、右上、右下有相邻的四个点，我们记这四个点为： ${Q_{-1,1}}$ , ${Q_{-1,-1}}$ , ${Q_{1,1}}$ , ${Q_{1,-1}}$ ，对于顶部的边 $v=0$做线性插值有 $R_1=uQ_{-1,1} +(1-u)Q_{1,1}$ ，同理对于底部 $v=1$的边做线性插值有 $R_2=uQ_{-1,-1}+(1-u)Q_{1,-1}$，之后再通过 $R_1 \ , \ R_2$ 在v的反向上线性插值为：

$$
\begin{aligned}
Q(x,y)&=vR_1+(1-v)R_2 \\
&=vuQ_{-1,1}+v(1-u)Q_{1,1}+(1-v)uQ_{-1,-1}+(1-v)(1-u)Q_{1,-1} \\ 
&=uvQ_{-1,1}+vQ_{1,1}-uvQ_{1,1}+uQ_{-1,-1}-uvQ_{-1,-1}+Q_{1,-1}-vQ_{1,-1}-uQ_{1,-1}+uvQ_{1,-1} \\ 
&= u(Q_{-1,-1}-Q_{1,-1})+v(Q_{1,1}-Q_{1,-1})+uv(Q_{-1,1}-Q_{1,1}-Q_{-1,-1}+Q_{1,-1})+Q_{1,1}
\end{aligned}
$$

然后我们对于检测的平面 $\{(x,y)| x\in(0,7a], y\in(0,7a]\}$都可以得到具体的值，我们拿 $B(x,y)$ 举例：

```python
def Bilinear(x,y,a,B)
  if x<0 or x>=7*a or y<0 or y>=7*a:
    return 0.0;
  i, j = int(x/a), int(y/a)  
  u, v = x/a-i, y/a-j
  return (1-v)*(1-u)*Bx[i][j]+u*(1-v)*Bx[i+1][j]+(1-u)*v*Bx[i][j+1]+u*v*Bx[i+1][j+1]
```


这个双线性插值在 $u,v\in[0,1)$ 内的结果是一个单独的马鞍面，如果由之前的8*8矩阵插值，那么插出来的就是一个个独立的马鞍面十分不符合连续平滑的实际物理结果。

我们考虑非线性插值，先考虑下一维的二次函数 $f(x)=ax^2+bx+c$ 以及知道其四个点的值 $\{(0,f(0)),(1,f(1)),(2,f(2)),(3,f(3))\}$ ，我们希望利用这个二次函数对区间 $(1,2)$ 内的值进行插值，并且希望不像线性插值具有锋利的边缘，我们希望在区间边缘足够平滑，那么此时在该区间内的二次函数应该满足：

$$
\begin{cases}
f(1)=a+b+c \\
f(2)=4a+2b+c \\
f'(1)=(f(2)-f(0))/2=2a+b \\
f'(2)=(f(3)-f(1))/2=4a+b
\end{cases}
$$

写成矩阵的形式为：

$$
\begin{bmatrix}
1 & 1 & 1 \\
4 & 2 & 1 \\
2 & 1 & 0 \\
4 & 1 & 0
\end{bmatrix}
\begin{bmatrix}
a \\
b \\
c
\end{bmatrix}
=
\begin{bmatrix}
f(1) \\
f(2) \\
(f(2)-f(0))/2 \\
(f(3)-f(1))/2
\end{bmatrix}
$$

不难发现该矩阵的秩 $Rank(A)=3\le Rank(A|b)$ ，如果样本点是随机采集的（不是刻意构造线性相关），那么增广矩阵的秩为4，显然该线性方程无解。

那么我们继续考虑使用三次函数进行插值同样让边缘尽量平滑有：

$$
\begin{bmatrix}
1 & 1 & 1 & 1 \\
8 & 4 & 2 & 1 \\
3 & 2 & 1 & 0 \\
12 & 4 & 1 & 0
\end{bmatrix}
\begin{bmatrix}
a \\
b \\
c \\
d
\end{bmatrix}
=
\begin{bmatrix}
f(1) \\
f(2) \\
(f(2)-f(0))/2 \\
(f(3)-f(1))/2
\end{bmatrix}
$$

这样必然有解，一般地对于样本 $\{Q_{-1},Q_{0},Q_{1},Q_{2}\}$ ，对于我们希望在区间 $(0,1)$ 插值，考虑三次函数 $f(u)=a_3u^3+a_2u^2+a_1u+a_0$ ，那么有：

$$
\begin{aligned}
& & \begin{cases}
f(0)=Q_{0}=a_0 \\
f(1)=Q_{1}=a_3+a_2+a_1+a_0 \\
f'(0)=\frac{Q_{1}-Q_{-1}}{2}=a_1 \\
f'(1)=\frac{Q_{2}-Q_{0}}{2}=3a_3+2a_2+a_1
\end{cases} \\
& \Rightarrow & \begin{bmatrix}
0 & 0 & 0 & 1 \\
1 & 1 & 1 & 1 \\
0 & 0 & 1 & 0 \\
3 & 2 & 1 & 0
\end{bmatrix}
\begin{bmatrix}
a_3 \\ 
a_2 \\
a_1 \\
a_0
\end{bmatrix}  
= 
\begin{bmatrix}
Q_0 \\ 
Q_1 \\ 
(Q_1-Q_{-1})/2 \\
(Q_2-Q_0)/2
\end{bmatrix} \\ 
& \Rightarrow & \mathbf{A}=\begin{bmatrix}
a_3 \\ 
a_2 \\
a_1 \\
a_0
\end{bmatrix}
= 
\begin{bmatrix}
2 & -2 & 1 & 1 \\
-3 & 3 & -2 & -1 \\
0 & 0 & 1 & 0 \\
1 & 0 & 0 & 0 
\end{bmatrix}
\begin{bmatrix}
Q_0 \\ 
Q_1 \\ 
(Q_1-Q_{-1})/2 \\
(Q_2-Q_0)/2
\end{bmatrix} \\ 
&  & =
\begin{bmatrix}
2 & -2 & 1 & 1 \\
-3 & 3 & -2 & -1 \\
0 & 0 & 1 & 0 \\
1 & 0 & 0 & 0 
\end{bmatrix}
\begin{bmatrix}
0 & 1 & 0 & 0 \\
0 & 0 & 1 & 0 \\
-0.5 & 0 & 0.5 & 0 \\
0 & -0.5 & 0 & 0.5 
\end{bmatrix}
\begin{bmatrix}
Q_{-1} \\ 
Q_0 \\
Q_1 \\ 
Q_2
\end{bmatrix} \\
& \Rightarrow & \mathbf{A}=
\begin{bmatrix}
-0.5 & 1.5 & -1.5 & 0.5 \\
1 & -2.5 & 2 & -0.5 \\
-0.5 & 0 & 0.5 & 0 \\
0 & 1 & 0 & 0 
\end{bmatrix}
\begin{bmatrix}
Q_{-1} \\ 
Q_0 \\
Q_1 \\ 
Q_2
\end{bmatrix}
\end{aligned}
$$

也就是最终插值函数为：

$$
f(u)= 
\underbrace{
\begin{bmatrix} u^3 & u^2 & u & 1 \end{bmatrix} 
}_{U}
\underbrace{
\begin{bmatrix} 
-0.5 & 1.5 & -1.5 & 0.5 \\
1.0 & -2.5 & 2.0 & -0.5 \\
-0.5 & 0 & 0.5 & 0 \\
0 & 1.0 & 0 & 0 
\end{bmatrix}
}_{M}
\underbrace{
\begin{bmatrix} 
Q_{-1} \\ Q_0 \\ Q_1 \\ Q_2 
\end{bmatrix}
}_{Q}
$$

这里的矩阵 $\mathbf{M}$ 就是 *Catmull-Rom* 基矩阵，之后在双三次插值中也会用到。

那么我们可以扩展到平面上的三次插值，考虑二元三次函数：

$$
\begin{aligned}
f(u,v)&= \sum_{i=0}^3\sum_{j=0}^3 a_{ij}u^iv^j \\
&= a_{00}+a_{01}v+a_{02}v^2+\cdots+a_{33}u^3v^3 \\
\end{aligned} \tag{*}
$$

这里的 $u,v\in[0,1)$ 同上，那么对于取到的点集

$$
\begin{matrix}
Q_{-1,-1} & Q_{0,-1} & Q_{1,-1} & Q_{2,-1} \\
Q_{-1,0} & \mathbf{Q_{0,0}} & \mathbf{Q_{1,0}} & Q_{2,0} \\
Q_{-1,1} & \mathbf{Q_{0,1}} & \mathbf{Q_{1,1}} & Q_{2,1} \\
Q_{-1,2} & Q_{0,2} & Q_{1,2} & Q_{2,2}
\end{matrix}
$$

这里Q的下标指的是相对整格点 $(i,j)$ 的偏移量，例如 $Q_{-1,-1}$ 也就是 `Q[i-1][j-1]` 这个点。那么对于区域 $u,v\in[0,1)$ 内的插值，我们希望这个三次函数在边界四个点 $(0,0),(0,1),(1,0),(1,1)$ 处尽量平滑，那么有：

- 边界点 $(0,0)$ 处
$$
\begin{cases}
f(0,0) = Q_{0,0} \\
f_x(0,0) = (Q_{1,0}-Q_{-1,0})/2 = \frac{\partial f}{\partial x} \mid_{(0,0)} \\
f_y(0,0) = (Q_{0,1}-Q_{0,-1})/2 = \frac{\partial f}{\partial y} \mid_{(0,0)} \\
f_{xy}(0,0) = (Q_{1,1}-Q_{1,-1}-Q_{-1,1}+Q_{-1,-1})/4 = \frac{\partial^2 f}{\partial x \partial y} \mid_{(0,0)}
\end{cases}
$$
- 边界点 $(0,1)$ 处
$$
\begin{cases}
f(0,1) = Q_{0,1} \\
f_x(0,1) = (Q_{1,1}-Q_{-1,1})/2 = \frac{\partial f}{\partial x} \mid_{(0,1)} \\
f_y(0,1) = (Q_{0,2}-Q_{0,0})/2 = \frac{\partial f}{\partial y} \mid_{(0,1)} \\
f_{xy}(0,1) = (Q_{1,2}-Q_{1,0}-Q_{-1,2}+Q_{-1,0})/4 = \frac{\partial^2 f}{\partial x \partial y} \mid_{(0,1)}
\end{cases}
$$
- 边界点 $(1,0)$ 处
$$
\begin{cases}
f(1,0) = Q_{1,0} \\
f_x(1,0) = (Q_{2,0}-Q_{0,0})/2 = \frac{\partial f}{\partial x} \mid_{(1,0)} \\
f_y(1,0) = (Q_{1,1}-Q_{1,-1})/2 = \frac{\partial f}{\partial y} \mid_{(1,0)} \\
f_{xy}(1,0) = (Q_{2,1}-Q_{2,-1}-Q_{0,1}+Q_{0,-1})/4 = \frac{\partial^2 f}{\partial x \partial y} \mid_{(1,0)}
\end{cases}
$$
- 边界点 $(1,1)$ 处
$$
\begin{cases}
f(1,1) = Q_{1,1} \\
f_x(1,1) = (Q_{2,1}-Q_{0,1})/2 = \frac{\partial f}{\partial x} \mid_{(1,1)} \\
f_y(1,1) = (Q_{1,2}-Q_{1,0})/2 = \frac{\partial f}{\partial y} \mid_{(1,1)} \\
f_{xy}(1,1) = (Q_{2,2}-Q_{2,0}-Q_{0,2}+Q_{0,0})/4 = \frac{\partial^2 f}{\partial x \partial y} \mid_{(1,1)}
\end{cases}
$$

如果我们直接使用高斯消元求解这16个系数，那么时间复杂度是 $O(16^3)$ 对于一帧图像来说还好，如果我们想要100FPS呢？对于单片机上处理实时视频流还是不够优的，所以我们需要找到一种更高效的方法。

我们想到之前一元三次插值的时候，求出了 $\mathbf{M}$ 这个矩阵，那么我们也可以考虑使用这个矩阵进行线性组合，由于二元的三次函数必然由两个独立一元的三次函数组合而成，我们记：

$$
\begin{aligned}
f(u,v)&= \sum_{i=0}^3\sum_{j=0}^3 a_{ij}u^iv^j \\
&= 
\underbrace{
\begin{bmatrix}  u^3 & u^2 & u & 1 \end{bmatrix} 
}_{\mathbf{U}} 
\underbrace{
\begin{bmatrix} 
a_{00} & a_{01} & a_{02} & a_{03} \\ 
a_{10} & a_{11} & a_{12} & a_{13} \\ 
a_{20} & a_{21} & a_{22} & a_{23} \\ 
a_{30} & a_{31} & a_{32} & a_{33} 
\end{bmatrix}
}_{\mathbf{A}} 
\underbrace{
\begin{bmatrix} v^3 \\ v^2 \\ v \\ 1 \end{bmatrix} \\  
}_{\mathbf{V}} \\ 
& = \mathbf{UAV}
\end{aligned}
$$

考虑需要样本点矩阵 $\mathbf{Q}$ ：

$$
\mathbf{Q} = \begin{bmatrix}
Q_{-1,-1} & Q_{-1,0} & Q_{-1,1} & Q_{-1,2} \\
Q_{0,-1} & Q_{0,0} & Q_{0,1} & Q_{0,2} \\
Q_{1,-1} & Q_{1,0} & Q_{1,1} & Q_{1,2} \\
Q_{2,-1} & Q_{2,0} & Q_{2,1} & Q_{2,2}
\end{bmatrix}
$$

我们进行两次一维立方插值（类似之前的双线性插值）:
- 在 $u$ 方向，对于矩阵 $\mathbf{Q}$ 的每一列利用 $(*)$ 式有矩阵 $\mathbf{R}(u)=U\cdot M \cdot Q$ （这里对Q的每一列插值，那么结果矩阵R就是 $1 \times 4$ 的行矩阵）
- 然后在 $v$ 方向，对这个行矩阵 $\mathbf{R}(u)$ 进行一次插值，使其变成一条平滑的曲线，首先需要将 $\mathbf{R}(u)$ 转置得 $\mathbf{R}^T(u)$，然后对 $\mathbf{R}^T(u)$ 进行插值，得到:
$$
\begin{aligned}
f(u,v)&=V^T\cdot M \cdot R(u)^T \\
&= V^T\cdot M \cdot U^T \cdot M^T \cdot Q^T \\
\end{aligned}
$$

由于 $f(u,v)$ 是个标量，其转置的结果等于其本身，所以有：

$$
\begin{aligned}
f(u,v) &=(V^T\cdot M \cdot U^T \cdot M^T \cdot Q^T)^T \\
&= (U^T)^T \cdot (M^T)^T \cdot (Q^T)^T \cdot M^T \cdot (V^T)^T \\
&= U \cdot M \cdot Q \cdot M^T \cdot V 
\end{aligned} \tag{**}
$$

终于，我们得到了一个时间复杂度为 $O(2\cdot 4^3)$ 的插值方法，已经十分高效而且平滑了

```python
import numpy as np

def Bicubic(x,y,a,B):
  if x<0 or x>=7*a or y<0 or y>=7*a:
    return 0.0
  i, j = int(x/a), int(y/a) 
  u, v = x/a-i, y/a-j
  Q = np.zeros([4, 4])
  for r in range(4):
    for c in range(4):
      # 这里边缘处理直接取最近的点
      rr = min(max(i-1+r, 0), 7)
      cc = min(max(j-1+c, 0), 7)
      Q[r,c] = B[rr,cc]
  M = np.array([
    [-0.5, 1.5, -1.5, 0.5],
    [1, -2.5, 2, -0.5],
    [-0.5, 0, 0.5, 0],
    [0, 1, 0, 0]
  ])
  U = np.array([u**3, u**2, u, 1])
  V = np.array([v**3, v**2, v, 1])
  return U @ M @ Q @ M.T @ V
```

但是注意到这个双三次插值需要整整16个点才能得到一个 $u,v\in[0,1]$ 的光滑函数，我们采样点只有 $8 \times 8$ 最终真正得到插值的只有中间 $6 \times 6$ 个点，太亏。

我们考虑在二维空间上的一个基函数 $h(x,y)$ 那么有 $n$ 个离散的样本点就可以给这个基函数乘上独立的权 $w$ ，然后再线性组合，

$$
f(x,y)=\sum_{i=1}^{n}w_ih(x,y)=h(x,y)\sum_{i=1}^{n}w_i
$$

但是这样会发生这样的问题，基函数由于分配律可以提出来，则没有局部的性质，仅仅是基函数成上了个系数。

我们设想每个样本点的周围都具有和这个样本点类似的性质，也就是考虑所有点 $(x,y)$ 其到某一固定样本点的距离为 $r$ ，都有一样的性质 $\varphi(r)$ 。我们固定点 $(x,y)$ 其周围有 $n$ 个固定的样本点，那么其具有的性质就是周围所有样本点的性质的带权叠加，即

$$
\begin{aligned}
f(x,y)&=\sum_{i=1}^{n} w_i \varphi \left ( r(x,y,x_i,y_i) \right ) \\ 
&= \sum_{i=1}^{n} w_i \varphi(\sqrt{(x-x_i)^2+(y-y_i)^2})
\end{aligned}
$$

这个基函数就是著名的径向基函数*RBF* ，非常适合物理模型的插值，可以变成无限广度的函数，而且每个样本点都是有效点，都在曲面上。下面是一些常见的基函数：

- $e^{-(\varepsilon r)^2}$ 高斯核
  - 无穷阶可导（极度平滑），具有强烈的局部性
  - 参数 $\varepsilon$ 可以调控形状，越大图形越尖，越小图形越平滑，或者说 $\varepsilon$ 越大较远的样本点对其影响越小，距离近的样本点影响越大，也就是图像越陡峭。
  - 常用于物理场平滑重建、RBF 神经网络
- $\sqrt{1+(\varepsilon r)^2}$ 多二次项 *MQ* 
  - 全局性函数，随着 $r$ 增大而增大。它并不像高斯核那样向 0 衰减
  - 常用于稀疏采样点集的曲面拟合，气象学、电磁学、地理学建模都有应用
- $\frac{1}{\sqrt{1+(\varepsilon r)^2}}$ 逆多二次项 
  - 类似于高斯核，也是向 0 衰减的，但衰减速度比高斯核慢
  - 常用于神经网络的激活函数，具有良好的正则化效果
- $r^2\ln(r)$ 薄板Spline
  - 它的物理含义是使弹性薄板的弯曲能量最小化
  - 没有参数 $\varepsilon$ 即不用像前几个那样纠结该参数的具体取值问题
  - 图像配准、医学影像处理

当然使用最简单的圆锥也行 $\varphi(r)=ar$ 就是结果不太好，而且对于物理场的建模来说这个二阶导就已经不存在了，损失了很多信息。

确定了基函数之后，就需要联系这64个样本点，将这64个坐标和值带入函数，解这个线性方程组得到每个权 $w_i$ 即可。

如此我们可以用双立方插值或者基函数为多二次项的径向函数插值，使得我们采样的离散点变成连续的平面，方便我们做后面的处理。

```python
import numpy as np

class MQFrameInterpolator:
    def __init__(self, a, epsilon=None):
        """
        预处理传感器坐标矩阵的逆
        """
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
        """
        针对当前帧的 8x8 读数计算权重
        B_sensor_output: 可以是 (8, 8)，也可以是 (8, 8, 3) 对应 Bx, By, Bz
        """
        # 将矩阵打平 
        B_flat = B_sensor_output.reshape(64, -1)
        self.weights = self.A_inv @ B_flat

    def query(self, x, y):
        if self.weights is None:
            raise ValueError("Weights have not been calculated")
        p = np.array([x, y])
        dis = np.sqrt(np.sum((p - self.sensor_pts)**2, axis=1))
        varphi = np.sqrt(1 + (self.eps * dis)**2)
        # 如果update时输入的是矢量，这里返回的也是矢量 [Bx, By, Bz]
        res = varphi @ self.weights
        return res if res.size > 1 else res.item()
```

![3InterpolationsCompare](img\3InterpolationsCompare.png)

如图，这是前面提到三个不同的插值法的对比（无效的点不会显示，比如双立方插值有效的点只有6*6），可以看到双线性插值的曲面看起来十分锋利（特别是边缘），双三次插值虽然很平滑，但是由于边缘的构建需要二阶差分，会损失周围两圈的点，RBF效果最好，目前没找到缺点。

### 电流

我们知道电流密度和磁场强度有如下关系（即安培环路定理）：

$$
\begin{aligned}
 & \oint _{\mathbb {C} }\mathbf {B} \cdot \mathrm {d} {\boldsymbol {\ell }}=\mu _{0}I \\
& \mathbf{J}=\frac{1}{\mu_0}\nabla \times \mathbf{B} \ \ (\text{only in}\nabla \cdot \mathbf{B}=0)
\end{aligned} 
$$

我们取样本的每一帧插值得到的B当然是不含时间的，利用其微分形式，取正交分量有：

$$
J_x = \frac{1}{\mu_0} \left( \frac{\partial B_z}{\partial y} - \frac{\partial B_y}{\partial z} \right) \\ 
J_y = \frac{1}{\mu_0} \left( \frac{\partial B_x}{\partial z} - \frac{\partial B_z}{\partial x} \right) \\ 
J_z = \frac{1}{\mu_0} \left( \frac{\partial B_y}{\partial x} - \frac{\partial B_x}{\partial y} \right)
$$

由于我们这个系统采样结果是在平面上，不具有 $z$ 轴的数据，那么我们只能得到 $J_z$ z方向的电流密度，无法直接求出 $\frac{\partial B_y}{\partial z}$ 和 $\frac{\partial B_x}{\partial z}$ 。  

我们考虑能不能把对z的偏导去除，或者使用变换绕过这个问题。

#### **无限大电流片近似**

如果是使用一个PCB板，**紧紧贴在**该传感器平面上，由于在PCB板上的电流几乎是在平面上流动的，那么可以将其近似为一个无限大电流薄片，我们利用安培回路定理，选取一个跨越电流平面的回路（垂直电流方向），有：

$$
\oint _{\mathbb {C} }\mathbf {B} \cdot \mathrm {d} {\boldsymbol {\ell }}=\mu _{0}I_0 
$$

然后对于面电流，穿过该回路的电流就是xy平面上某个方向的面电流（密度）$\mathbf{K}$ 乘上回路宽度 $d$ ：

$$
I_0=\mathbf{K}d
$$

由于对称性，该电流薄片上表面的磁感应强度 $B_1$ 和下表面的磁感应强度 $B_2$ 大小相等、方向相反，那么有：

$$
\begin{aligned}
& & B_1d-(-B_2d)=\mu _{0}Kd \\
& \Rightarrow & B_{xy}=B_1=B_2=\frac{\mu _{0}K}{2} \\ 
& \Rightarrow & \mathbf{K}=\frac{2B_{xy}}{\mu _{0}}
\end{aligned}
$$

考虑方向，磁场 $\mathbf{B}$、面电流 $\mathbf{K}$ 和平面法向量 $\hat{n}$（这里指从电流指向传感器的方向，即 $+\hat{z}$）三者的方向遵循右手定则。那么有：

$$
\begin{aligned}
& & \hat{n} \times (\mathbf{B}_1 - \mathbf{B}_2) = \mu_0 \mathbf{K}\\
& \Rightarrow & \hat{n} \times 2\mathbf{B} = \mu_0 \mathbf{K} \\
&  \Rightarrow & \mathbf{K} = \frac{2}{\mu_0} \hat{n} \times \mathbf{B} \\
& \Rightarrow & \mathbf{K} = \frac{2}{\mu_0} 
\begin{vmatrix} 
\hat{i} & \hat{j} & \hat{k} \\ 
0 & 0 & 1 \\ 
B_x & B_y & 0 
\end{vmatrix} \\
& &  = \frac{2}{\mu_0} (-B_y \hat{i} + B_x \hat{j} )
\end{aligned}
$$

简洁地，
- $x$ 方向的电流 $K_x \propto -B_y$
- $y$ 方向的电流 $K_y \propto B_x$

#### **变换**

上面近似成电流片，对PCB距离传感器平面的距离要求十分高，如果距离远1mm就可能磁场在空气中发散到无法检测了。这里参考以下论文：

- [Using a magnetometer to image a two-dimensional current distribution](https://www.vanderbilt.edu/lsp/documents/jap-roth-using-89.pdf?utm_source)
- [Fourier-based magnetic induction tomography for mapping resistivity](https://pmc.ncbi.nlm.nih.gov/articles/PMC3033871/pdf/JAPIAU-000109-014701_1.pdf)

这里就不仔细推导过程（~~实际上是因为自己水平不行~~），直接给出结论：

- 对于垂直分量 $B_z$ ，在频域中的反演公式为：
$$
J_x(k_x, k_y) = \frac{i k_y}{k} \cdot \frac{2}{\mu_0} \cdot e^{kd} \cdot B_z(k_x, k_y) \\ 
J_y(k_x, k_y) = \frac{-i k_x}{k} \cdot \frac{2}{\mu_0} \cdot e^{kd} \cdot B_z(k_x, k_y)
$$

其中：
- $k = \sqrt{k_x^2 + k_y^2}$ 是空间角频率
- $d$ 是传感器平面到电流平面（PCB走线层）的垂直距离
- $e^{kd}$ 是高度补偿因子。它补偿了磁场随距离增加而发散的效应


具体地，如果我们要从 $B_z(x,y)$ 中得到 $J_x(x,y)$ 和 $J_y(x,y)$ ，那么做以下步骤：

1. 对于已经做好RBF插值的 $B_z(x, y)$ 做傅里叶变换换到频域 $$B_z(k_x, k_y) = \mathcal{F}_{2D}\{B_z(x, y)\}$$
2. 在计算 $J_x, J_y$ 时，公式中的 $e^{kd}$ 随着频率 $k$ 的增大呈指数级增长。这会放大高频噪声，导致图像出现乱七八糟的条纹。论文中建议使用一个低通滤波器（如 Hamming 窗或高斯窗）截断高频成分。然后计算 $J$
3. 将计算好的 $J_x, J_y$ 做逆傅里叶变换换回空域 $$J_x(x, y) = \mathcal{F}_{2D}^{-1}\{J_x(k_x, k_y)\} \\ J_y(x, y) = \mathcal{F}_{2D}^{-1}\{J_y(k_x, k_y)\}$$

**注意**：测量结果对 $d$ 非常敏感，在代码中，这个参数需要是 `PCB` 铜层到 `QMC6309` 感应中心（芯片内部）的物理距离

# 仿真

我做了个简单的py程序仿真，可以参考 `loop_field_simulation.py` ，这里只简单说明一下电路（以下单位都是mm）：

1. 在 $xOy \ , \ z=0$ 平面有之前写的坐标3D磁传感器，间距为a（默认5mm），默认8行8列
2. 在 $xOy \ , \ z=5$ 平面有电流线圈，线圈中心为 $(17.5, 17.5)$ ，半径为10mm，线圈方程为 $|x|+|y|=10$ ，逆时针电流为10mA

其仿真结果如下：

我使用 $16\times 16$ 的采样点和RBF插值，下图左边是传感器采样点插值结果，右图是物理计算结果，效果十分好

![bx_comparison](img\bx_comparison.png)

![bx_heatmap_comparison](img\bx_heatmap_comparison.png)

然后我们考虑一下电流回路到传感器平面的距离影响，这里我使用 $8\times 8$ 的采样点，计算距离区间在 $(1,20]$ 的图像差距，可以看到3到5mm的效果较好

![z_sweep_image_distance_statistics](img\z_sweep_image_distance_statistics.png)

接着我又考虑了采样点数的影响，下图1是 $8\times 8$ 的采样点，下图2是 $16\times 16$ 的采样点，可以看到采样点数越多，插值效果越好，但是我们的项目做不到 $16\times 16$ 的采样点（~~主要是没钱~~），之后可能选择用个舵机+滑轨移动多次采样后累加结果。

![current_density_comparison_8x8](img\current_density_comparison_8x8.png)

![current_density_comparison_16x16](img\current_density_comparison_16x16.png)

![current_density_comparison_64x64](img\current_density_comparison_16x16.png)

上面最后一张图片是 $64\times 64$ 的采样点，可以看到采样点数越多，傅里叶变换和反演后对电流的扫描并不会越来越好，特别是和参考电流回路的电流相比，该传感器计算后的结果未免太平滑了，丢失了很多高频信息。

这里我先做了个SNR信噪比估计，发现该模型只有 96dB 看起来十分干净（毕竟是仿真），边角不够锐，并不是因为算法被噪声干扰了，而是因为代表**锐利边角**的高频空间信息，在 $z=5\text{mm}$ 的物理距离传播中，已经衰减得连 95 dB 的干净环境都拯救不回来。

在频域中，补偿高度 $z$ 的反演算子是 $e^{kz}$，其中 $k$ 是空间频率。对于网格间距 $a = 0.675\text{mm}$，所能解析的最大空间频率（奈奎斯特极限）大约是 $k_{max} = \pi / a \approx 4654 \text{ rad/m}$。当高度 $z = 5\text{mm}$ 时，对于最高频的边角细节，磁场的物理衰减是：

$$
e^{-k_{max} z} = e^{-4654 \times 0.005} = e^{-23.27} \approx 7.8 \times 10^{-11}
$$

这意味着，走线边角的真实高频信号，到达传感器时已经被缩小了 $10^{10}$ 倍！即便你的全局 SNR 高达 95 dB（噪声功率约为信号的 $10^{-9.5}$），那些最极端的边角信号也已经沉没在了数值噪声或浮点误差的基底之下。

下面我们尝试使用更合理的局部的SNR构建 Wiener 因子，

$$
W(k) = \frac{e^{kz}}{1 + \frac{1}{\alpha(k_x, k_y)} e^{2kz}}
$$

这里 $\alpha(k_x, k_y)$ 为一个随 $(k_x, k_y)$ 动态变化的矩阵 ：

$$
\alpha(k_x, k_y) = \frac{S_{noise}(k_x, k_y)}{S_{signal}(k_x, k_y)}
$$

具体地，

$$
\mathbf{\alpha} = \begin{bmatrix}
\frac{S_{noise}(-k_m, -k_m)}{S_{signal}(-k_m, -k_m)} & \dots & \frac{S_{noise}(-k_m, 0)}{S_{signal}(-k_m, 0)} & \dots & \frac{S_{noise}(-k_m, k_m)}{S_{signal}(-k_m, k_m)} \\
\vdots & \ddots & \vdots & \ddots & \vdots \\
\frac{S_{noise}(0, -k_m)}{S_{signal}(0, -k_m)} & \dots & \frac{S_{noise}(0, 0)}{S_{signal}(0, 0)} & \dots & \frac{S_{noise}(0, k_m)}{S_{signal}(0, k_m)} \\
\vdots & \ddots & \vdots & \ddots & \vdots \\
\frac{S_{noise}(k_m, -k_m)}{S_{signal}(k_m, -k_m)} & \dots & \frac{S_{noise}(k_m, 0)}{S_{signal}(k_m, 0)} & \dots & \frac{S_{noise}(k_m, k_m)}{S_{signal}(k_m, k_m)}
\end{bmatrix}
$$


这里 $S(k_x,k_y)$ 表示功率谱密度：
- 对于分母的 $S_{signal}(k_x, k_y)$ 信号功率密度，就是对插值后的 $B_z$ 矩阵做二维 FFT，然后取模的平方: $$S_{signal}(k_x, k_y) = |\mathcal{F}_{2D}\{B_z(x, y)\}|^2$$
- 对于分子的 $S_{noise}(k_x, k_y)$ 噪声功率密度，包括传感器的热噪声、ADC 的量化噪声、以及作RBF插值时引入的数值噪声。但是对于仿真来说，这里采取在所有频率上的分布是均匀的白噪声，即 $$\mathbf{S}_{noise} = \sigma^2_{noise} \cdot \mathbf{1}_{N \times N}$$

针对 `64×64`、`a=0.675mm`、回路高度 `z=5mm` 的仿真，我们额外测试了基于局部频带 `SNR` 的经验 Wiener 反演，并对不同的 `beta` 参数做了扫描。结论是：在当前这个高信噪比、纯仿真的环境里，加入 Wiener 滤波并没有带来实质性的改善，最佳结果对应的 `beta` 已经退化到了非常小的量级，视觉上和不加 Wiener 的结果几乎没有区别。

这说明目前边角不够锐利的主要原因，并不是随机噪声，而是高频空间信息在 `z=5mm` 的传播过程中发生了显著衰减。也就是说，瓶颈更偏向物理上的高频丢失，以及采样/插值阶段对高频细节的抹平，而不是反演端缺少一个更强的滤波器。

因此目前代码中先不启用 Wiener 滤波和单独的 `SNR` 估计逻辑，后续等到实物测试阶段，再结合真实传感器噪声、ADC 量化误差和布线寄生效应重新评估这个问题会更有意义。

![wiener_beta_sweep_statistics.png](img\wiener_beta_sweep_statistics.png)


# 电路图

![circuit](img\SCH_Sensor_matrix_1-P1_2026-04-30.png)

这个是作为测试样本的电路图，完整的原理图类似，就是叠叠乐。但如此堆叠需要8个I2C多路复用（TCA9548APWR的三位地址编码刚刚好），和多个I2C总线（RP2040的IO够用）的连接，而且传感器有对走线比较敏感，画出这个PCB还是比较难的，后续再更新。