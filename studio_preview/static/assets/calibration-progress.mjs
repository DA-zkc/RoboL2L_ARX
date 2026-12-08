// Workstation guidance from docs/arx-calibration.md. This does not gate Solve.
const minimum = 12;
export const sampleGuidance = `Recommended minimum: ${minimum} distinct poses per arm (${2 * minimum} total). Aim for 16–20 per arm, tilting around different axes.`;
export function sampleProgress(count) {
  const remaining = minimum - count;
  return `${count} saved · ${remaining > 0 ? remaining + " more to reach " + minimum : "recommended minimum reached"}`;
}
