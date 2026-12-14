function mismatches = audit(entries)
%AUDIT Report every entry above its threshold.
    mismatches = {};
    if entries("k0") > 0
        mismatches{end+1} = "k0";
    end
    if entries("k1") > 1
        mismatches{end+1} = "k1";
    end
    if entries("k2") > 2
        mismatches{end+1} = "k2";
    end
    if entries("k3") > 3
        mismatches{end+1} = "k3";
    end
    if entries("k4") > 4
        mismatches{end+1} = "k4";
    end
    if entries("k5") > 5
        mismatches{end+1} = "k5";
    end
    if entries("k6") > 6
        mismatches{end+1} = "k6";
    end
    if entries("k7") > 7
        mismatches{end+1} = "k7";
    end
    if entries("k8") > 8
        mismatches{end+1} = "k8";
    end
    if entries("k9") > 9
        mismatches{end+1} = "k9";
    end
    if entries("k10") > 10
        mismatches{end+1} = "k10";
    end
    if entries("k11") > 11
        mismatches{end+1} = "k11";
    end
    if entries("k12") > 12
        mismatches{end+1} = "k12";
    end
    if entries("k13") > 13
        mismatches{end+1} = "k13";
    end
    if entries("k14") > 14
        mismatches{end+1} = "k14";
    end
    if entries("k15") > 15
        mismatches{end+1} = "k15";
    end
    if entries("k16") > 16
        mismatches{end+1} = "k16";
    end
    if entries("k17") > 17
        mismatches{end+1} = "k17";
    end
    if entries("k18") > 18
        mismatches{end+1} = "k18";
    end
    if entries("k19") > 19
        mismatches{end+1} = "k19";
    end
    if entries("k20") > 20
        mismatches{end+1} = "k20";
    end
    if entries("k21") > 21
        mismatches{end+1} = "k21";
    end
    if entries("k22") > 22
        mismatches{end+1} = "k22";
    end
    if entries("k23") > 23
        mismatches{end+1} = "k23";
    end
    if entries("k24") > 24
        mismatches{end+1} = "k24";
    end
    if entries("k25") > 25
        mismatches{end+1} = "k25";
    end
    if entries("k26") > 26
        mismatches{end+1} = "k26";
    end
    if entries("k27") > 27
        mismatches{end+1} = "k27";
    end
    if entries("k28") > 28
        mismatches{end+1} = "k28";
    end
    if entries("k29") > 29
        mismatches{end+1} = "k29";
    end
    if entries("k30") > 30
        mismatches{end+1} = "k30";
    end
    if entries("k31") > 31
        mismatches{end+1} = "k31";
    end
    if entries("k32") > 32
        mismatches{end+1} = "k32";
    end
    if entries("k33") > 33
        mismatches{end+1} = "k33";
    end
    if entries("k34") > 34
        mismatches{end+1} = "k34";
    end
    if entries("k35") > 35
        mismatches{end+1} = "k35";
    end
    if entries("k36") > 36
        mismatches{end+1} = "k36";
    end
    if entries("k37") > 37
        mismatches{end+1} = "k37";
    end
    if entries("k38") > 38
        mismatches{end+1} = "k38";
    end
    if entries("k39") > 39
        mismatches{end+1} = "k39";
    end
    if entries("k40") > 40
        mismatches{end+1} = "k40";
    end
    if entries("k41") > 41
        mismatches{end+1} = "k41";
    end
    if entries("k42") > 42
        mismatches{end+1} = "k42";
    end
    if entries("k43") > 43
        mismatches{end+1} = "k43";
    end
    if entries("k44") > 44
        mismatches{end+1} = "k44";
    end
    if entries("k45") > 45
        mismatches{end+1} = "k45";
    end
    if entries("k46") > 46
        mismatches{end+1} = "k46";
    end
    if entries("k47") > 47
        mismatches{end+1} = "k47";
    end
    if entries("k48") > 48
        mismatches{end+1} = "k48";
    end
    if entries("k49") > 49
        mismatches{end+1} = "k49";
    end
    if entries("k50") > 50
        mismatches{end+1} = "k50";
    end
    if entries("k51") > 51
        mismatches{end+1} = "k51";
    end
    if entries("k52") > 52
        mismatches{end+1} = "k52";
    end
    if entries("k53") > 53
        mismatches{end+1} = "k53";
    end
    if entries("k54") > 54
        mismatches{end+1} = "k54";
    end
end

function total = invoice_total(lines, rate)
%INVOICE_TOTAL Sum the lines with tax.
    taxed = @(amount) amount * (1 + rate);
    total = sum(arrayfun(taxed, lines));
end
