// Display length in mm: 50 uT gives 2.7 mm, with a smooth limit below the 6 mm probe pitch.
export function arrowLength(magnitude) {
  return 5.4 * (magnitude / (magnitude + 50));
}
