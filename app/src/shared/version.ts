/** Versionen wie 2026.1227.51 (Release) oder 0.0.0-dev.12 (Entwickler-Build) vergleichen. */
export function parseVersion(v: string): { nums: number[]; pre: boolean } {
  const [main, pre] = v.replace(/^v/, "").split("-", 2);
  return { nums: main.split(".").map((n) => Number.parseInt(n, 10) || 0), pre: pre !== undefined };
}

/** > 0, wenn a neuer ist als b. Vorabversionen (mit „-“) gelten als älter als dieselbe Version ohne. */
export function compareVersions(a: string, b: string): number {
  const pa = parseVersion(a);
  const pb = parseVersion(b);
  for (let i = 0; i < Math.max(pa.nums.length, pb.nums.length); i++) {
    const d = (pa.nums[i] ?? 0) - (pb.nums[i] ?? 0);
    if (d !== 0) return d;
  }
  return Number(pb.pre) - Number(pa.pre);
}

export const isDevVersion = (v: string) => v.includes("-dev") || v === "0.0.0";
