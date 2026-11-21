"""MCU pin map: net name -> (STM32H743IIT6 pin, required peripheral signal or None for plain GPIO).
Single source for the schematic, the alternate-function check (check_pins.py) and the firmware configs."""
PINS = {}
_m = ["PE0 PE1 PE2 PE3 PE4", "PE5 PE6 PE7 PE8 PE9", "PE10 PE11 PE12 PE13 PE14", "PE15 PF0 PF1 PF2 PF9", "PF10 PF11 PF12 PF13 PF14",
      "PF15 PG0 PG1 PG2 PG3", "PG4 PG5 PG6 PG7 PG8", "PG9 PG10 PG11 PG12 PG13", "PG14 PG15 PI0 PI1 PI2", "PI3 PI4 PI5 PI6 PI7"]
for i, row in enumerate(_m, 1):
    for sig, pin in zip(["STEP", "DIR", "EN", "CS", "DIAG"], row.split()): PINS[f"M{i}_{sig}"] = (pin, None)
PINS.update({
    "TMC_SCK": ("PA5", "SPI1_SCK"), "TMC_MISO": ("PA6", "SPI1_MISO"), "TMC_MOSI": ("PA7", "SPI1_MOSI"),
    "SPI2_SCK": ("PB13", "SPI2_SCK"), "SPI2_MISO": ("PB14", "SPI2_MISO"), "SPI2_MOSI": ("PB15", "SPI2_MOSI"),
    "TC1_CS": ("PB12", None), "TC2_CS": ("PD10", None), "ACCEL_CS": ("PD11", None),
    "TH0": ("PF3", "ADC3_INP5"), "TH1": ("PF4", "ADC3_INP9"), "TH2": ("PF5", "ADC3_INP4"), "TH3": ("PF6", "ADC3_INP8"),
    "VIN_SENSE": ("PF7", "ADC3_INP3"), "VMOT_SENSE": ("PF8", "ADC3_INP7"),
    "HE0": ("PA0", "TIM2_CH1"), "HE1": ("PA1", "TIM2_CH2"), "BED_SSR": ("PA2", "TIM2_CH3"), "CHAMBER_SSR": ("PA3", "TIM2_CH4"),
    "FAN1": ("PD12", "TIM4_CH1"), "FAN2": ("PD13", "TIM4_CH2"), "FAN3": ("PD14", "TIM4_CH3"), "FAN4": ("PD15", "TIM4_CH4"),
    "FAN5": ("PC6", "TIM8_CH1"), "FAN6": ("PC7", "TIM8_CH2"),
    **{f"TACH{i}": (f"PH{i+1}", None) for i in range(1, 7)},      # PH2..PH7
    **{f"ES{i}": (f"PH{i+7}", None) for i in range(1, 7)},        # PH8..PH13
    "BLT_SERVO": ("PA8", "TIM1_CH1"), "BLT_SIG": ("PH14", None), "PROBE_SIG": ("PH15", None),
    "FIL1": ("PD3", None), "FIL2": ("PD4", None), "FIL3": ("PD5", None), "FIL4": ("PD6", None),
    "FIL5": ("PD7", None), "FIL6": ("PI8", None), "FIL7": ("PI9", None), "FIL8": ("PI10", None),
    "RGB": ("PB0", "TIM3_CH3"), "BEEPER": ("PB1", "TIM3_CH4"), "STATUS_LED": ("PI11", None),
    "SD_D0": ("PC8", "SDMMC1_D0"), "SD_D1": ("PC9", "SDMMC1_D1"), "SD_D2": ("PC10", "SDMMC1_D2"), "SD_D3": ("PC11", "SDMMC1_D3"),
    "SD_CK": ("PC12", "SDMMC1_CK"), "SD_CMD": ("PD2", "SDMMC1_CMD"), "SD_DET": ("PC13", None),
    "USB_MCU_DM": ("PA11", "USB_OTG_FS_DM"), "USB_MCU_DP": ("PA12", "USB_OTG_FS_DP"),
    "MCU_TX_CM5": ("PD8", "USART3_TX"), "MCU_RX_CM5": ("PD9", "USART3_RX"),
    "CAN_RX": ("PD0", "FDCAN1_RX"), "CAN_TX": ("PD1", "FDCAN1_TX"),
    "SWDIO": ("PA13", "DEBUG_JTMS-SWDIO"), "SWCLK": ("PA14", "DEBUG_JTCK-SWCLK"), "SWO": ("PB3", "DEBUG_JTDO-SWO"),
    "PWR_LOSS": ("PC0", None), "ESTOP_SENSE": ("PC1", None), "SAFE_EN": ("PC4", None), "BRAKE_ACTIVE": ("PC5", None),
    "I2C_SCL": ("PB8", "I2C1_SCL"), "I2C_SDA": ("PB9", "I2C1_SDA"),
    "EXP_TX": ("PA9", "USART1_TX"), "EXP_RX": ("PA10", "USART1_RX"),
    "TFT_RX": ("PB5", "UART5_RX"), "TFT_TX": ("PB6", "UART5_TX"),      # serial touch screen (Marlin without the CM5)
    "EXP_PA4": ("PA4", None), "EXP_PB2": ("PB2", None), "EXP_PB7": ("PB7", None), "EXP_PB10": ("PB10", None), "EXP_PB11": ("PB11", None),
    "IMON_VIN": ("PC2_C", "ADC3_INP0"), "IMON_VMOT": ("PC3_C", "ADC3_INP1"),     # input currents from the hot-swap controllers
    "FLT_VIN": ("PB4", None), "FLT_VMOT": ("PA15", None),
    "OSC_IN": ("PH0", "RCC_OSC_IN"), "OSC_OUT": ("PH1", "RCC_OSC_OUT"),
})
_used = [p for p, _ in PINS.values()]
assert len(_used) == len(set(_used)), "MCU pin used twice: " + str([p for p in set(_used) if _used.count(p) > 1])
