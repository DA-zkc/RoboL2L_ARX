// Kept on the station so a missing model or Runtime cannot hide recovery advice.
import catalog from "./manual-errors.json" with { type: "json" };
const rules = catalog.rules.map(([pattern, step]) => [
  new RegExp(pattern),
  step,
]);
export function nextStep(issue) {
  const raw =
    (typeof issue === "string"
      ? issue
      : issue?.code || issue?.category || issue?.message) || "";
  const key = String(raw)
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .slice(0, 1000);
  return rules.find(([pattern]) => pattern.test(key))?.[1] || catalog.fallback;
}
