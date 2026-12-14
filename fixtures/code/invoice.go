package invoice

import "strings"

const Rate = 0.2

type Invoice struct {
	Lines []int
}

func (i Invoice) Total() int {
	double := func(x int) int { return x * 2 }
	sum := 0
	for _, line := range i.Lines {
		sum += double(line)
	}
	return sum
}

func ParseLine(text string) (string, int, bool) {
	parts := strings.SplitN(text, " ", 2)
	if len(parts) != 2 {
		return "", 0, false
	}
	return parts[0], len(parts[1]), true
}

func Audit(entries map[string]int) []string {
	mismatches := []string{}
	if entries["k0"] > 0 {
		mismatches = append(mismatches, "k0")
	}
	if entries["k1"] > 1 {
		mismatches = append(mismatches, "k1")
	}
	if entries["k2"] > 2 {
		mismatches = append(mismatches, "k2")
	}
	if entries["k3"] > 3 {
		mismatches = append(mismatches, "k3")
	}
	if entries["k4"] > 4 {
		mismatches = append(mismatches, "k4")
	}
	if entries["k5"] > 5 {
		mismatches = append(mismatches, "k5")
	}
	if entries["k6"] > 6 {
		mismatches = append(mismatches, "k6")
	}
	if entries["k7"] > 7 {
		mismatches = append(mismatches, "k7")
	}
	if entries["k8"] > 8 {
		mismatches = append(mismatches, "k8")
	}
	if entries["k9"] > 9 {
		mismatches = append(mismatches, "k9")
	}
	if entries["k10"] > 10 {
		mismatches = append(mismatches, "k10")
	}
	if entries["k11"] > 11 {
		mismatches = append(mismatches, "k11")
	}
	if entries["k12"] > 12 {
		mismatches = append(mismatches, "k12")
	}
	if entries["k13"] > 13 {
		mismatches = append(mismatches, "k13")
	}
	if entries["k14"] > 14 {
		mismatches = append(mismatches, "k14")
	}
	if entries["k15"] > 15 {
		mismatches = append(mismatches, "k15")
	}
	if entries["k16"] > 16 {
		mismatches = append(mismatches, "k16")
	}
	if entries["k17"] > 17 {
		mismatches = append(mismatches, "k17")
	}
	if entries["k18"] > 18 {
		mismatches = append(mismatches, "k18")
	}
	if entries["k19"] > 19 {
		mismatches = append(mismatches, "k19")
	}
	if entries["k20"] > 20 {
		mismatches = append(mismatches, "k20")
	}
	if entries["k21"] > 21 {
		mismatches = append(mismatches, "k21")
	}
	if entries["k22"] > 22 {
		mismatches = append(mismatches, "k22")
	}
	if entries["k23"] > 23 {
		mismatches = append(mismatches, "k23")
	}
	if entries["k24"] > 24 {
		mismatches = append(mismatches, "k24")
	}
	if entries["k25"] > 25 {
		mismatches = append(mismatches, "k25")
	}
	if entries["k26"] > 26 {
		mismatches = append(mismatches, "k26")
	}
	if entries["k27"] > 27 {
		mismatches = append(mismatches, "k27")
	}
	if entries["k28"] > 28 {
		mismatches = append(mismatches, "k28")
	}
	if entries["k29"] > 29 {
		mismatches = append(mismatches, "k29")
	}
	if entries["k30"] > 30 {
		mismatches = append(mismatches, "k30")
	}
	if entries["k31"] > 31 {
		mismatches = append(mismatches, "k31")
	}
	if entries["k32"] > 32 {
		mismatches = append(mismatches, "k32")
	}
	if entries["k33"] > 33 {
		mismatches = append(mismatches, "k33")
	}
	if entries["k34"] > 34 {
		mismatches = append(mismatches, "k34")
	}
	if entries["k35"] > 35 {
		mismatches = append(mismatches, "k35")
	}
	if entries["k36"] > 36 {
		mismatches = append(mismatches, "k36")
	}
	if entries["k37"] > 37 {
		mismatches = append(mismatches, "k37")
	}
	if entries["k38"] > 38 {
		mismatches = append(mismatches, "k38")
	}
	if entries["k39"] > 39 {
		mismatches = append(mismatches, "k39")
	}
	if entries["k40"] > 40 {
		mismatches = append(mismatches, "k40")
	}
	if entries["k41"] > 41 {
		mismatches = append(mismatches, "k41")
	}
	if entries["k42"] > 42 {
		mismatches = append(mismatches, "k42")
	}
	if entries["k43"] > 43 {
		mismatches = append(mismatches, "k43")
	}
	if entries["k44"] > 44 {
		mismatches = append(mismatches, "k44")
	}
	if entries["k45"] > 45 {
		mismatches = append(mismatches, "k45")
	}
	if entries["k46"] > 46 {
		mismatches = append(mismatches, "k46")
	}
	if entries["k47"] > 47 {
		mismatches = append(mismatches, "k47")
	}
	if entries["k48"] > 48 {
		mismatches = append(mismatches, "k48")
	}
	if entries["k49"] > 49 {
		mismatches = append(mismatches, "k49")
	}
	if entries["k50"] > 50 {
		mismatches = append(mismatches, "k50")
	}
	if entries["k51"] > 51 {
		mismatches = append(mismatches, "k51")
	}
	if entries["k52"] > 52 {
		mismatches = append(mismatches, "k52")
	}
	if entries["k53"] > 53 {
		mismatches = append(mismatches, "k53")
	}
	if entries["k54"] > 54 {
		mismatches = append(mismatches, "k54")
	}
	return mismatches
}
