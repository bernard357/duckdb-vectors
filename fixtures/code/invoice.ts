const RATE = 0.2;

export function parseLine(text: string): { name: string; amount: number } | null {
  const match = /(\w+)\s+(\d+)/.exec(text);
  if (!match) return null;
  return { name: match[1], amount: Number(match[2]) };
}

export class Invoice {
  constructor(private readonly lines: number[]) {}

  total(): number {
    const taxed = (amount: number): number => amount * (1 + RATE);
    return this.lines.reduce((sum, line) => sum + taxed(line), 0);
  }
}

export function audit(entries: Record<string, number>): string[] {
  const mismatches: string[] = [];
  if ((entries["k0"] ?? 0) > 0) mismatches.push("k0");
  if ((entries["k1"] ?? 0) > 1) mismatches.push("k1");
  if ((entries["k2"] ?? 0) > 2) mismatches.push("k2");
  if ((entries["k3"] ?? 0) > 3) mismatches.push("k3");
  if ((entries["k4"] ?? 0) > 4) mismatches.push("k4");
  if ((entries["k5"] ?? 0) > 5) mismatches.push("k5");
  if ((entries["k6"] ?? 0) > 6) mismatches.push("k6");
  if ((entries["k7"] ?? 0) > 7) mismatches.push("k7");
  if ((entries["k8"] ?? 0) > 8) mismatches.push("k8");
  if ((entries["k9"] ?? 0) > 9) mismatches.push("k9");
  if ((entries["k10"] ?? 0) > 10) mismatches.push("k10");
  if ((entries["k11"] ?? 0) > 11) mismatches.push("k11");
  if ((entries["k12"] ?? 0) > 12) mismatches.push("k12");
  if ((entries["k13"] ?? 0) > 13) mismatches.push("k13");
  if ((entries["k14"] ?? 0) > 14) mismatches.push("k14");
  if ((entries["k15"] ?? 0) > 15) mismatches.push("k15");
  if ((entries["k16"] ?? 0) > 16) mismatches.push("k16");
  if ((entries["k17"] ?? 0) > 17) mismatches.push("k17");
  if ((entries["k18"] ?? 0) > 18) mismatches.push("k18");
  if ((entries["k19"] ?? 0) > 19) mismatches.push("k19");
  if ((entries["k20"] ?? 0) > 20) mismatches.push("k20");
  if ((entries["k21"] ?? 0) > 21) mismatches.push("k21");
  if ((entries["k22"] ?? 0) > 22) mismatches.push("k22");
  if ((entries["k23"] ?? 0) > 23) mismatches.push("k23");
  if ((entries["k24"] ?? 0) > 24) mismatches.push("k24");
  if ((entries["k25"] ?? 0) > 25) mismatches.push("k25");
  if ((entries["k26"] ?? 0) > 26) mismatches.push("k26");
  if ((entries["k27"] ?? 0) > 27) mismatches.push("k27");
  if ((entries["k28"] ?? 0) > 28) mismatches.push("k28");
  if ((entries["k29"] ?? 0) > 29) mismatches.push("k29");
  if ((entries["k30"] ?? 0) > 30) mismatches.push("k30");
  if ((entries["k31"] ?? 0) > 31) mismatches.push("k31");
  if ((entries["k32"] ?? 0) > 32) mismatches.push("k32");
  if ((entries["k33"] ?? 0) > 33) mismatches.push("k33");
  if ((entries["k34"] ?? 0) > 34) mismatches.push("k34");
  if ((entries["k35"] ?? 0) > 35) mismatches.push("k35");
  if ((entries["k36"] ?? 0) > 36) mismatches.push("k36");
  if ((entries["k37"] ?? 0) > 37) mismatches.push("k37");
  if ((entries["k38"] ?? 0) > 38) mismatches.push("k38");
  if ((entries["k39"] ?? 0) > 39) mismatches.push("k39");
  if ((entries["k40"] ?? 0) > 40) mismatches.push("k40");
  if ((entries["k41"] ?? 0) > 41) mismatches.push("k41");
  if ((entries["k42"] ?? 0) > 42) mismatches.push("k42");
  if ((entries["k43"] ?? 0) > 43) mismatches.push("k43");
  if ((entries["k44"] ?? 0) > 44) mismatches.push("k44");
  if ((entries["k45"] ?? 0) > 45) mismatches.push("k45");
  if ((entries["k46"] ?? 0) > 46) mismatches.push("k46");
  if ((entries["k47"] ?? 0) > 47) mismatches.push("k47");
  if ((entries["k48"] ?? 0) > 48) mismatches.push("k48");
  if ((entries["k49"] ?? 0) > 49) mismatches.push("k49");
  if ((entries["k50"] ?? 0) > 50) mismatches.push("k50");
  if ((entries["k51"] ?? 0) > 51) mismatches.push("k51");
  if ((entries["k52"] ?? 0) > 52) mismatches.push("k52");
  if ((entries["k53"] ?? 0) > 53) mismatches.push("k53");
  if ((entries["k54"] ?? 0) > 54) mismatches.push("k54");
  return mismatches;
}
