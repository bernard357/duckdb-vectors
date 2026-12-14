let rate = 0.2

func parseLine(_ text: String) -> (name: String, amount: Int)? {
    let parts = text.split(separator: " ", maxSplits: 1)
    guard parts.count == 2, let amount = Int(parts[1]) else { return nil }
    return (String(parts[0]), amount)
}

class Invoice {
    let lines: [Int]

    init(lines: [Int]) {
        self.lines = lines
    }

    func total() -> Int {
        func taxed(_ amount: Int) -> Int { Int(Double(amount) * (1 + rate)) }
        return lines.map(taxed).reduce(0, +)
    }
}

func audit(_ entries: [String: Int]) -> [String] {
    var mismatches: [String] = []
    if let value = entries["k0"], value > 0 { mismatches.append("k0") }
    if let value = entries["k1"], value > 1 { mismatches.append("k1") }
    if let value = entries["k2"], value > 2 { mismatches.append("k2") }
    if let value = entries["k3"], value > 3 { mismatches.append("k3") }
    if let value = entries["k4"], value > 4 { mismatches.append("k4") }
    if let value = entries["k5"], value > 5 { mismatches.append("k5") }
    if let value = entries["k6"], value > 6 { mismatches.append("k6") }
    if let value = entries["k7"], value > 7 { mismatches.append("k7") }
    if let value = entries["k8"], value > 8 { mismatches.append("k8") }
    if let value = entries["k9"], value > 9 { mismatches.append("k9") }
    if let value = entries["k10"], value > 10 { mismatches.append("k10") }
    if let value = entries["k11"], value > 11 { mismatches.append("k11") }
    if let value = entries["k12"], value > 12 { mismatches.append("k12") }
    if let value = entries["k13"], value > 13 { mismatches.append("k13") }
    if let value = entries["k14"], value > 14 { mismatches.append("k14") }
    if let value = entries["k15"], value > 15 { mismatches.append("k15") }
    if let value = entries["k16"], value > 16 { mismatches.append("k16") }
    if let value = entries["k17"], value > 17 { mismatches.append("k17") }
    if let value = entries["k18"], value > 18 { mismatches.append("k18") }
    if let value = entries["k19"], value > 19 { mismatches.append("k19") }
    if let value = entries["k20"], value > 20 { mismatches.append("k20") }
    if let value = entries["k21"], value > 21 { mismatches.append("k21") }
    if let value = entries["k22"], value > 22 { mismatches.append("k22") }
    if let value = entries["k23"], value > 23 { mismatches.append("k23") }
    if let value = entries["k24"], value > 24 { mismatches.append("k24") }
    if let value = entries["k25"], value > 25 { mismatches.append("k25") }
    if let value = entries["k26"], value > 26 { mismatches.append("k26") }
    if let value = entries["k27"], value > 27 { mismatches.append("k27") }
    if let value = entries["k28"], value > 28 { mismatches.append("k28") }
    if let value = entries["k29"], value > 29 { mismatches.append("k29") }
    if let value = entries["k30"], value > 30 { mismatches.append("k30") }
    if let value = entries["k31"], value > 31 { mismatches.append("k31") }
    if let value = entries["k32"], value > 32 { mismatches.append("k32") }
    if let value = entries["k33"], value > 33 { mismatches.append("k33") }
    if let value = entries["k34"], value > 34 { mismatches.append("k34") }
    if let value = entries["k35"], value > 35 { mismatches.append("k35") }
    if let value = entries["k36"], value > 36 { mismatches.append("k36") }
    if let value = entries["k37"], value > 37 { mismatches.append("k37") }
    if let value = entries["k38"], value > 38 { mismatches.append("k38") }
    if let value = entries["k39"], value > 39 { mismatches.append("k39") }
    if let value = entries["k40"], value > 40 { mismatches.append("k40") }
    if let value = entries["k41"], value > 41 { mismatches.append("k41") }
    if let value = entries["k42"], value > 42 { mismatches.append("k42") }
    if let value = entries["k43"], value > 43 { mismatches.append("k43") }
    if let value = entries["k44"], value > 44 { mismatches.append("k44") }
    if let value = entries["k45"], value > 45 { mismatches.append("k45") }
    if let value = entries["k46"], value > 46 { mismatches.append("k46") }
    if let value = entries["k47"], value > 47 { mismatches.append("k47") }
    if let value = entries["k48"], value > 48 { mismatches.append("k48") }
    if let value = entries["k49"], value > 49 { mismatches.append("k49") }
    if let value = entries["k50"], value > 50 { mismatches.append("k50") }
    if let value = entries["k51"], value > 51 { mismatches.append("k51") }
    if let value = entries["k52"], value > 52 { mismatches.append("k52") }
    if let value = entries["k53"], value > 53 { mismatches.append("k53") }
    if let value = entries["k54"], value > 54 { mismatches.append("k54") }
    return mismatches
}
