"""Sheet: Raspberry Pi CM5 socket, HDMI, camera (MIPI0) and display (MIPI1) FPC connectors, CM5 support.

Pin numbers and names come from the official CM5 datasheet pin table (hw/ref/cm5_pins.json, parsed from hw/ref/cm5-datasheet.pdf).
"""
import json, os, re
from common import *
from sch import KICAD_FP, CUSTOM_FPS

HERE = os.path.dirname(os.path.abspath(__file__))
CM5 = {int(k): v for k, v in json.load(open(f"{HERE}/../ref/cm5_pins.json")).items()}
for half, lo in (("A", 1), ("B", 101)):
    box_symbol(f"CM5_{half}", [(str(n), CM5[n], "passive") for n in range(lo, lo + 100, 2)],
               [(str(n), CM5[n], "passive") for n in range(lo + 1, lo + 100, 2)], ref="J")
_df40 = open(f"{KICAD_FP}/Connector_Hirose_DF40.pretty/Hirose_DF40C-100DS-0.4V_2x50_P0.4mm.kicad_mod").read()
CUSTOM_FPS["DF40C-100DS_CM5_pins101-200"] = re.sub(r'\(pad "(\d+)"', lambda m: f'(pad "{int(m.group(1)) + 100}"', _df40).replace(
    '"Hirose_DF40C-100DS-0.4V_2x50_P0.4mm"', '"DF40C-100DS_CM5_pins101-200"', 1)

def build(d):
    s = d.sheet("cm5", "Compute Module 5 socket, HDMI, camera, display"); s.width = 760
    net = {}   # CM5 pin number -> net (None = no-connect)
    def sig(name, n): 
        pins = [k for k, v in CM5.items() if v == name]
        assert pins, name
        for k in pins: net[k] = n
    for k, v in CM5.items(): net[k] = "GND" if v == "GND" else None
    sig("5V", "+5V_CM5"); sig("CM5_3.3V", "CM5_3V3"); sig("GPIO_VREF", "CM5_3V3")
    sig("GPIO14", "CM5_TXD"); sig("GPIO15", "CM5_RXD"); sig("GPIO23", "CM5_MCU_RST"); sig("GPIO24", "CM5_MCU_BOOT")
    sig("USB_P", "CM5_OTG_DP"); sig("USB_N", "CM5_OTG_DM"); sig("USB3-0-DP", "CM5_USB_DP"); sig("USB3-0-DM", "CM5_USB_DM")
    for a, b in (("TX2_P", "D2P"), ("TX2_N", "D2N"), ("TX1_P", "D1P"), ("TX1_N", "D1N"), ("TX0_P", "D0P"), ("TX0_N", "D0N"), ("CLK_P", "CKP"), ("CLK_N", "CKN"),
                 ("CEC", "CEC"), ("HOTPLUG", "HPD"), ("SDA", "SDA"), ("SCL", "SCL")):
        sig(f"HDMI0_{a}", f"HDMI_{b}")
    for m, t in (("MIPI0", "CAM"), ("MIPI1", "DSI")):
        for a in ("D0", "D1", "D2", "D3", "C"):
            for pn in "PN": sig(f"{m}_{a}_{pn}", f"{t}_{a}{pn}")
    sig("SDA0", "CAM_SDA"); sig("SCL0", "CAM_SCL"); sig("CAM_GPIO0", "CAM_IO0")
    sig("ID_SD", "DSI_SDA"); sig("ID_SC", "DSI_SCL"); sig("CAM_GPIO1", "DSI_IO0")
    sig("Fan_PWM", "CM5_FAN_PWM"); sig("Fan_Tacho", "CM5_FAN_TACH")
    sig("nRPIBOOT", "CM5_NRPIBOOT"); sig("PWR_Button", "CM5_PWR_BTN"); sig("LED_nACT", "CM5_NACT"); sig("LED_nPWR", "CM5_NPWR"); sig("VBAT", "CM5_VBAT")
    ja = s.auto(CUSTOM, "CM5_A", "J", "CM5 pins 1-100 (DF40C-100DS)", "Connector_Hirose_DF40:Hirose_DF40C-100DS-0.4V_2x50_P0.4mm", LCSC="C597931")
    jb = s.auto(CUSTOM, "CM5_B", "J", "CM5 pins 101-200 (DF40C-100DS)", f"{CUSTOM}:DF40C-100DS_CM5_pins101-200", LCSC="C597931")
    ja.net({str(k): net[k] for k in range(1, 101)}); jb.net({str(k): net[k] for k in range(101, 201)})
    s.newrow()
    for _ in range(2): s.C("22u 25V", "+5V_CM5", "GND", C1210)
    s.C("100n", "+5V_CM5"); s.C("100n", "CM5_3V3"); s.C("1u", "CM5_3V3")
    # UART link to the MCU: 1k series so a powered side cannot back-feed an unpowered side
    s.R("1k", "CM5_TXD", "MCU_RX_CM5"); s.R("1k", "MCU_TX_CM5", "CM5_RXD")
    # CM5 can reset the MCU and hold BOOT0 high for in-system flashing
    s.R("10k", "CM5_MCU_RST", "GND"); s.auto("Transistor_FET", "2N7002", "Q", "2N7002", "Package_TO_SOT_SMD:SOT-23").net(G="CM5_MCU_RST", S="GND", D="NRST")
    s.R("10k", "CM5_MCU_BOOT", "GND"); s.R("1k", "CM5_MCU_BOOT", "BOOT0")
    # support: rpiboot jumper, power button, LEDs, RTC battery, CM5 fan
    PH2 = "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical"
    s.auto("Connector_Generic", "Conn_01x02", "JP", "CM5 USB BOOT (nRPIBOOT)", PH2).net({"1": "CM5_NRPIBOOT", "2": "GND"})
    s.two("SW_Push", "SW", "CM5 POWER", "CM5_PWR_BTN", "GND", "Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A", lib="Switch")
    s.R("1k", "CM5_3V3", "LED_CM5ACT"); s.D("LED", "green ACT", "CM5_NACT", "LED_CM5ACT", "LED_SMD:LED_0603_1608Metric")
    s.R("1k", "CM5_3V3", "LED_CM5PWR"); s.D("LED", "red PWR", "CM5_NPWR", "LED_CM5PWR", "LED_SMD:LED_0603_1608Metric")
    s.auto("Connector_Generic", "Conn_01x02", "J", "RTC BATTERY 3V", "Connector_JST:JST_PH_B2B-PH-K_1x02_P2.00mm_Vertical").net({"1": "CM5_VBAT", "2": "GND"})
    s.auto("Connector_Generic", "Conn_01x04", "J", "CM5 FAN (Pi 5 pinout)", "Connector_JST:JST_SH_SM04B-SRSS-TB_1x04-1MP_P1.00mm_Horizontal").net(
        {"1": "+5V_CM5", "2": "CM5_FAN_PWM", "3": "GND", "4": "CM5_FAN_TACH"})
    s.newrow()
    # ---- HDMI0 ---------------------------------------------------------------------------------------------
    h = s.auto("Connector", "HDMI_A", "J", "HDMI", "Connector_Video:HDMI_A_Amphenol_10029449-x01xLF_Horizontal")
    h.net({"D2+": "HDMI_D2P", "D2-": "HDMI_D2N", "D1+": "HDMI_D1P", "D1-": "HDMI_D1N", "D0+": "HDMI_D0P", "D0-": "HDMI_D0N", "CK+": "HDMI_CKP", "CK-": "HDMI_CKN",
           "D2S": "GND", "D1S": "GND", "D0S": "GND", "CKS": "GND", "GND": "GND", "SH": "GND",
           "CEC": "HDMI_CEC", "SCL": "HDMI_SCL", "SDA": "HDMI_SDA", "HPD": "HDMI_HPD", "+5V": "HDMI_5V"}).nc("UTILITY")
    for a, b, c, e in (("HDMI_D2P", "HDMI_D2N", "HDMI_D1P", "HDMI_D1N"), ("HDMI_D0P", "HDMI_D0N", "HDMI_CKP", "HDMI_CKN"), ("HDMI_SCL", "HDMI_SDA", "HDMI_CEC", "HDMI_HPD")):
        s.auto("Power_Protection", "TPD4E05U06DQA", "U", "TPD4E05U06DQAR", "Package_SON:USON-10_2.5x1.0mm_P0.5mm", LCSC="C138714").net(
            {"1": a, "2": b, "4": c, "5": e, "3": "GND", "8": "GND"}).nc("6", "7", "9", "10")
    s.D("D_Schottky", "SS14", "HDMI_5V_D", "+5V", "Diode_SMD:D_SMA")                         # no back-feed from a powered monitor
    s.two("Polyfuse", "F", "PTC 200mA 16V", "HDMI_5V_D", "HDMI_5V", "Fuse:Fuse_1206_3216Metric"); s.C("100n", "HDMI_5V"); s.flag("HDMI_5V")
    s.newrow()
    # ---- 22-pin 0.5 mm FPC, Raspberry Pi 5 "CAM/DISP" pinout: camera on MIPI0, display on MIPI1 -------------
    for t, title in (("CAM", "CAMERA (MIPI0)"), ("DSI", "DISPLAY (MIPI1)")):
        f = s.auto("Connector_Generic", "Conn_01x22", "J", title, FP_FPC22)
        f.net({"1": "GND", "2": f"{t}_D0N", "3": f"{t}_D0P", "4": "GND", "5": f"{t}_D1N", "6": f"{t}_D1P", "7": "GND", "8": f"{t}_CN", "9": f"{t}_CP", "10": "GND",
               "11": f"{t}_D2N", "12": f"{t}_D2P", "13": "GND", "14": f"{t}_D3N", "15": f"{t}_D3P", "16": "GND", "17": f"{t}_IO0", "19": "GND",
               "20": f"{t}_SCL", "21": f"{t}_SDA", "22": f"{t}_3V3"}).nc("18")
        s.two("Polyfuse", "F", "PTC 500mA", "CM5_3V3", f"{t}_3V3", "Fuse:Fuse_1206_3216Metric"); s.C("10u 10V", f"{t}_3V3", "GND", C0805)
        s.flag(f"{t}_3V3")
    s.R("2.2k", "CM5_3V3", "DSI_SDA"); s.R("2.2k", "CM5_3V3", "DSI_SCL")                    # GPIO0/1 have no on-module pull-ups
    s.flag("CM5_3V3")
    return s
