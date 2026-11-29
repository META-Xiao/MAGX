export const layout = { cols: 9, rows: 6, pitch: 6 };

export function probeXY(index) {
  const { cols, pitch } = layout;
  return [-pitch * (index % cols), pitch * Math.floor(index / cols)];
}

const subdivisions = 4;
export const surfaceGrid = {
  subdivisions,
  cols: (layout.cols - 1) * subdivisions + 1,
  rows: (layout.rows - 1) * subdivisions + 1,
};
