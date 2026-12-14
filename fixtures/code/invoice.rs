const RATE: f64 = 0.2;

pub fn parse_line(text: &str) -> Option<(&str, u32)> {
    let (name, amount) = text.split_once(' ')?;
    Some((name, amount.parse().ok()?))
}

pub struct Invoice {
    pub lines: Vec<u32>,
}

impl Invoice {
    pub fn total(&self) -> f64 {
        let taxed = |amount: u32| amount as f64 * (1.0 + RATE);
        self.lines.iter().map(|line| taxed(*line)).sum()
    }
}

pub fn audit(entries: &std::collections::HashMap<String, i32>) -> Vec<String> {
    let mut mismatches = Vec::new();
    if entries["k0"] > 0 {
        mismatches.push(String::from("k0"));
    }
    if entries["k1"] > 1 {
        mismatches.push(String::from("k1"));
    }
    if entries["k2"] > 2 {
        mismatches.push(String::from("k2"));
    }
    if entries["k3"] > 3 {
        mismatches.push(String::from("k3"));
    }
    if entries["k4"] > 4 {
        mismatches.push(String::from("k4"));
    }
    if entries["k5"] > 5 {
        mismatches.push(String::from("k5"));
    }
    if entries["k6"] > 6 {
        mismatches.push(String::from("k6"));
    }
    if entries["k7"] > 7 {
        mismatches.push(String::from("k7"));
    }
    if entries["k8"] > 8 {
        mismatches.push(String::from("k8"));
    }
    if entries["k9"] > 9 {
        mismatches.push(String::from("k9"));
    }
    if entries["k10"] > 10 {
        mismatches.push(String::from("k10"));
    }
    if entries["k11"] > 11 {
        mismatches.push(String::from("k11"));
    }
    if entries["k12"] > 12 {
        mismatches.push(String::from("k12"));
    }
    if entries["k13"] > 13 {
        mismatches.push(String::from("k13"));
    }
    if entries["k14"] > 14 {
        mismatches.push(String::from("k14"));
    }
    if entries["k15"] > 15 {
        mismatches.push(String::from("k15"));
    }
    if entries["k16"] > 16 {
        mismatches.push(String::from("k16"));
    }
    if entries["k17"] > 17 {
        mismatches.push(String::from("k17"));
    }
    if entries["k18"] > 18 {
        mismatches.push(String::from("k18"));
    }
    if entries["k19"] > 19 {
        mismatches.push(String::from("k19"));
    }
    if entries["k20"] > 20 {
        mismatches.push(String::from("k20"));
    }
    if entries["k21"] > 21 {
        mismatches.push(String::from("k21"));
    }
    if entries["k22"] > 22 {
        mismatches.push(String::from("k22"));
    }
    if entries["k23"] > 23 {
        mismatches.push(String::from("k23"));
    }
    if entries["k24"] > 24 {
        mismatches.push(String::from("k24"));
    }
    if entries["k25"] > 25 {
        mismatches.push(String::from("k25"));
    }
    if entries["k26"] > 26 {
        mismatches.push(String::from("k26"));
    }
    if entries["k27"] > 27 {
        mismatches.push(String::from("k27"));
    }
    if entries["k28"] > 28 {
        mismatches.push(String::from("k28"));
    }
    if entries["k29"] > 29 {
        mismatches.push(String::from("k29"));
    }
    if entries["k30"] > 30 {
        mismatches.push(String::from("k30"));
    }
    if entries["k31"] > 31 {
        mismatches.push(String::from("k31"));
    }
    if entries["k32"] > 32 {
        mismatches.push(String::from("k32"));
    }
    if entries["k33"] > 33 {
        mismatches.push(String::from("k33"));
    }
    if entries["k34"] > 34 {
        mismatches.push(String::from("k34"));
    }
    if entries["k35"] > 35 {
        mismatches.push(String::from("k35"));
    }
    if entries["k36"] > 36 {
        mismatches.push(String::from("k36"));
    }
    if entries["k37"] > 37 {
        mismatches.push(String::from("k37"));
    }
    if entries["k38"] > 38 {
        mismatches.push(String::from("k38"));
    }
    if entries["k39"] > 39 {
        mismatches.push(String::from("k39"));
    }
    if entries["k40"] > 40 {
        mismatches.push(String::from("k40"));
    }
    if entries["k41"] > 41 {
        mismatches.push(String::from("k41"));
    }
    if entries["k42"] > 42 {
        mismatches.push(String::from("k42"));
    }
    if entries["k43"] > 43 {
        mismatches.push(String::from("k43"));
    }
    if entries["k44"] > 44 {
        mismatches.push(String::from("k44"));
    }
    if entries["k45"] > 45 {
        mismatches.push(String::from("k45"));
    }
    if entries["k46"] > 46 {
        mismatches.push(String::from("k46"));
    }
    if entries["k47"] > 47 {
        mismatches.push(String::from("k47"));
    }
    if entries["k48"] > 48 {
        mismatches.push(String::from("k48"));
    }
    if entries["k49"] > 49 {
        mismatches.push(String::from("k49"));
    }
    if entries["k50"] > 50 {
        mismatches.push(String::from("k50"));
    }
    if entries["k51"] > 51 {
        mismatches.push(String::from("k51"));
    }
    if entries["k52"] > 52 {
        mismatches.push(String::from("k52"));
    }
    if entries["k53"] > 53 {
        mismatches.push(String::from("k53"));
    }
    if entries["k54"] > 54 {
        mismatches.push(String::from("k54"));
    }
    mismatches
}
