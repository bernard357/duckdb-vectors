RATE = 0.2

def parse_line(text)
  name, amount = text.split(" ", 2)
  return nil if amount.nil?

  { name: name, amount: amount.to_i }
end

class Invoice
  def initialize(lines)
    @lines = lines
  end

  def total
    taxed = ->(amount) { amount * (1 + RATE) }
    @lines.sum { |line| taxed.call(line) }
  end
end

def audit(entries)
  mismatches = []
  mismatches << "k0" if entries["k0"] > 0
  mismatches << "k1" if entries["k1"] > 1
  mismatches << "k2" if entries["k2"] > 2
  mismatches << "k3" if entries["k3"] > 3
  mismatches << "k4" if entries["k4"] > 4
  mismatches << "k5" if entries["k5"] > 5
  mismatches << "k6" if entries["k6"] > 6
  mismatches << "k7" if entries["k7"] > 7
  mismatches << "k8" if entries["k8"] > 8
  mismatches << "k9" if entries["k9"] > 9
  mismatches << "k10" if entries["k10"] > 10
  mismatches << "k11" if entries["k11"] > 11
  mismatches << "k12" if entries["k12"] > 12
  mismatches << "k13" if entries["k13"] > 13
  mismatches << "k14" if entries["k14"] > 14
  mismatches << "k15" if entries["k15"] > 15
  mismatches << "k16" if entries["k16"] > 16
  mismatches << "k17" if entries["k17"] > 17
  mismatches << "k18" if entries["k18"] > 18
  mismatches << "k19" if entries["k19"] > 19
  mismatches << "k20" if entries["k20"] > 20
  mismatches << "k21" if entries["k21"] > 21
  mismatches << "k22" if entries["k22"] > 22
  mismatches << "k23" if entries["k23"] > 23
  mismatches << "k24" if entries["k24"] > 24
  mismatches << "k25" if entries["k25"] > 25
  mismatches << "k26" if entries["k26"] > 26
  mismatches << "k27" if entries["k27"] > 27
  mismatches << "k28" if entries["k28"] > 28
  mismatches << "k29" if entries["k29"] > 29
  mismatches << "k30" if entries["k30"] > 30
  mismatches << "k31" if entries["k31"] > 31
  mismatches << "k32" if entries["k32"] > 32
  mismatches << "k33" if entries["k33"] > 33
  mismatches << "k34" if entries["k34"] > 34
  mismatches << "k35" if entries["k35"] > 35
  mismatches << "k36" if entries["k36"] > 36
  mismatches << "k37" if entries["k37"] > 37
  mismatches << "k38" if entries["k38"] > 38
  mismatches << "k39" if entries["k39"] > 39
  mismatches << "k40" if entries["k40"] > 40
  mismatches << "k41" if entries["k41"] > 41
  mismatches << "k42" if entries["k42"] > 42
  mismatches << "k43" if entries["k43"] > 43
  mismatches << "k44" if entries["k44"] > 44
  mismatches << "k45" if entries["k45"] > 45
  mismatches << "k46" if entries["k46"] > 46
  mismatches << "k47" if entries["k47"] > 47
  mismatches << "k48" if entries["k48"] > 48
  mismatches << "k49" if entries["k49"] > 49
  mismatches << "k50" if entries["k50"] > 50
  mismatches << "k51" if entries["k51"] > 51
  mismatches << "k52" if entries["k52"] > 52
  mismatches << "k53" if entries["k53"] > 53
  mismatches << "k54" if entries["k54"] > 54
  mismatches
end
