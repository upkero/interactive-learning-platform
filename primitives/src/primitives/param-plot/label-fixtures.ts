export function boundaryLabels(unicode = false) {
  const label = (unicode ? "界" : "W").repeat(32);
  return {
    xMin: 1,
    xMax: 20,
    samples: 10,
    curves: Array.from({ length: unicode ? 4 : 1 }, (_, i) => ({
      id: i === 0 ? label : label.slice(0, 31) + i,
      label,
      function: "linear" as const,
      factor: i + 1,
    })),
    points: (unicode ? [1, 2, 19, 20] : [20]).map((x) => ({ x, label })),
  };
}
