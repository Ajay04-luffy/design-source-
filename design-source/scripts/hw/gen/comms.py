"""Sheets: CAN-FD toolhead port; USB (USB-C, two muxes, 4-port hub, 2x USB-A)."""
from common import *
from sch import KICAD_FP

box_symbol("TCAN1044V", [("1", "TXD", "input"), ("4", "RXD", "output"), ("8", "STB", "input"), ("5", "VIO", "power_in")],
           [("3", "VCC", "power_in"), ("7", "CANH", "bidirectional"), ("6", "CANL", "bidirectional"), ("2", "GND", "power_in")])
ESD_FP = "Package_TO_SOT_SMD:SOT-23-6"

def usb_esd(s, dp, dm, vbus):
    s.auto("Power_Protection", "USBLC6-2SC6", "U", "USBLC6-2SC6", ESD_FP).net({"1": dp, "6": dp, "3": dm, "4": dm, "2": "GND", "5": vbus})

def can(d):
    s = d.sheet("can", "CAN-FD toolhead port")
    u = s.auto(CUSTOM, "TCAN1044V", "U", "TCAN1044VDRQ1", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", LCSC="C1852061")
    u.net(TXD="CAN_TX", RXD="CAN_RX", STB="GND", VIO="+3V3", VCC="+5V", GND="GND", CANH="CANH", CANL="CANL")   # STB low = normal mode
    s.C("100n", "+5V"); s.C("100n", "+3V3"); s.R("10k", "+3V3", "CAN_TX")                                     # TXD recessive while MCU is in reset
    s.auto("Power_Protection", "NUP2105L", "D", "NUP2105L", "Package_TO_SOT_SMD:SOT-23").net({"1": "CANH", "2": "CANL", "3": "GND"})
    s.R("120R", "CANH", "CAN_TERM", R0805)
    s.auto("Connector_Generic", "Conn_01x02", "JP", "CAN 120R TERMINATION", "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical").net({"1": "CAN_TERM", "2": "CANL"})
    # Toolhead power: cut by the E-stop loop only (not by SAFE_EN, so the toolhead MCU is up before firmware starts)
    sw = s.auto(CUSTOM, "LM74502", "U", "LM74502DDFR", "Package_TO_SOT_SMD:TSOT-23-8", LCSC="C3236215")
    sw.net({"VS": "+24V", "EN/UVLO": "ESTOP_OK", "OV": "GND", "GND": "GND", "VCAP": "CANP_VCAP", "GATE": "CANP_GATE", "SRC": "+24V_CAN_SW"}).nc("3")
    s.C("100n 50V", "CANP_VCAP", "+24V"); s.C("100n 100V", "+24V", "GND", C0805)
    fet60(s, "+24V", "CANP_GATE", "+24V_CAN_SW", "toolhead power switch")
    s.two("Fuse", "F", "5A fast 0451005.MRL", "+24V_CAN_SW", "+24V_CAN", FP_FUSE_NANO2)
    s.C("4.7u 100V", "+24V_CAN", "GND", C1210); s.led("+24V_CAN")
    s.auto("Connector_Generic", "Conn_01x04", "J", "CAN TOOLHEAD", "Connector_Molex:Molex_Micro-Fit_3.0_43045-0412_2x02_P3.00mm_Vertical").net(
        {"1": "+24V_CAN", "2": "GND", "3": "CANH", "4": "CANL"})
    s.flag("+24V_CAN_SW"); s.flag("+24V_CAN")

def usb(d):
    s = d.sheet("usb", "USB-C, muxes, hub, USB-A ports")
    # ---- USB-C (device side): to the CM5 OTG port (rpiboot) by default, or straight to the MCU with the jumper fitted
    c = s.auto("Connector", "USB_C_Receptacle_USB2.0_16P", "J", "USB-C", "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12")
    c.net({"VBUS": "VBUS_C", "GND": "GND", "SHIELD": "GND", "CC1": "USBC_CC1", "CC2": "USBC_CC2", "D+": "USBC_DP", "D-": "USBC_DM"}).nc("SBU1", "SBU2")
    s.R("5.1k", "USBC_CC1", "GND"); s.R("5.1k", "USBC_CC2", "GND"); s.C("10u 25V", "VBUS_C", "GND", C0805)
    usb_esd(s, "USBC_DP", "USBC_DM", "VBUS_C")
    s.R("10k", "USB_SEL", "GND")
    s.auto("Connector_Generic", "Conn_01x02", "JP", "USB-C TO MCU", "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical").net({"1": "+3V3", "2": "USB_SEL"})
    for ref_d, h1, h2 in ((("USBC_DP", "USBC_DM"), ("CM5_OTG_DP", "CM5_OTG_DM"), ("USBX_DP", "USBX_DM")),
                          (("USB_MCU_DP", "USB_MCU_DM"), ("HUB1_DP", "HUB1_DM"), ("USBX_DP", "USBX_DM"))):
        m = s.auto("Interface_USB", "FSUSB42MUX", "U", "FSUSB42MUX", "Package_SO:MSOP-10_3x3mm_P0.5mm")
        m.net({"VCC": "+3V3", "GND": "GND", "SEL": "USB_SEL", "~{OE}": "GND", "D+": ref_d[0], "D-": ref_d[1],
               "HSD1+": h1[0], "HSD1-": h1[1], "HSD2+": h2[0], "HSD2-": h2[1]})
        s.C("100n", "+3V3")
    s.newrow()
    # ---- USB2514B hub: upstream = CM5 USB3-0 high-speed pair; port 1 = MCU, ports 2-3 = USB-A, port 4 disabled
    h = s.auto("Interface_USB", "USB2514B_Bi", "U", "USB2514B-AEZC", "Package_DFN_QFN:QFN-36-1EP_6x6mm_P0.5mm_EP3.7x3.7mm", LCSC="C16251")
    h.net({"VDD33": "+3V3", "VDDA33": "+3V3", "VSS": "GND", "TEST": "GND", "CRFILT": "HUB_CRFILT", "PLLFILT": "HUB_PLLFILT", "RBIAS": "HUB_RBIAS",
           "XTALIN/CLKIN": "HUB_XI", "XTALOUT": "HUB_XO", "RESET_N": "HUB_RST", "VBUS_DET": "CM5_3V3",
           "USBDP_UP": "CM5_USB_DP", "USBDM_UP": "CM5_USB_DM",
           "USBDP_DN1/PRT_DIS_P1": "HUB1_DP", "USBDM_DN1/PRT_DIS_M1": "HUB1_DM",
           "USBDP_DN2/PRT_DIS_P2": "USBA1_DP", "USBDM_DN2/PRT_DIS_M2": "USBA1_DM",
           "USBDP_DN3/PRT_DIS_P3": "USBA2_DP", "USBDM_DN3/PRT_DIS_M3": "USBA2_DM",
           "USBDP_DN4/PRT_DIS_P4": "HUB_P4P", "USBDM_DN4/PRT_DIS_M4": "HUB_P4M",           # both pulled high at reset = port 4 disabled
           "OCS_N1": "HUB_OCS", "OCS_N2": "HUB_OCS", "OCS_N3": "HUB_OCS", "OCS_N4": "HUB_OCS",
           "SCL/SMBCLK/CFG_SEL0": "HUB_CFG0", "HS_IND/CFG_SEL1": "HUB_CFG1",
           "SDA/SMBDATA/NON_REM1": "HUB_NR1", "SUSP_IND/LOCAL_PWR/NON_REM0": "HUB_NR0"})
    h.nc("PRTPWR1/BC_EN1", "PRTPWR2/BC_EN2", "PRTPWR3/BC_EN3", "PRTPWR4/BC_EN4")          # ports are polyfuse-protected, always powered
    for _ in range(6): s.C("100n", "+3V3")
    s.C("4.7u", "+3V3", "GND", C0805); s.C("100n", "HUB_CRFILT"); s.C("100n", "HUB_PLLFILT")
    s.R("12.0k 1%", "HUB_RBIAS", "GND"); s.R("10k", "+3V3", "HUB_P4P"); s.R("10k", "+3V3", "HUB_P4M")
    s.R("10k", "+3V3", "HUB_OCS")                                                          # no over-current event
    s.R("10k", "HUB_CFG0", "GND"); s.R("10k", "HUB_CFG1", "GND")                           # CFG_SEL = 00: default strap configuration
    s.R("10k", "HUB_NR1", "GND"); s.R("10k", "+3V3", "HUB_NR0")                            # self-powered; port 1 (MCU) non-removable
    s.R("10k", "+3V3", "HUB_RST"); s.C("1u", "HUB_RST")                                    # power-on reset delay
    s.auto("Device", "Crystal_GND24", "Y", "24MHz 12pF 3225", "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm").net({"1": "HUB_XI", "3": "HUB_XO", "2": "GND", "4": "GND"})
    s.C("15p", "HUB_XI"); s.C("15p", "HUB_XO")
    s.newrow()
    for n in (1, 2):
        v = f"USBA{n}_VBUS"
        s.two("Polyfuse", "F", "PTC 1.1A 16V", "+5V", v, "Fuse:Fuse_1812_4532Metric"); s.CP("100u 10V", v, "GND", "Capacitor_SMD:CP_Elec_5x5.4")
        s.auto("Connector", "USB_A", "J", f"USB-A {n}", "Connector_USB:USB_A_Molex_67643_Horizontal").net({"VBUS": v, "D+": f"USBA{n}_DP", "D-": f"USBA{n}_DM", "GND": "GND", "Shield": "GND"})
        usb_esd(s, f"USBA{n}_DP", f"USBA{n}_DM", v); s.flag(v)

def build(d):
    can(d); usb(d)
