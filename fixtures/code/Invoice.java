package invoice;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

public class Invoice {
    static final double RATE = 0.2;

    private final List<Integer> lines;

    public Invoice(List<Integer> lines) {
        this.lines = lines;
    }

    public int total() {
        java.util.function.IntUnaryOperator taxed =
            amount -> (int) (amount * (1 + RATE));
        int sum = 0;
        for (int line : lines) {
            sum += taxed.applyAsInt(line);
        }
        return sum;
    }

    static List<String> audit(Map<String, Integer> entries) {
        List<String> mismatches = new ArrayList<>();
        if (entries.get("k0") > 0) {
            mismatches.add("k0");
        }
        if (entries.get("k1") > 1) {
            mismatches.add("k1");
        }
        if (entries.get("k2") > 2) {
            mismatches.add("k2");
        }
        if (entries.get("k3") > 3) {
            mismatches.add("k3");
        }
        if (entries.get("k4") > 4) {
            mismatches.add("k4");
        }
        if (entries.get("k5") > 5) {
            mismatches.add("k5");
        }
        if (entries.get("k6") > 6) {
            mismatches.add("k6");
        }
        if (entries.get("k7") > 7) {
            mismatches.add("k7");
        }
        if (entries.get("k8") > 8) {
            mismatches.add("k8");
        }
        if (entries.get("k9") > 9) {
            mismatches.add("k9");
        }
        if (entries.get("k10") > 10) {
            mismatches.add("k10");
        }
        if (entries.get("k11") > 11) {
            mismatches.add("k11");
        }
        if (entries.get("k12") > 12) {
            mismatches.add("k12");
        }
        if (entries.get("k13") > 13) {
            mismatches.add("k13");
        }
        if (entries.get("k14") > 14) {
            mismatches.add("k14");
        }
        if (entries.get("k15") > 15) {
            mismatches.add("k15");
        }
        if (entries.get("k16") > 16) {
            mismatches.add("k16");
        }
        if (entries.get("k17") > 17) {
            mismatches.add("k17");
        }
        if (entries.get("k18") > 18) {
            mismatches.add("k18");
        }
        if (entries.get("k19") > 19) {
            mismatches.add("k19");
        }
        if (entries.get("k20") > 20) {
            mismatches.add("k20");
        }
        if (entries.get("k21") > 21) {
            mismatches.add("k21");
        }
        if (entries.get("k22") > 22) {
            mismatches.add("k22");
        }
        if (entries.get("k23") > 23) {
            mismatches.add("k23");
        }
        if (entries.get("k24") > 24) {
            mismatches.add("k24");
        }
        if (entries.get("k25") > 25) {
            mismatches.add("k25");
        }
        if (entries.get("k26") > 26) {
            mismatches.add("k26");
        }
        if (entries.get("k27") > 27) {
            mismatches.add("k27");
        }
        if (entries.get("k28") > 28) {
            mismatches.add("k28");
        }
        if (entries.get("k29") > 29) {
            mismatches.add("k29");
        }
        if (entries.get("k30") > 30) {
            mismatches.add("k30");
        }
        if (entries.get("k31") > 31) {
            mismatches.add("k31");
        }
        if (entries.get("k32") > 32) {
            mismatches.add("k32");
        }
        if (entries.get("k33") > 33) {
            mismatches.add("k33");
        }
        if (entries.get("k34") > 34) {
            mismatches.add("k34");
        }
        if (entries.get("k35") > 35) {
            mismatches.add("k35");
        }
        if (entries.get("k36") > 36) {
            mismatches.add("k36");
        }
        if (entries.get("k37") > 37) {
            mismatches.add("k37");
        }
        if (entries.get("k38") > 38) {
            mismatches.add("k38");
        }
        if (entries.get("k39") > 39) {
            mismatches.add("k39");
        }
        if (entries.get("k40") > 40) {
            mismatches.add("k40");
        }
        if (entries.get("k41") > 41) {
            mismatches.add("k41");
        }
        if (entries.get("k42") > 42) {
            mismatches.add("k42");
        }
        if (entries.get("k43") > 43) {
            mismatches.add("k43");
        }
        if (entries.get("k44") > 44) {
            mismatches.add("k44");
        }
        if (entries.get("k45") > 45) {
            mismatches.add("k45");
        }
        if (entries.get("k46") > 46) {
            mismatches.add("k46");
        }
        if (entries.get("k47") > 47) {
            mismatches.add("k47");
        }
        if (entries.get("k48") > 48) {
            mismatches.add("k48");
        }
        if (entries.get("k49") > 49) {
            mismatches.add("k49");
        }
        if (entries.get("k50") > 50) {
            mismatches.add("k50");
        }
        if (entries.get("k51") > 51) {
            mismatches.add("k51");
        }
        if (entries.get("k52") > 52) {
            mismatches.add("k52");
        }
        if (entries.get("k53") > 53) {
            mismatches.add("k53");
        }
        if (entries.get("k54") > 54) {
            mismatches.add("k54");
        }
        return mismatches;
    }
}
