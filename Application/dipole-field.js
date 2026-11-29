// Moment absorbs µ0/(4π). Positions are in mm, fields in µT.
export function dipoleField([x, y, z], { position: [mx, my, mz], moment: [a, b, c] }) {
  const dx = x - mx, dy = y - my, dz = z - mz;
  const r2 = dx * dx + dy * dy + dz * dz;
  const scale = 1 / (r2 * Math.sqrt(r2));
  const dot = 3 * (dx * a + dy * b + dz * c) / r2;
  return [(dot * dx - a) * scale, (dot * dy - b) * scale, (dot * dz - c) * scale];
}
