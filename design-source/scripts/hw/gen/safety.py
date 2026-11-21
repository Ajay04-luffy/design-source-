"""Sheet: hardware safety chain, heater outputs, SSR outputs, driver-enable gating.

SAFE_OK = E-stop loop closed AND MCU SAFE_EN high. When SAFE_OK is low, in hardware:
  - the +24V_HTR bus feeding both heaters and both SSR outputs is switched off (covers a shorted heater MOSFET),
  - heater and SSR gate drivers are disabled,
  - every stepper driver's DRV_ENN is forced high (bridges off).
A firmware hang is covered by the MCU's independent watchdog (enabled by Klipper and Marlin): reset -> pins float -> SAFE_EN pulled low.
"""
from common import *

box_symbol("LM74502", [("5", "VS", "power_in"), ("1", "EN/UVLO", "input"), ("7", "OV", "input"), ("2", "GND", "power_in")],
           [("4", "VCAP", "passive"), ("6", "GATE", "output"), ("8", "SRC", "passive"), ("3", "NC", "no_connect")])
XH2 = "Connector_JST:JST_XH_B2B-XH-A_1x02_P2.50mm_Vertical"
TERM2 = FP_TERM_PWR

def build(d):
    s = d.sheet("safety", "Safety chain, heaters, SSR outputs")
    # ---- E-stop / door loop: 24 V wetting (1.4 mA), normally closed. Fit a jumper plug when unused. -----
    s.auto("Connector_Generic", "Conn_01x02", "J", "E-STOP (NC loop)", XH2).net({"1": "ESTOP_A", "2": "ESTOP_B"})
    s.R("4.7k", "+24V", "ESTOP_A", R1206)                              # survives a loop wire shorted to GND (0.12 W)
    s.R("10k", "ESTOP_B", "ESTOP_OK"); s.R("2.0k", "ESTOP_OK", "GND"); s.C("100n", "ESTOP_OK")   # 2.9 V at 24 V; LVC inputs are 5 V tolerant
    s.two("D_TVS", "D", "SMBJ33CA", "ESTOP_B", "GND", "Diode_SMD:D_SMB")
    s.R("1k", "ESTOP_OK", "ESTOP_SENSE")                               # MCU reads loop state
    s.R("10k", "SAFE_EN", "GND")                                       # MCU in reset -> not safe
    g = s.auto("74xGxx", "74LVC1G08", "U", "74LVC1G08", "Package_TO_SOT_SMD:SOT-23-5").net({"1": "ESTOP_OK", "2": "SAFE_EN", "4": "SAFE_OK", "3": "GND", "5": "+3V3"})
    s.C("100n", "+3V3")
    i = s.auto("74xGxx", "74LVC1G04", "U", "74LVC1G04", "Package_TO_SOT_SMD:SOT-23-5").net({"2": "SAFE_OK", "4": "SAFE_BAD", "3": "GND", "5": "+3V3"}).nc("1")
    s.C("100n", "+3V3")
    s.R("1k", "SAFE_OK", "LED_SAFE"); s.D("LED", "green SAFE", "GND", "LED_SAFE", "LED_SMD:LED_0603_1608Metric")
    s.newrow()

    # ---- switched heater bus -----------------------------------------------------------------------------
    u = s.auto(CUSTOM, "LM74502", "U", "LM74502DDFR", "Package_TO_SOT_SMD:TSOT-23-8", LCSC="C3236215")
    u.net({"VS": "+24V", "EN/UVLO": "SAFE_OK", "OV": "GND", "GND": "GND", "VCAP": "HTR_VCAP", "GATE": "HTR_GATE", "SRC": "+24V_HTR"}).nc("3")
    s.C("100n 50V", "HTR_VCAP", "+24V"); s.C("100n 100V", "+24V", "GND", C0805)
    fet60(s, "+24V", "HTR_GATE", "+24V_HTR", "heater bus switch")
    s.C("4.7u 100V", "+24V_HTR", "GND", C1210); s.led("+24V_HTR", "red HTR BUS")
    s.newrow()

    # ---- hotend heaters: 12 V gate drivers with hardware enable ------------------------------------------
    drv = s.auto("Driver_FET", "UCC27524D", "U", "UCC27524D", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm")
    drv.net({"ENA": "SAFE_OK", "ENB": "SAFE_OK", "INA": "HE0", "INB": "HE1", "GND": "GND", "V_{DD}": "+12V", "OUTA": "HE0_DRV", "OUTB": "HE1_DRV"})
    s.C("1u 25V", "+12V"); s.C("100n 25V", "+12V")
    for h in ("HE0", "HE1"):
        s.R("10k", h, "GND")                                           # MCU pin floating -> heater off
        s.R("22R", f"{h}_DRV", f"{h}_G"); s.R("100k", f"{h}_G", "GND")
        fet60(s, f"{h}_N", f"{h}_G", "GND", "heater switch")
        s.two("Fuse", "F", "8A fast 0451008.MRL", "+24V_HTR", f"{h}_P", FP_FUSE_NANO2)
        s.D("D_Schottky", "SS36 60V 3A", f"{h}_P", f"{h}_N", "Diode_SMD:D_SMA")             # cable-inductance clamp
        s.R("10k", f"{h}_P", f"LED_{h}"); s.D("LED", f"red {h}", f"{h}_N", f"LED_{h}", "LED_SMD:LED_0603_1608Metric")
        s.auto("Connector", "Screw_Terminal_01x02", "J", h, TERM2).net({"1": f"{h}_P", "2": f"{h}_N"})
    s.newrow()

    # ---- SSR control outputs (bed, chamber): 24 V, current-limited, hardware enable -----------------------
    drv = s.auto("Driver_FET", "UCC27524D", "U", "UCC27524D", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm")
    drv.net({"ENA": "SAFE_OK", "ENB": "SAFE_OK", "INA": "BED_SSR", "INB": "CHAMBER_SSR", "GND": "GND", "V_{DD}": "+12V", "OUTA": "BED_DRV", "OUTB": "CHM_DRV"})
    s.C("100n 25V", "+12V")
    for sig, t in (("BED_SSR", "BED"), ("CHAMBER_SSR", "CHM")):
        s.R("10k", sig, "GND")
        s.R("100R", f"{t}_DRV", f"{t}_G"); s.R("100k", f"{t}_G", "GND")
        s.auto("Transistor_FET", "2N7002", "Q", "2N7002", "Package_TO_SOT_SMD:SOT-23").net(G=f"{t}_G", S="GND", D=f"{t}_N")
        s.two("Polyfuse", "F", "PTC 100mA 60V", "+24V_HTR", f"{t}_P", "Fuse:Fuse_1812_4532Metric")
        s.R("10k", f"{t}_P", f"LED_{t}"); s.D("LED", f"red {t} SSR", f"{t}_N", f"LED_{t}", "LED_SMD:LED_0603_1608Metric")
        s.auto("Connector_Generic", "Conn_01x02", "J", f"{t} SSR", XH2).net({"1": f"{t}_P", "2": f"{t}_N"})
    s.newrow()

    # ---- stepper enable gating: ENN = MCU enable (active low) OR not-safe ---------------------------------
    for k in range(3):
        o = s.auto("74xx", "74LS32", "U", "74LVC32APW", "Package_SO:TSSOP-14_4.4x5mm_P0.65mm")
        o.net({"14": "+3V3", "7": "GND"}); s.C("100n", "+3V3")
        for gi, (a, b, y) in enumerate((("1", "2", "3"), ("4", "5", "6"), ("9", "10", "8"), ("12", "13", "11"))):
            n = k * 4 + gi + 1
            if n <= 10:
                o.net({a: f"M{n}_EN", b: "SAFE_BAD", y: f"M{n}_ENN"}); s.R("10k", "+3V3", f"M{n}_EN")   # MCU floating -> disabled
            else:
                o.net({a: "GND", b: "GND"}).nc(y)
    s.flag("+24V_HTR")
    return s
