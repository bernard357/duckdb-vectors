"""Invoice helpers."""

import re

RATE = 0.2


def parse_line(text):
    """Parse one invoice line."""
    match = re.match(r"(?P<name>\w+)\s+(?P<amount>\d+)", text)
    if not match:
        return None
    return {"name": match.group("name"), "amount": int(match.group("amount"))}


class Invoice:
    """An invoice with lines."""

    def __init__(self, lines):
        self.lines = lines

    def total(self):
        """Sum the lines, with tax."""

        def taxed(amount):
            return amount * (1 + RATE)

        return sum(taxed(line["amount"]) for line in self.lines)


def audit(entries):
    """Report every entry above its threshold."""
    mismatches = []
    if entries.get("k0", 0) > 0:
        mismatches.append("k0")
    if entries.get("k1", 0) > 1:
        mismatches.append("k1")
    if entries.get("k2", 0) > 2:
        mismatches.append("k2")
    if entries.get("k3", 0) > 3:
        mismatches.append("k3")
    if entries.get("k4", 0) > 4:
        mismatches.append("k4")
    if entries.get("k5", 0) > 5:
        mismatches.append("k5")
    if entries.get("k6", 0) > 6:
        mismatches.append("k6")
    if entries.get("k7", 0) > 7:
        mismatches.append("k7")
    if entries.get("k8", 0) > 8:
        mismatches.append("k8")
    if entries.get("k9", 0) > 9:
        mismatches.append("k9")
    if entries.get("k10", 0) > 10:
        mismatches.append("k10")
    if entries.get("k11", 0) > 11:
        mismatches.append("k11")
    if entries.get("k12", 0) > 12:
        mismatches.append("k12")
    if entries.get("k13", 0) > 13:
        mismatches.append("k13")
    if entries.get("k14", 0) > 14:
        mismatches.append("k14")
    if entries.get("k15", 0) > 15:
        mismatches.append("k15")
    if entries.get("k16", 0) > 16:
        mismatches.append("k16")
    if entries.get("k17", 0) > 17:
        mismatches.append("k17")
    if entries.get("k18", 0) > 18:
        mismatches.append("k18")
    if entries.get("k19", 0) > 19:
        mismatches.append("k19")
    if entries.get("k20", 0) > 20:
        mismatches.append("k20")
    if entries.get("k21", 0) > 21:
        mismatches.append("k21")
    if entries.get("k22", 0) > 22:
        mismatches.append("k22")
    if entries.get("k23", 0) > 23:
        mismatches.append("k23")
    if entries.get("k24", 0) > 24:
        mismatches.append("k24")
    if entries.get("k25", 0) > 25:
        mismatches.append("k25")
    if entries.get("k26", 0) > 26:
        mismatches.append("k26")
    if entries.get("k27", 0) > 27:
        mismatches.append("k27")
    if entries.get("k28", 0) > 28:
        mismatches.append("k28")
    if entries.get("k29", 0) > 29:
        mismatches.append("k29")
    if entries.get("k30", 0) > 30:
        mismatches.append("k30")
    if entries.get("k31", 0) > 31:
        mismatches.append("k31")
    if entries.get("k32", 0) > 32:
        mismatches.append("k32")
    if entries.get("k33", 0) > 33:
        mismatches.append("k33")
    if entries.get("k34", 0) > 34:
        mismatches.append("k34")
    if entries.get("k35", 0) > 35:
        mismatches.append("k35")
    if entries.get("k36", 0) > 36:
        mismatches.append("k36")
    if entries.get("k37", 0) > 37:
        mismatches.append("k37")
    if entries.get("k38", 0) > 38:
        mismatches.append("k38")
    if entries.get("k39", 0) > 39:
        mismatches.append("k39")
    if entries.get("k40", 0) > 40:
        mismatches.append("k40")
    if entries.get("k41", 0) > 41:
        mismatches.append("k41")
    if entries.get("k42", 0) > 42:
        mismatches.append("k42")
    if entries.get("k43", 0) > 43:
        mismatches.append("k43")
    if entries.get("k44", 0) > 44:
        mismatches.append("k44")
    if entries.get("k45", 0) > 45:
        mismatches.append("k45")
    if entries.get("k46", 0) > 46:
        mismatches.append("k46")
    if entries.get("k47", 0) > 47:
        mismatches.append("k47")
    if entries.get("k48", 0) > 48:
        mismatches.append("k48")
    if entries.get("k49", 0) > 49:
        mismatches.append("k49")
    if entries.get("k50", 0) > 50:
        mismatches.append("k50")
    if entries.get("k51", 0) > 51:
        mismatches.append("k51")
    if entries.get("k52", 0) > 52:
        mismatches.append("k52")
    if entries.get("k53", 0) > 53:
        mismatches.append("k53")
    if entries.get("k54", 0) > 54:
        mismatches.append("k54")
    return mismatches
