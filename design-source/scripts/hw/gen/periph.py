"""Sheets: fans; endstops, filament sensors, probes; temperature (thermistors, thermocouples); misc (SD, RGB, beeper, accelerometer)."""
from common import *
XH = lambda n: f"Connector_JST:JST_XH_B{n}B-XH-A_1x0{n}_P2.50mm_Vertical"
SOT23 = "Package_TO_SOT_SMD:SOT-23"

def clamp(s, net):
    """Schottky pair clamping a signal to GND / +3V3."""
    s.auto("Diode", "BAT54S", "D", "BAT54S", SOT23).net({"1": "GND", "2": "+3V3", "3": net})

def din(s, raw, mcu, pull="+3V3"):
    """Protected digital input, tolerant of 30 V on the connector pin: pull resistor, 10k series, clamp, RC filter."""
    if pull: s.R("10k", pull, raw)
    s.R("10k", raw, mcu); s.C("10n", mcu); clamp(s, mcu)

def fans(d):
    s = d.sheet("fans", "Fans (6x PWM 12 V with tach, 1x always on)")
    s.two("Polyfuse", "F", "PTC 3A hold 30V", "+12V", "+12V_FAN", "Fuse:Fuse_2920_7451Metric")
    s.C("10u 25V", "+12V_FAN", "GND", C1206)
    for n in range(1, 7):
        f, o = f"FAN{n}", f"FAN{n}_N"
        s.R("100R", f, f"{f}_G"); s.R("10k", f"{f}_G", "GND")                  # MCU floating -> fan off
        s.auto("Transistor_FET", "AO3400A", "Q", "AO3400A", SOT23).net(G=f"{f}_G", S="GND", D=o)
        s.D("D_Schottky", "SS14", "+12V_FAN", o, "Diode_SMD:D_SMA")
        s.R("4.7k", "+12V_FAN", f"LED_{f}"); s.D("LED", "green", o, f"LED_{f}", "LED_SMD:LED_0603_1608Metric")
        s.auto("Connector_Generic", "Conn_01x03", "J", f, XH(3)).net({"1": o, "2": "+12V_FAN", "3": f"TACH{n}_RAW"})
        din(s, f"TACH{n}_RAW", f"TACH{n}")
    s.auto("Connector_Generic", "Conn_01x02", "J", "FAN ALWAYS ON", XH(2)).net({"1": "GND", "2": "+12V_FAN"})
    s.flag("+12V_FAN")

def inputs(d):
    s = d.sheet("inputs", "Endstops, filament sensors, probes")
    s.two("Polyfuse", "F", "PTC 750mA 16V", "+5V", "+5V_IO", "Fuse:Fuse_1812_4532Metric"); s.C("10u 10V", "+5V_IO", "GND", C0805)
    s.two("Polyfuse", "F", "PTC 200mA 60V", "+24V", "+24V_IO", "Fuse:Fuse_1812_4532Metric"); s.C("1u 100V", "+24V_IO", "GND", C1206)
    for n in range(1, 7):
        s.auto("Connector_Generic", "Conn_01x03", "J", f"ENDSTOP {n}", XH(3)).net({"1": "+5V_IO", "2": "GND", "3": f"ES{n}_RAW"})
        din(s, f"ES{n}_RAW", f"ES{n}")
    s.newrow()
    for n in range(1, 9):
        s.auto("Connector_Generic", "Conn_01x03", "J", f"FILAMENT {n}", XH(3)).net({"1": "+5V_IO", "2": "GND", "3": f"FIL{n}_RAW"})
        din(s, f"FIL{n}_RAW", f"FIL{n}")
    s.newrow()
    # BLTouch / CR-Touch: GND, 5V, servo, GND, signal
    s.auto("Connector_Generic", "Conn_01x05", "J", "BLTOUCH", XH(5)).net({"1": "GND", "2": "+5V_IO", "3": "BLT_SERVO_O", "4": "GND", "5": "BLT_RAW"})
    s.R("100R", "BLT_SERVO", "BLT_SERVO_O"); s.R("10k", "BLT_SERVO", "GND"); clamp(s, "BLT_SERVO")
    din(s, "BLT_RAW", "BLT_SIG")
    # Inductive / Klicky probe: supply 5 V or 24 V by jumper; pull-up (NPN, switch) or pull-down (PNP) by jumper
    s.auto("Connector_Generic", "Conn_01x03", "JP", "PROBE V: 5V | 24V", "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical").net({"1": "+5V_IO", "2": "PROBE_V", "3": "+24V_IO"})
    s.auto("Connector_Generic", "Conn_01x03", "JP", "PROBE PULL: UP | DOWN", "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical").net({"1": "+3V3", "2": "PROBE_PULL", "3": "GND"})
    s.R("4.7k", "PROBE_PULL", "PROBE_RAW")
    s.auto("Connector_Generic", "Conn_01x03", "J", "PROBE", XH(3)).net({"1": "PROBE_V", "2": "GND", "3": "PROBE_RAW"})
    din(s, "PROBE_RAW", "PROBE_SIG", pull=None)
    for n in ["+5V_IO", "+24V_IO", "PROBE_V", "PROBE_PULL"]: s.flag(n)

def temps(d):
    s = d.sheet("temps", "Temperature inputs (4x thermistor/PT1000, 2x thermocouple)")
    for n in range(4):
        raw, t = f"TH{n}_RAW", f"TH{n}"
        s.auto("Connector_Generic", "Conn_01x02", "J", f"THERMISTOR {n}", XH(2)).net({"1": raw, "2": "GND"})
        s.R("4.7k 0.1%", "VDDA", raw)                                        # NTC pull-up (ratiometric to VDDA)
        s.R("1.27k 0.1%", "VDDA", f"{t}_PT"); s.auto("Connector_Generic", "Conn_01x02", "JP", "PT1000", "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical").net({"1": f"{t}_PT", "2": raw})   # jumper on: 4.7k || 1.27k = 1.0k
        s.R("4.7k", raw, t); s.C("100n", t); clamp(s, t)                     # survives 24 V on the connector
    s.newrow()
    for n, cs in ((1, "TC1_CS"), (2, "TC2_CS")):
        u = s.auto("Sensor_Temperature", "MAX31856", "U", "MAX31856MUD+T", "Package_SO:TSSOP-14_4.4x5mm_P0.65mm", LCSC="C2653162")
        u.net({"AGND": "GND", "DGND": "GND", "AVDD": "+3V3", "DVDD": "+3V3", "BIAS": f"TC{n}_N", "T-": f"TC{n}_N", "T+": f"TC{n}_P",
               "~{CS}": cs, "SCK": "SPI2_SCK", "SDO": f"TC{n}_SDO", "SDI": "SPI2_MOSI"}).nc("DNC", "~{DRDY}", "~{FAULT}")
        s.R("33R", f"TC{n}_SDO", "SPI2_MISO")                                 # shared MISO; SDO is high-Z when CS is high
        s.C("100n", "+3V3"); s.C("100n", "+3V3"); s.C("10n", f"TC{n}_P", f"TC{n}_N"); s.R("10k", "+3V3", cs)
        s.auto("Connector", "Screw_Terminal_01x02", "J", f"THERMOCOUPLE {n} (+ -)", FP_TERM_TC).net({"1": f"TC{n}_P", "2": f"TC{n}_N"})

def misc(d):
    s = d.sheet("misc", "microSD, RGB LED, beeper, accelerometer")
    sd = s.auto("Connector", "Micro_SD_Card_Det_Hirose_DM3AT", "J", "microSD", "Connector_Card:microSD_HC_Hirose_DM3AT-SF-PEJM5")
    sd.net({"DAT0": "SD_D0", "DAT1": "SD_D1", "DAT2": "SD_D2", "DAT3/CD": "SD_D3", "CMD": "SD_CMD", "CLK": "SD_CLK_C", "VDD": "+3V3", "VSS": "GND",
            "DET_A": "SD_DET", "DET_B": "GND", "SHIELD": "GND"})
    s.R("22R", "SD_CK", "SD_CLK_C")
    for n in ["SD_D0", "SD_D1", "SD_D2", "SD_D3", "SD_CMD"]: s.R("47k", "+3V3", n)
    s.R("10k", "+3V3", "SD_DET"); s.C("10u 10V", "+3V3", "GND", C0805); s.C("100n", "+3V3")
    # RGB (WS2812-type): 3.3 V -> 5 V level shift
    b = s.auto("74xGxx", "74AHCT1G125", "U", "74AHCT1G125", "Package_TO_SOT_SMD:SOT-23-5").net({"1": "GND", "2": "RGB", "4": "RGB_5V", "3": "GND", "5": "+5V_RGB"})
    s.R("10k", "RGB", "GND"); s.R("330R", "RGB_5V", "RGB_OUT"); s.C("100n", "+5V_RGB")
    s.two("Polyfuse", "F", "PTC 1.5A 16V", "+5V", "+5V_RGB", "Fuse:Fuse_1812_4532Metric"); s.CP("220u 10V", "+5V_RGB", "GND", "Capacitor_SMD:CP_Elec_6.3x5.4")
    s.auto("Connector_Generic", "Conn_01x03", "J", "RGB LED", XH(3)).net({"1": "+5V_RGB", "2": "RGB_OUT", "3": "GND"})
    # beeper
    s.R("100R", "BEEPER", "BEEP_G"); s.R("10k", "BEEP_G", "GND")
    s.auto("Transistor_FET", "AO3400A", "Q", "AO3400A", SOT23).net(G="BEEP_G", S="GND", D="BEEP_N")
    s.auto("Device", "Buzzer", "BZ", "SEA-12095 5V passive", project_fp("BUZ-TH_BD12.0-P6.50-D0.6-FD")).net({"1": "+5V", "2": "BEEP_N"})
    s.D("D_Schottky", "SS14", "+5V", "BEEP_N", "Diode_SMD:D_SMA")
    # accelerometer header (ADXL345 / LIS2DW breakout)
    s.auto("Connector_Generic", "Conn_02x04_Odd_Even", "J", "ACCEL SPI", "Connector_PinHeader_2.54mm:PinHeader_2x04_P2.54mm_Vertical").net(
        {"1": "+3V3", "2": "GND", "3": "SPI2_SCK", "4": "SPI2_MISO", "5": "SPI2_MOSI", "6": "ACCEL_CS", "7": "+5V_IO", "8": "GND"})
    s.R("10k", "+3V3", "ACCEL_CS")
    # serial TFT (BTT/MKS-style 5-pin: 5V, GND, TX, RX, RST) on UART5, for a Marlin build without the CM5
    s.two("Polyfuse", "F", "PTC 750mA 16V", "+5V", "+5V_TFT", "Fuse:Fuse_1812_4532Metric"); s.C("10u 10V", "+5V_TFT", "GND", C0805)
    s.auto("Connector_Generic", "Conn_01x05", "J", "SERIAL TFT", XH(5)).net({"1": "+5V_TFT", "2": "GND", "3": "TFT_TX_O", "4": "TFT_RX_RAW", "5": "TFT_RST"})
    s.R("100R", "TFT_TX", "TFT_TX_O"); clamp(s, "TFT_TX_O")
    s.R("1k", "TFT_RX_RAW", "TFT_RX"); s.R("10k", "+3V3", "TFT_RX"); clamp(s, "TFT_RX")   # pull-up: line idles high with no screen fitted
    s.R("1k", "NRST", "TFT_RST")
    s.flag("+5V_TFT")
    s.flag("+5V_RGB")

def build(d):
    fans(d); inputs(d); temps(d); misc(d)
