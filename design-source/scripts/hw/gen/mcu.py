"""Sheet: STM32H743IIT6 core — supplies, clock, reset/boot, SWD, EEPROM, expansion header."""
import re
from common import *
from pinmap import PINS

def build(d):
    s = d.sheet("mcu", "MCU core (STM32H743IIT6)")
    s.width = 700
    u = s.auto("MCU_ST_STM32H7", "STM32H743IITx", "U", "STM32H743IIT6", "Package_QFP:LQFP-176_24x24mm_P0.5mm", LCSC="C89597")
    used = {pin: net for net, (pin, _) in PINS.items()}
    for (_, num, name, *_r) in u.sd.pins:
        if re.match(r"P[A-K]\d+", name):
            u.net({num: used.get(name.split("_")[0] if name not in ("PC2_C", "PC3_C") else name)})   # unmapped I/O -> no-connect
    u.net(VDD="+3V3", VSS="GND", VSSA="GND", VDDA="VDDA", VBAT="+3V3", PDR_ON="+3V3", NRST="NRST", BOOT0="BOOT0")
    u.net({"VREF+": "VDDA", "VDD33_USB": "+3V3", "81": "VCAP1", "125": "VCAP2"})
    # decoupling: 100 nF per VDD pin + bulk (ST AN5419); VCAP 2.2 uF each
    for _ in range(14): s.C("100n", "+3V3")
    s.C("4.7u", "+3V3", "GND", C0805); s.C("1u", "+3V3"); s.C("100n", "+3V3")          # VDD bulk, VDD33_USB, VBAT
    s.C("2.2u", "VCAP1"); s.C("2.2u", "VCAP2")
    s.two("FerriteBead", "FB", "600R@100MHz", "+3V3", "VDDA", "Inductor_SMD:L_0603_1608Metric")
    s.C("1u", "VDDA"); s.C("100n", "VDDA"); s.C("100n", "VDDA")                         # VDDA + VREF+
    # 25 MHz crystal, CL = 10 pF -> 2 x 12 pF (assumes ~4 pF stray)
    s.auto("Device", "Crystal_GND24", "Y", "25MHz 10pF 3225", "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm").net({"1": "OSC_IN", "3": "OSC_OUT", "2": "GND", "4": "GND"})
    s.C("12p", "OSC_IN"); s.C("12p", "OSC_OUT")
    # reset and boot (CM5 can also pull NRST low / BOOT0 high through the cm5 sheet)
    BTN = "Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A"
    s.C("100n", "NRST"); s.two("SW_Push", "SW", "RESET", "NRST", "GND", BTN, lib="Switch")
    s.R("10k", "BOOT0", "GND"); s.R("1k", "+3V3", "BOOT0_BTN"); s.two("SW_Push", "SW", "BOOT", "BOOT0_BTN", "BOOT0", BTN, lib="Switch")
    # SWD
    j = s.auto("Connector", "Conn_ARM_JTAG_SWD_10", "J", "SWD", "Connector_PinHeader_1.27mm:PinHeader_2x05_P1.27mm_Vertical_SMD")
    j.net({"1": "+3V3", "2": "SWDIO", "3": "GND", "4": "SWCLK", "5": "GND", "6": "SWO", "9": "GND", "10": "NRST"}).nc("7", "8")
    # I2C EEPROM for Marlin settings; pull-ups shared with the expansion header
    e = s.auto("Memory_EEPROM", "24LC32", "U", "24C32 SOIC-8", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm")
    e.net(A0="GND", A1="GND", A2="GND", GND="GND", VCC="+3V3", WP="GND", SCL="I2C_SCL", SDA="I2C_SDA")
    s.C("100n", "+3V3"); s.R("2.2k", "+3V3", "I2C_SCL"); s.R("2.2k", "+3V3", "I2C_SDA")
    s.R("1k", "STATUS_LED", "LED_STATUS"); s.D("LED", "blue", "GND", "LED_STATUS", "LED_SMD:LED_0603_1608Metric")
    # expansion header: spare UART (serial display), I2C, 5 GPIO
    x = s.auto("Connector_Generic", "Conn_02x07_Odd_Even", "J", "EXP", "Connector_PinHeader_2.54mm:PinHeader_2x07_P2.54mm_Vertical")
    x.net({"1": "+3V3", "2": "+5V", "3": "GND", "4": "GND", "5": "EXP_TX", "6": "EXP_RX", "7": "I2C_SCL", "8": "I2C_SDA",
           "9": "EXP_PA4", "10": "EXP_PB2", "11": "EXP_PB7", "12": "EXP_PB10", "13": "EXP_PB11", "14": "NRST"})
    # test points for bring-up (rails and key signals)
    for n in ["GND", "GND", "GND", "GND", "+24V", "VMOT", "+12V", "+12V_GATE", "+5V", "+5V_CM5", "+3V3", "VDDA", "+24V_HTR", "CM5_3V3",
              "SAFE_OK", "ESTOP_OK", "SAFE_EN", "NRST", "BOOT0", "TMC_SCK", "TMC_MISO", "TMC_MOSI", "SPI2_SCK", "SPI2_MISO", "SPI2_MOSI",
              "CAN_TX", "CAN_RX", "MCU_TX_CM5", "MCU_RX_CM5", "BRAKE_ACTIVE", "PWR_LOSS"]:
        s.auto("Connector", "TestPoint", "TP", n, "TestPoint:TestPoint_Pad_D1.5mm").net({"1": n})
    s.flag("VDDA")
    return s
