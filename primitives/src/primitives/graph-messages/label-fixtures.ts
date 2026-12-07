/** Boundary examples shared by Storybook and offline regressions. */
export function boundaryLabels(count: 2 | 8, unicode = false) {
  const nodes = Array.from({ length: count }, (_, index) => ({
    id: `${index}${(unicode ? "😀" : "W").repeat(31)}`,
    label: (unicode ? "Ж" : "W").repeat(32),
  }));
  return {
    nodes,
    edges: Array.from({ length: count === 2 ? 1 : count }, (_, index) => ({
      from: nodes[index].id,
      to: nodes[(index + 1) % count].id,
    })),
    messages: Array.from({ length: 20 }, (_, index) => ({
      from: nodes[index % count].id,
      to: nodes[(index + 1) % count].id,
      label: (unicode ? "😀" : "W").repeat(32),
      channelState: "open" as const,
    })),
  };
}
