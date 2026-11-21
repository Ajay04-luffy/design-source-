"""Sheet: power entry, protection, VMOT brake clamp, 12 V / 5 V / 5 V_CM5 / 3.3 V rails.

Design values and their calculations are in .pcba-workflow/circuit-review.md (section "Power tree").
"""
from common import *
from sch import renumbered, box_symbol, CUSTOM

def ideal_diode(s, tag, raw, fused, out, fuse, fet, nfet=2):
    """Blade fuse -> LM74700 ideal-diode controller with parallel N-FETs (source = input side)."""
    s.auto("Connector", "Screw_Terminal_01x02", "J", f"{tag} IN", FP_TERM_PWR).net({"1": raw, "2": "GND"})
    s.two("Fuse", "F", fuse, raw, fused, "Fuse:FuseHolder_Blade_ATO_Littelfuse_FLR_178.6165")   # Littelfuse 178.6165.0002, 80 V
    u = s.auto("Power_Management", "LM74700", "U", "LM74700QDBVRQ1", "Package_TO_SOT_SMD:SOT-23-6", LCSC="C2941042")
    u.net(ANODE=fused, CATHODE=out, GATE=f"{tag}_GATE", VCAP=f"{tag}_VCAP", EN=fused, GND="GND")
    s.C("100n 100V", f"{tag}_VCAP", fused, C0805)          # charge-pump cap, VCAP to ANODE (datasheet: 0.1 uF)
    s.C("1u 100V", fused, "GND", C1206)
    for _ in range(nfet): fet(s, out, f"{tag}_GATE", fused, "ideal diode")

box_symbol("TPS2493", [("14", "VCC", "power_in"), ("13", "SENSE", "input"), ("1", "UVEN", "input"), ("5", "OV", "input"), ("3", "PROG", "input"),
                       ("4", "TIMER", "passive"), ("7", "GND", "power_in")],
           [("12", "GATE", "output"), ("11", "OUT", "input"), ("2", "VREF", "output"), ("6", "IMON", "output"), ("9", "~{FLT}", "open_collector"),
            ("8", "~{PG}", "open_collector"), ("10", "NC", "no_connect")])
renumbered("NMOS_D2PAK", "Device", "Q_NMOS", {"G": ["1"], "D": ["2"], "S": ["3"]})

def hotswap(s, tag, h, rail, r1, r1fp, r2):
    """Input protection after the ideal diode: TPS2493 hot-swap controller + linear-mode-rated FET (calculations: circuit-review.md,
    section "Input protection stage"). Gives over-/under-voltage lock-out, 20 A circuit breaker with auto-retry, ~220 V/s controlled
    inrush, current monitor and fault flag. UV/OV are sensed before the ideal diode so motor regeneration on the rail cannot trip OV."""
    p, sn = f"{tag}_P", f"{tag}_S"; N = lambda x: f"{h}_{x}"
    s.CP("330u 63V", p, "GND", "Capacitor_THT:CP_Radial_D10.0mm_P5.00mm")   # damps hot-plug ringing (bulk caps are behind the switch)
    s.C("1u 100V", p, "GND", C1206)
    s.R("2.5mR 1% 2512", p, sn, R2512)                                       # current limit 50 mV / 2.5 mOhm = 20 A
    u = s.auto(CUSTOM, "TPS2493", "U", "TPS2493PWR", "Package_SO:TSSOP-14_4.4x5mm_P0.65mm", LCSC="C2653563")
    u.net({"VCC": p, "SENSE": sn, "GATE": N("GATE"), "OUT": rail, "GND": "GND", "UVEN": N("UV"), "OV": N("OV"), "VREF": N("REF"),
           "PROG": N("PROG"), "TIMER": N("TMR"), "IMON": N("IMON"), "~{FLT}": f"FLT_{tag}"}).nc("~{PG}", "NC")
    s.auto(CUSTOM, "NMOS_D2PAK", "Q", "IPB033N10N5LF", "Package_TO_SOT_SMD:TO-263-2", LCSC="C536498", Note="hot-swap switch (Linear FET)").net(D=sn, G=N("G"), S=rail)
    s.R("10R", N("GATE"), N("G")); s.D("D_Zener", "12V BZT52C12", N("G"), rail, "Diode_SMD:D_SOD-123")   # gate-source clamp
    s.R("1k", N("GATE"), N("CG")); s.C("100n 100V", N("CG"), "GND", C0805)   # dV/dt control: 22 uA / 100 nF = 220 V/s
    s.D("D", "1N4148W", N("DIV"), f"{tag}_F", "Diode_SMD:D_SOD-123")         # keeps a reversed input off the UVEN/OV pins
    s.R(r1, N("DIV"), N("UV"), r1fp); s.R(r2, N("UV"), N("OV")); s.R("10k", N("OV"), "GND")
    s.C("1n", N("UV"), "GND"); s.C("1n", N("OV"), "GND")
    s.R("100k", N("REF"), N("PROG")); s.R("12.4k", N("PROG"), "GND")         # VPROG 0.44 V -> FET power limit 88 W
    s.C("10n", N("TMR"), "GND")                                              # fault timer ~1.5 ms, retry ~0.2 s
    s.R("10k", N("IMON"), f"IMON_{tag}"); s.C("10n", f"IMON_{tag}", "GND")   # 0.12 V per amp to the MCU ADC
    s.R("10k", "+3V3", f"FLT_{tag}"); s.R("1k", "+3V3", f"LED_FLT_{tag}")
    s.D("LED", f"red {tag} FAULT", f"FLT_{tag}", f"LED_FLT_{tag}", "LED_SMD:LED_0603_1608Metric")

def buck54560(s, tag, vout, rtop, rcomp, ccomp, chf, lval, lfp, vin="+24V", cin="4.7u 100V", diode=("PDS760-13 60V 7A", "Diode_SMD:D_PowerDI-5"), ncout=4):
    """TPS54560 non-synchronous buck from +24V, 400 kHz. EN left open = enabled (internal pull-up), so rails hold up as VIN falls."""
    u = s.auto("Regulator_Switching", "TPS54560BDDA", "U", "TPS54560DDAR", "Package_SO:TI_SO-PowerPAD-8_ThermalVias", LCSC="C31966")
    u.net(VIN=vin, GND="GND", BOOT=f"{tag}_BST", SW=f"{tag}_SW", FB=f"{tag}_FB", COMP=f"{tag}_COMP").net({"RT/CLK": f"{tag}_RT"})
    if vin == "+24V":      # start at ~11 V so the bucks do not load the hot-swap switch while the rail ramps (TPS2493 datasheet, "Use of PG")
        u.net(EN=f"{tag}_EN"); s.R("2.2M", vin, f"{tag}_EN"); s.R("205k", f"{tag}_EN", "GND", R1206)
    else: u.nc("EN")
    s.C(cin, vin, "GND", C1210); s.C(cin, vin, "GND", C1210); s.C("100n 100V", vin, "GND", C0805)
    s.R("243k", f"{tag}_RT", "GND")                          # fsw = 400 kHz
    s.C("100n 50V", f"{tag}_BST", f"{tag}_SW")
    s.D("D_Schottky", diode[0], f"{tag}_SW", "GND", diode[1])
    s.L(lval, f"{tag}_SW", vout, lfp)
    s.R(rtop, vout, f"{tag}_FB"); s.R("10k", f"{tag}_FB", "GND")
    s.R(rcomp, f"{tag}_COMP", f"{tag}_RC"); s.C(ccomp, f"{tag}_RC", "GND"); s.C(chf, f"{tag}_COMP", "GND")
    for _ in range(ncout): s.C("22u 25V", vout, "GND", C1210)
    s.C("100n", vout, "GND")
    s.led(vout)

def build(d):
    s = d.sheet("power", "Power input, protection and rails")

    # ---- 24 V logic/heater input: fuse, bidirectional TVS, ideal diode --------------------------------
    ideal_diode(s, "VIN", "VIN_RAW", "VIN_F", "VIN_P", "15A ATO blade + holder", fet60)
    hotswap(s, "VIN", "HSI", "+24V", "205k", R1206, "5.1k")                 # on above 20.2 V, off below 18.7 V and above 30.2 V
    s.two("D_TVS", "D", "SMCJ33CA", "+24V", "GND", "Diode_SMD:D_SMC")       # behind the switch: a 48 V supply on this input never reaches it
    s.CP("470u 50V", "+24V", "GND", "Capacitor_THT:CP_Radial_D10.0mm_P5.00mm")
    s.C("4.7u 100V", "+24V", "GND", C1210)
    s.R("100k", "+24V", "VIN_SENSE"); s.R("10k", "VIN_SENSE", "GND"); s.C("100n", "VIN_SENSE", "GND")      # ADC: 3.0 V at 33 V
    s.R("100k", "VIN_F", "PWR_LOSS"); s.R("15k", "PWR_LOSS", "GND"); s.C("10n", "PWR_LOSS", "GND")         # digital, sensed before the diode
    s.led("+24V")
    s.newrow()

    # ---- 24-48 V motor input ---------------------------------------------------------------------------
    ideal_diode(s, "VMOT", "VMOT_RAW", "VMOT_F", "VMOT_P", "15A ATO blade + holder", fet100)
    hotswap(s, "VMOT", "HSM", "VMOT", "357k", "Resistor_SMD:R_0603_1608Metric", "18k")   # on above 19.2 V, off below 17.8 V and above 52.5 V
    for _ in range(3): s.CP("330u 63V", "VMOT", "GND", "Capacitor_THT:CP_Radial_D10.0mm_P5.00mm")
    s.C("2.2u 100V", "VMOT", "GND", C1210); s.C("2.2u 100V", "VMOT", "GND", C1210)
    s.R("4.7k", "VMOT", "VMOT_BLEED", R1206); s.R("4.7k", "VMOT_BLEED", "GND", R1206)                       # discharges bulk caps (~20 s)
    s.R("100k", "VMOT", "VMOT_SENSE"); s.R("5.1k", "VMOT_SENSE", "GND"); s.C("100n", "VMOT_SENSE", "GND")   # ADC: 2.67 V at 55 V
    s.led("VMOT", "green", "22k", R1206)
    s.newrow()

    # ---- VMOT brake clamp: self-powered comparator dumps regeneration energy above ~53.6 V -------------
    q = s.auto("Transistor_BJT", "MMBTA06", "Q", "MMBTA06", "Package_TO_SOT_SMD:SOT-23").net(C="BRK_C", B="BRK_B", E="BRK_12V")
    s.R("1k", "VMOT", "BRK_C", R1206); s.R("100k", "VMOT", "BRK_B", R1206)
    s.D("D_Zener", "12V BZT52C12", "BRK_B", "GND", "Diode_SMD:D_SOD-123"); s.C("100n", "BRK_B", "GND")
    s.C("1u 25V", "BRK_12V", "GND"); s.C("100n 25V", "BRK_12V", "GND")
    ref = s.auto("Reference_Voltage", "TL431DBZ", "U", "TL431 2.495V", "Package_TO_SOT_SMD:SOT-23").net(K="BRK_REF", REF="BRK_REF", A="GND")
    s.R("4.7k", "BRK_12V", "BRK_REF"); s.C("100n", "BRK_REF", "GND")
    s.R("205k", "VMOT", "BRK_DIV", R1206); s.R("10k", "BRK_DIV", "GND"); s.C("1n", "BRK_DIV", "GND")        # trip = 2.495 x 21.5 = 53.6 V
    cmp_ = s.auto("Comparator", "LM393", "U", "LM393", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm")
    cmp_.net({"3": "BRK_DIV", "2": "BRK_REF", "1": "BRK_GATE", "5": "GND", "6": "GND", "8": "BRK_12V", "4": "GND"}).nc("7")
    s.R("4.7k", "BRK_12V", "BRK_GATE"); s.R("2.2M", "BRK_GATE", "BRK_DIV")                                  # pull-up; ~0.8 V hysteresis
    fet100(s, "BRK_R", "BRK_GATE", "GND", "brake switch")
    s.R("10R 2W", "VMOT", "BRK_M", R2512); s.R("10R 2W", "VMOT", "BRK_M", R2512)
    s.R("10R 2W", "BRK_M", "BRK_R", R2512); s.R("10R 2W", "BRK_M", "BRK_R", R2512)                          # 10 ohm total, pulse duty only
    s.R("100k", "BRK_GATE", "BRAKE_ACTIVE"); s.R("39k", "BRAKE_ACTIVE", "GND")                              # 3.2 V to MCU when braking
    s.newrow()

    # ---- rails -----------------------------------------------------------------------------------------
    SRP = "Inductor_SMD:L_Changjiang_FXL1040"
    buck54560(s, "B12", "+12V", "140k", "12.4k", "15n", "68p", "15u 6.5A FXL1040", SRP);        s.newrow()
    buck54560(s, "B5", "+5V", "53.6k", "10.7k", "6.8n", "68p", "6.8u 8.5A FXL1040", SRP);      s.newrow()
    buck54560(s, "B5C", "+5V_CM5", "53.6k", "10.7k", "6.8n", "68p", "6.8u 8.5A FXL1040", SRP); s.newrow()

    # 3.3 V from +5V or USB-C VBUS (diode OR, so USB alone can power the MCU for flashing; no back-feed)
    s.D("D_Schottky", "SS14", "V3IN", "+5V", "Diode_SMD:D_SMA"); s.D("D_Schottky", "SS14", "V3IN", "VBUS_C", "Diode_SMD:D_SMA")
    u = s.auto("Regulator_Switching", "TPS62933", "U", "TPS62933DRLR", "Package_TO_SOT_SMD:SOT-583-8", LCSC="C3200405")
    u.net(VIN="V3IN", GND="GND", SW="B3_SW", BST="B3_BST", FB="B3_FB", SS="B3_SS").nc("EN", "RT")           # EN open = on, RT open = 500 kHz
    s.C("10u 25V", "V3IN", "GND", C0805); s.C("100n", "V3IN", "GND")
    s.C("100n", "B3_BST", "B3_SW"); s.C("33n", "B3_SS", "GND")
    s.L("4.7u 4.5A FXL0530", "B3_SW", "+3V3", "Inductor_SMD:L_Changjiang_FXL0530")
    s.R("31.6k", "+3V3", "B3_FB"); s.R("10k", "B3_FB", "GND")
    s.C("22u 10V", "+3V3", "GND", C0805); s.C("22u 10V", "+3V3", "GND", C0805); s.C("100n", "+3V3", "GND")
    s.led("+3V3", "green", "1k")

    for n in ["GND", "VIN_RAW", "VMOT_RAW", "VIN_F", "VMOT_F", "VIN_P", "VMOT_P", "+24V", "VMOT", "+12V", "+5V", "+5V_CM5", "+3V3", "V3IN", "BRK_12V", "BRK_C"]:
        s.flag(n)
    return s
