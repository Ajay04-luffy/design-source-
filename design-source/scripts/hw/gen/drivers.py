"""Sheets: 10 identical TMC5160A stepper channels with external MOSFET bridges, plus the VMOT-derived gate supply.

Per TMC5160/TMC5160A datasheet Rev 1.13: Fig 3.1 (standard circuit), Fig 3.2 (external gate supply), Fig 3.5 (bridge options),
chapter 9 (sense resistors), chapter 29 (layout). Step/dir + SPI mode (SD_MODE = SPI_MODE = high).
"""
from common import *
from power import buck54560

def channel(d, n):
    s = d.sheet(f"drv{n}", f"Stepper driver M{n} (TMC5160A)"); s.width = 620
    M = f"M{n}"; N = lambda x: f"{M}_{x}"
    u = s.auto("Driver_Motor", "TMC5160A-TA", "U", "TMC5160A-TA-T", "Package_QFP:TQFP-48-1EP_7x7mm_P0.5mm_EP5x5mm_ThermalVias", LCSC="C516354")
    u.net({"12VOUT": N("VG"), "VSA": N("VG"), "5VOUT": N("5V"), "VCC": N("VCC"), "VCC_IO": "+3V3", "VS": "VMOT",
           "GNDA": "GND", "GNDD": "GND", "EP": "GND", "TST_MODE": "GND", "CLK": "GND", "SD_MODE": "+3V3", "SPI_MODE": "+3V3",
           "~{CS}/CFG3": N("CS"), "SCK/CFG2": "TMC_SCK", "SDI/CFG1": "TMC_MOSI", "SDO/CFG0": "TMC_MISO",
           "REFL/STEP": N("STEP"), "REFR/DIR": N("DIR"), "~{DRV_EN}": N("ENN"), "SWP/DIAG1": N("DIAG"),
           "CPO": N("CPO"), "CPI": N("CPI"), "VCP": N("VCP"),
           "SRAH": N("SRAH"), "SRAL": N("SRAL"), "SRBH": N("SRBH"), "SRBL": N("SRBL")})
    u.nc("SWN/DIAG0", "ENCB/DCEN/CFG4", "ENCA/DCIN/CFG5", "ENCN/DCO/CFG6")   # internal pull-downs; DcStep unused
    # supplies (external gate-voltage mode: VSA = 12VOUT = gate rail, isolated per driver by 1 ohm)
    s.R("1R", "+12V_GATE", N("VG")); s.C("4.7u 25V", N("VG"), "GND", C0805); s.C("100n 25V", N("VG"))
    s.C("2.2u 16V", N("5V")); s.R("2.2R", N("5V"), N("VCC")); s.C("470n", N("VCC")); s.C("100n", "+3V3")
    s.C("100n 100V", "VMOT", "GND", C0805)                       # at VS pin
    s.C("22n 100V", N("CPI"), N("CPO")); s.C("100n 50V", N("VCP"), "VMOT")
    s.flag(N("VCC"))
    # logic defaults: chip select idle high, driver disabled, DIAG1 pull-up (open-drain or push-pull both work)
    s.R("10k", "+3V3", N("CS")); s.R("10k", "+3V3", N("ENN")); s.R("10k", "+3V3", N("DIAG"))
    # two H-bridges, drawn as bridges in the top band of the sheet
    s.manual_h = 104.14
    for ci, coil in enumerate("AB"):
        sense = N(f"RS{coil}"); bx, by = 76.2 + ci * 165.1, 30.48
        legs = []
        for hi, h in enumerate("12"):
            bm, x = N(f"O{coil}{h}"), f"{coil}{h}"; lx = bx + hi * 60.96
            u.net({f"BM{x}": bm, f"H{x}": N(f"H{x}"), f"L{x}": N(f"L{x}"), f"C{x}": N(f"C{x}")})
            s.C("220n 25V", N(f"C{x}"), bm)                      # bootstrap
            rh = s.R("10R", N(f"H{x}"), N(f"GH{x}")); qh = fet100(s, "VMOT", N(f"GH{x}"), bm, "high side")
            rl = s.R("10R", N(f"L{x}"), N(f"GL{x}")); ql = fet100(s, bm, N(f"GL{x}"), sense, "low side")
            s.C("1n 100V", bm)                                    # output capacitor against ringing (Fig 3.5)
            s.place(qh, lx, by + 20.32, group=f"bridge{coil}"); s.place(ql, lx, by + 50.8, group=f"bridge{coil}")
            for r, q, gnet in ((rh, qh, N(f"GH{x}")), (rl, ql, N(f"GL{x}"))):
                gx, gy = s.pinpos(q, "G"); s.place(r, gx - 6.35, gy, 90, group=f"bridge{coil}")
                s.mwire(s.pinpos(r, "2"), (gx, gy)); s.mlabel(gnet, (gx - 1.27, gy), 90)
            a, b = s.pinpos(qh, "S"), s.pinpos(ql, "D"); mid = (a[0], by + 35.56)
            s.mwire(a, b); s.mwire(mid, (mid[0] + 7.62, mid[1])); s.mjunc(mid); s.mlabel(bm, (mid[0] + 7.62, mid[1]), 0)
            legs.append(s.pinpos(ql, "S"))
        rs = s.R("50mR 2W 1%", sense, "GND", R2512)               # 4.7 A RMS full scale
        busy = by + 63.5; mx = bx + 33.02
        s.mwire(legs[0], (legs[0][0], busy), (legs[1][0] + 7.62, busy)); s.mwire(legs[1], (legs[1][0], busy)); s.mjunc((legs[1][0], busy))
        s.place(rs, mx, busy + 6.35, group=f"bridge{coil}"); s.mwire((mx, busy), s.pinpos(rs, "1")); s.mjunc((mx, busy)); s.mlabel(sense, (legs[1][0] + 7.62, busy), 0)
        s.R("47R", sense, N(f"SR{coil}H")); s.R("47R", "GND", N(f"SR{coil}L")); s.C("2.2n", N(f"SR{coil}H"), N(f"SR{coil}L"))
        s.C("4.7u 100V", "VMOT", "GND", C1210)                    # bridge bypass
    s.CP("100u 63V polymer", "VMOT", "GND", "Capacitor_SMD:CP_Elec_10x10.5")      # hybrid polymer, 3.1 A ripple
    j = s.auto("Connector_Generic", "Conn_01x04", "J", f"MOTOR {n}", "Connector_Molex:Molex_Micro-Fit_3.0_43045-0412_2x02_P3.00mm_Vertical")
    j.net({"1": N("OA1"), "2": N("OA2"), "3": N("OB1"), "4": N("OB2")})

def build(d):
    s = d.sheet("drvpwr", "Driver gate supply (12 V from VMOT)")
    # Gate/analog supply derived from VMOT so it is present whenever the bridges are powered (datasheet 3.2 warning).
    buck54560(s, "BG", "+12V_GATE", "140k", "4.32k", "82n", "180p", "47u 1.5A", "Inductor_SMD:L_Bourns_SRN8040TA",
              vin="VMOT", cin="2.2u 100V", diode=("SS210 100V 2A", "Diode_SMD:D_SMA"), ncout=2)
    s.flag("+12V_GATE")
    for n in range(1, 11): channel(d, n)
