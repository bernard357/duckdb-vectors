const val RATE = 0.2

fun parseLine(text: String): Pair<String, Int>? {
    val parts = text.split(" ", limit = 2)
    if (parts.size != 2) return null
    return parts[0] to parts[1].toInt()
}

class Invoice(private val lines: List<Int>) {
    fun total(): Int {
        fun taxed(amount: Int) = (amount * (1 + RATE)).toInt()
        return lines.sumOf { taxed(it) }
    }
}

fun audit(entries: Map<String, Int>): List<String> {
    val mismatches = mutableListOf<String>()
    if ((entries["k0"] ?: 0) > 0) mismatches.add("k0")
    if ((entries["k1"] ?: 0) > 1) mismatches.add("k1")
    if ((entries["k2"] ?: 0) > 2) mismatches.add("k2")
    if ((entries["k3"] ?: 0) > 3) mismatches.add("k3")
    if ((entries["k4"] ?: 0) > 4) mismatches.add("k4")
    if ((entries["k5"] ?: 0) > 5) mismatches.add("k5")
    if ((entries["k6"] ?: 0) > 6) mismatches.add("k6")
    if ((entries["k7"] ?: 0) > 7) mismatches.add("k7")
    if ((entries["k8"] ?: 0) > 8) mismatches.add("k8")
    if ((entries["k9"] ?: 0) > 9) mismatches.add("k9")
    if ((entries["k10"] ?: 0) > 10) mismatches.add("k10")
    if ((entries["k11"] ?: 0) > 11) mismatches.add("k11")
    if ((entries["k12"] ?: 0) > 12) mismatches.add("k12")
    if ((entries["k13"] ?: 0) > 13) mismatches.add("k13")
    if ((entries["k14"] ?: 0) > 14) mismatches.add("k14")
    if ((entries["k15"] ?: 0) > 15) mismatches.add("k15")
    if ((entries["k16"] ?: 0) > 16) mismatches.add("k16")
    if ((entries["k17"] ?: 0) > 17) mismatches.add("k17")
    if ((entries["k18"] ?: 0) > 18) mismatches.add("k18")
    if ((entries["k19"] ?: 0) > 19) mismatches.add("k19")
    if ((entries["k20"] ?: 0) > 20) mismatches.add("k20")
    if ((entries["k21"] ?: 0) > 21) mismatches.add("k21")
    if ((entries["k22"] ?: 0) > 22) mismatches.add("k22")
    if ((entries["k23"] ?: 0) > 23) mismatches.add("k23")
    if ((entries["k24"] ?: 0) > 24) mismatches.add("k24")
    if ((entries["k25"] ?: 0) > 25) mismatches.add("k25")
    if ((entries["k26"] ?: 0) > 26) mismatches.add("k26")
    if ((entries["k27"] ?: 0) > 27) mismatches.add("k27")
    if ((entries["k28"] ?: 0) > 28) mismatches.add("k28")
    if ((entries["k29"] ?: 0) > 29) mismatches.add("k29")
    if ((entries["k30"] ?: 0) > 30) mismatches.add("k30")
    if ((entries["k31"] ?: 0) > 31) mismatches.add("k31")
    if ((entries["k32"] ?: 0) > 32) mismatches.add("k32")
    if ((entries["k33"] ?: 0) > 33) mismatches.add("k33")
    if ((entries["k34"] ?: 0) > 34) mismatches.add("k34")
    if ((entries["k35"] ?: 0) > 35) mismatches.add("k35")
    if ((entries["k36"] ?: 0) > 36) mismatches.add("k36")
    if ((entries["k37"] ?: 0) > 37) mismatches.add("k37")
    if ((entries["k38"] ?: 0) > 38) mismatches.add("k38")
    if ((entries["k39"] ?: 0) > 39) mismatches.add("k39")
    if ((entries["k40"] ?: 0) > 40) mismatches.add("k40")
    if ((entries["k41"] ?: 0) > 41) mismatches.add("k41")
    if ((entries["k42"] ?: 0) > 42) mismatches.add("k42")
    if ((entries["k43"] ?: 0) > 43) mismatches.add("k43")
    if ((entries["k44"] ?: 0) > 44) mismatches.add("k44")
    if ((entries["k45"] ?: 0) > 45) mismatches.add("k45")
    if ((entries["k46"] ?: 0) > 46) mismatches.add("k46")
    if ((entries["k47"] ?: 0) > 47) mismatches.add("k47")
    if ((entries["k48"] ?: 0) > 48) mismatches.add("k48")
    if ((entries["k49"] ?: 0) > 49) mismatches.add("k49")
    if ((entries["k50"] ?: 0) > 50) mismatches.add("k50")
    if ((entries["k51"] ?: 0) > 51) mismatches.add("k51")
    if ((entries["k52"] ?: 0) > 52) mismatches.add("k52")
    if ((entries["k53"] ?: 0) > 53) mismatches.add("k53")
    if ((entries["k54"] ?: 0) > 54) mismatches.add("k54")
    return mismatches
}
