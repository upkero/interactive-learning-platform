// Keep the original samples in model space. Both SVG and canvas use this mesh.
type Point = [number, number, number];
const curves = (
  count: number,
  samples: number,
  point: (line: number, sample: number) => Point
) =>
  Array.from({ length: count }, (_, j) =>
    Array.from({ length: samples }, (_, n) => point(j, n))
  );
const torus = curves(67, 121, (j, n) => {
  const a = (j * Math.PI) / 33.5,
    u = (n * Math.PI) / 60;
  const radius = 64 + 21 * Math.cos(a);
  return [
    radius * Math.cos(u),
    radius * Math.sin(u),
    23 * Math.sin(a) + 18 * Math.sin(2 * u),
  ];
});
const spiral = curves(110, 45, (j, n) => {
  const v = n / 44,
    angle = j * 0.055 + v * 0.77;
  const r = (8 + j * 0.66) * (0.45 + 0.58 * Math.sin(v * 1.8));
  return [r * Math.cos(angle), r * Math.sin(angle), v];
});
const relief = curves(62, 61, (j, n) => {
  const row = -30 + 2 * Math.floor(j / 2);
  const x = j % 2 ? n - 30 : row,
    y = j % 2 ? row : n - 30;
  return [
    209 + (x - y) * 2,
    79 +
      (x + y) * 0.63 -
      61 * Math.exp(-((x - 4) ** 2 + (y + 4) ** 2) / 460) +
      7 * Math.sin(x / 11 + y / 15),
    x / 16 + y / 22,
  ];
});
export const meshes = [torus, spiral, relief];

export function projection(
  kind: number,
  phase: number,
  amplitude: number
): (point: Point, index: number) => [number, number] {
  const sway = amplitude * Math.sin(phase);
  if (kind === 0) {
    const yaw = sway * 0.24,
      pitch = amplitude * Math.sin(phase * 0.83) * 0.22;
    const c = Math.cos(yaw),
      s = Math.sin(yaw),
      cp = Math.cos(pitch),
      sp = Math.sin(pitch);
    return ([x, y, z]) => {
      const along = x * c - y * s,
        across = x * s + y * c;
      return [
        209 + along * 1.35 + (across * cp - z * sp) * 0.38,
        75 +
          (across * cp - z * sp) * 0.48 -
          (across * sp + z * cp) * 0.96 -
          along * 0.15,
      ];
    };
  }
  if (kind === 1) {
    // All ribs share the same 45 positions along their length.
    const twists = Array.from({ length: 45 }, (_, n) => {
      const v = n / 44,
        bend = sway * (v * v - 0.12) * 0.26,
        scale = 1 + sway * v * 0.075;
      return [Math.cos(bend) * scale, Math.sin(bend) * scale];
    });
    return ([x, y, v], n) => {
      const [c, s] = twists[n];
      return [
        209 + 1.55 * (x * c - y * s),
        76 + 0.79 * (x * s + y * c) - v * 11,
      ];
    };
  }
  return ([x, y, d]) => [x, y + amplitude * 6 * Math.sin(d - phase)];
}

export const staticMeshes = meshes.map((lines, kind) => {
  const project = projection(kind, 0, 0);
  return lines.map(
    (line) =>
      "M" +
      line
        .map((point, n) =>
          project(point, n)
            .map((x) => x.toFixed(2))
            .join(" ")
        )
        .join(" L")
  );
});
