# Simulation

`loop_field_simulation.py` simulates the magnetic field on the `z=0` sensor plane from a diamond loop placed at `z=20 mm`, samples it with an `8x8` 3-axis sensor array, reconstructs `Bx/By/Bz` with MQ RBF interpolation, and inverts `Bz` into a 2D current map.

Default assumptions:

- Sensor pitch `a = 5 mm`
- Loop current `I = 10 mA`
- Loop center `(17.5 mm, 17.5 mm, 20 mm)`
- Diamond loop `|x-17.5| + |y-17.5| = 10` in millimetres
- Current inversion distance `d = 0.275 mm`
- Internal computation uses SI units only

Run:

```powershell
python simulation/loop_field_simulation.py
```

Useful override example:

```powershell
python simulation/loop_field_simulation.py --sensor-spacing-mm 4 --grid-points 141 --samples-per-edge 400
```
