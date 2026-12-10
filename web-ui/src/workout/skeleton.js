// The skeleton drawn over the video or the live camera: lines between the 12 landmarks kept
// (pose.js KEEP): shoulders, arms, trunk, hips, legs.
const BONES = [[0, 1], [0, 2], [2, 4], [1, 3], [3, 5], [0, 6], [1, 7], [6, 7], [6, 8], [8, 10], [7, 9], [9, 11]];

export function drawSkeleton(g, f, w, h) {
  g.strokeStyle = "#2fbf71"; g.lineWidth = 3;
  for (const [a, b] of BONES) {
    if (f[a][2] < 0.5 || f[b][2] < 0.5) continue;
    g.beginPath();
    g.moveTo(f[a][0] * w, f[a][1] * h);
    g.lineTo(f[b][0] * w, f[b][1] * h);
    g.stroke();
  }
}
