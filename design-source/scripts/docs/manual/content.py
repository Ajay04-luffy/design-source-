"""Hand-written text of the schematic validation manual. build_manual.py joins it with the netlist and part list.

Row = (selector, connected-between or None (= filled from the netlist), what it does and why).
Selector = "PREFIX|net globs|value glob": every glob must match a net of the part; for 2-pin parts every net must match a glob.
First matching row on a sheet claims the part. On driver sheets the net prefix M<n>_ is written M_.
Check = (kind, text). Kinds: CALC (re-do the sum), DS (compare with the datasheet), MEAS (prototype only), RULE (author is unsure; reviewer decides).
"""

LED_ROWS = [
    ("R|* LED_*", None, "Series resistor of an indicator LED. Sets 1-3 mA so the LED is visible but the rail load is negligible."),
    ("D|* LED_*", None, "Indicator LED. Lit when the net named in its value is live, so a fault can be found without a meter."),
]

def din(raw, sig, what):
    return [
        (f"R|+3V3 {raw}", None, f"Pull-up on the {what} connector pin. Gives a defined high level with an open-collector sensor or a switch to GND."),
        (f"R|{raw} {sig}", None, "10 k series resistor. Limits current into the clamp diodes to about 3 mA if 30 V reaches the pin by a wiring mistake."),
        (f"C|{sig} GND", None, "10 nF to GND. With the 10 k series resistor forms a 1.6 kHz low-pass against cable noise and contact bounce."),
        (f"D|{sig}|BAT54S", "pin 1 GND, pin 2 +3V3, pin 3 signal", "Schottky pair clamps the MCU pin to GND and +3V3 (0.3 V past the rails), below the MCU's own protection diodes' threshold."),
    ]

BUCK_ROWS = [
    ("U|B[15G]*_SW B[15G]*_FB|TPS54560*", "VIN, BOOT, SW, FB, COMP, RT/CLK, EN, GND + pad", "Step-down converter with internal high-side switch. One part type for all four rails so behaviour and spares are the same."),
    ("R|+24V B[15G]*_EN", None, "Top of the enable divider (2.2 M). With the 205 k bottom resistor the converter starts at about 11.4 V, so it puts no load on the hot-swap switch while the 24 V rail is still ramping."),
    ("R|B[15G]*_EN GND", None, "Bottom of the enable divider (205 k)."),
    ("R|B[15G]*_RT GND", None, "Timing resistor 243 k sets 400 kHz: a compromise between inductor size and switching loss at 24-48 V input."),
    ("C|B[15G]*_BST B[15G]*_SW", None, "Bootstrap capacitor 100 nF. Supplies the gate drive of the internal high-side switch."),
    ("D|B[15G]*_SW GND", None, "Catch diode (Schottky). Carries the inductor current while the switch is off; the converter is non-synchronous."),
    ("L|B[15G]*_SW *", None, "Output inductor. Value chosen for about 30 % ripple current at the highest input voltage."),
    ("R|B[15G]*_FB GND", None, "Bottom feedback resistor 10 k. Output = 0.8 V x (1 + Rtop / 10 k)."),
    ("R|* B[15G]*_FB", None, "Top feedback resistor: 140 k gives 12.0 V, 53.6 k gives 5.09 V."),
    ("R|B[15G]*_COMP B[15G]*_RC", None, "Compensation resistor (sets loop gain / crossover)."),
    ("C|B[15G]*_RC GND", None, "Compensation capacitor (zero of the type-II network)."),
    ("C|B[15G]*_COMP GND", None, "High-frequency pole capacitor on COMP."),
]

CHAPTERS = []
def chapter(**k): CHAPTERS.append(k)

# ------------------------------------------------------------------------------------------------------------------------------
chapter(key="power", sheets=["power"], title="Power input, protection and rails",
 purpose="""Two separate supply inputs. VIN (24 V) feeds logic, heaters, fans and the toolhead. VMOT (24-48 V) feeds only the ten motor bridges.
Each input has the same chain: screw terminal, 15 A blade fuse, ideal diode (reverse polarity), hot-swap controller (over-voltage and under-voltage lock-out,
20 A electronic breaker, slow start, current monitor). After the chain come the rail capacitors. A self-powered brake clamp burns motor regeneration energy
when VMOT rises above 53.6 V. Three buck converters make +12V, +5V and +5V_CM5 from +24V. A small buck makes +3V3 from +5V or from the USB-C port.""",
 blocks=[
  ("Input terminal, fuse and ideal diode (same circuit on VIN and VMOT)", [
   ("J|V*_RAW GND", "pin 1 = supply +, pin 2 = GND", "Supply input screw terminal, 5.08 mm pitch, rated 24 A."),
   ("F|V*_RAW V*_F", None, "15 A automotive blade fuse in a holder. It is the first part after the terminal so every fault downstream is fused, and the user can replace it."),
   ("U|V*_VCAP V*_GATE|LM74700*", "ANODE and EN = fused input, CATHODE = output node, GATE = FET gates, VCAP = charge pump", "Ideal-diode controller. Turns the FETs on when input is above output (about 20 mV drop instead of a diode's 0.5 V) and off when the supply is reversed or current tries to flow back. EN is tied to ANODE so it is always active."),
   ("C|V*_VCAP V*_F", None, "Charge-pump capacitor between VCAP and ANODE, 100 nF as the datasheet specifies."),
   ("C|V*_F GND", None, "1 uF local bypass at the controller input."),
   ("Q|V*_GATE V*_F V*_P", "source = fused input, drain = output node, gate = controller GATE", "Two N-MOSFETs in parallel acting as the diode. Source faces the input so the body diode conducts forward at start-up and blocks a reversed supply. 60 V parts on VIN, 100 V parts on VMOT."),
  ]),
  ("Hot-swap / input protection stage (same circuit on VIN and VMOT, different divider values)", [
   ("C|V*_P GND|330u*", None, "Electrolytic capacitor in front of the switch. Its series resistance damps the ringing that a long supply cable makes when it is plugged in live."),
   ("C|V*_P GND", None, "1 uF ceramic bypass at the controller VCC pin."),
   ("R|V*_P V*_S", None, "2.5 milliohm current-sense resistor. The controller limits at 50 mV across it, that is 20 A."),
   ("U|HS?_GATE|TPS2493*", "VCC = input node, SENSE = after sense resistor, GATE, OUT = rail, UVEN, OV, PROG, VREF, TIMER, IMON, FLT", "Hot-swap controller. Holds the FET off outside the allowed voltage window, limits current and FET power, switches off after the timer runs out and retries about every 0.2 s. PG is not used."),
   ("Q|HS?_G V*_S", "drain = sense resistor, source = rail, gate through 10 R", "Series pass FET. A linear-mode-rated type is used because it must dissipate power while the rail capacitors charge."),
   ("R|HS?_GATE HS?_G", None, "10 R gate resistor. Damps oscillation of the FET in linear mode."),
   ("D|HS?_G *|12V*", None, "12 V Zener from gate to source. Keeps gate-source voltage inside the FET's 20 V limit when the output is shorted."),
   ("R|HS?_GATE HS?_CG", None, "1 k in series with the slew capacitor so the controller can still pull the gate down fast in a fault."),
   ("C|HS?_CG GND", None, "100 nF slew capacitor. Gate charge current 22 uA / 100 nF gives about 220 V/s output ramp, so inrush current is well under 1 A."),
   ("D|HS?_DIV V*_F", None, "Small diode feeding the voltage divider from the fused input (before the ideal diode). Keeps a reversed supply off the UVEN and OV pins. Sensing before the ideal diode means motor regeneration on the rail cannot trip the over-voltage lock-out."),
   ("R|HS?_DIV HS?_UV", None, "Top divider resistor. VIN 205 k, VMOT 357 k."),
   ("R|HS?_UV HS?_OV", None, "Middle divider resistor. VIN 5.1 k, VMOT 18 k. Sets the gap between under-voltage and over-voltage points."),
   ("R|HS?_OV GND", None, "Bottom divider resistor 10 k."),
   ("C|HS?_UV GND", None, "1 nF noise filter on the UVEN pin."),
   ("C|HS?_OV GND", None, "1 nF noise filter on the OV pin."),
   ("R|HS?_REF HS?_PROG", None, "100 k from the 4 V reference to PROG."),
   ("R|HS?_PROG GND", None, "12.4 k to GND. PROG = 0.44 V, which sets the FET power limit to about 88 W."),
   ("C|HS?_TMR GND", None, "10 nF timer capacitor: fault time about 1.5 ms, retry about 0.2 s."),
   ("R|HS?_IMON IMON_*", None, "10 k series resistor of the current-monitor output to the MCU ADC."),
   ("C|IMON_* GND", None, "10 nF filter at the ADC pin. Scale 0.12 V per amp."),
   ("R|+3V3 FLT_*", None, "10 k pull-up of the open-drain fault output to the MCU."),
   ("R|+3V3 LED_FLT_*", None, "1 k resistor of the fault LED."),
   ("D|FLT_* LED_FLT_*", None, "Red LED, lit while the controller reports a fault (FLT low)."),
  ]),
  ("+24V rail parts and supply monitoring", [
   ("D|+24V GND|SMCJ33CA", None, "Bidirectional 1500 W surge suppressor, 33 V stand-off. Placed after the switch so a 48 V supply wrongly connected to the 24 V input is locked out without burning it."),
   ("C|+24V GND|470u*", None, "Bulk capacitor of the 24 V rail; also the energy store for power-loss detection."),
   ("C|+24V GND", None, "Ceramic bypass: 2 x 4.7 uF + 100 nF at each of the three buck inputs, plus one 4.7 uF on the rail."),
   ("R|+24V VIN_SENSE", None, "100 k top of the VIN measuring divider."), ("R|VIN_SENSE GND", None, "10 k bottom: 3.0 V at 33 V."),
   ("C|VIN_SENSE GND", None, "100 nF: charge reservoir for the ADC sampling capacitor and noise filter."),
   ("R|V*_F PWR_LOSS", None, "100 k top of the power-loss divider. Taken before the ideal diode so it falls at once when the supply is lost, while the rail is still held up by its capacitors."),
   ("R|PWR_LOSS GND", None, "15 k bottom: 3.1 V at 24 V."), ("C|PWR_LOSS GND", None, "10 nF filter."),
  ]),
  ("VMOT rail parts", [
   ("C|VMOT GND|330u*", None, "Three bulk capacitors on the motor rail. Absorb regeneration energy and supply chopper ripple current."),
   ("C|VMOT GND", None, "2.2 uF ceramic bypass on the motor rail."),
   ("R|VMOT VMOT_BLEED", None, "Bleeder, 4.7 k + 4.7 k in series (two parts share the voltage). Discharges the bulk capacitors in about 1 minute after switch-off."),
   ("R|VMOT_BLEED GND", None, "Second half of the bleeder."),
   ("R|VMOT VMOT_SENSE", None, "100 k top of the VMOT measuring divider."), ("R|VMOT_SENSE GND", None, "5.1 k bottom: 2.67 V at 55 V."),
   ("C|VMOT_SENSE GND", None, "100 nF ADC filter."),
  ]),
  ("Brake clamp (dumps motor regeneration energy)", [
   ("Q|BRK_B BRK_12V BRK_C", "base = Zener node, emitter = BRK_12V, collector = VMOT through 1 k", "Emitter follower. Makes about 11.3 V for the clamp circuit directly from VMOT, so the clamp works even when the 24 V supply is off."),
   ("R|VMOT BRK_C", None, "1 k collector resistor. Takes part of the voltage drop and limits fault current."),
   ("R|VMOT BRK_B", None, "100 k bias for the Zener and base."),
   ("D|BRK_B GND", None, "12 V Zener: reference for the follower."), ("C|BRK_B GND", None, "100 nF: filters the Zener node."),
   ("C|BRK_12V GND", None, "Bypass of the clamp's own 11.3 V supply (1 uF + 100 nF)."),
   ("U|BRK_REF|TL431*", "cathode and REF tied together, anode GND", "Shunt reference wired for 2.495 V."),
   ("R|BRK_12V BRK_REF", None, "4.7 k bias for the reference: about 1.9 mA."), ("C|BRK_REF GND", None, "100 nF on the reference."),
   ("R|VMOT BRK_DIV", None, "205 k top of the trip divider."), ("R|BRK_DIV GND", None, "10 k bottom. Trip = 2.495 V x 21.5 = 53.6 V."),
   ("C|BRK_DIV GND", None, "1 nF filter on the divider."),
   ("U|BRK_GATE|LM393", "pin 3 (+) divider, pin 2 (-) reference, pin 1 output; second half unused: inputs to GND", "Comparator. Output goes high (through the pull-up) when VMOT is above the trip level."),
   ("R|BRK_12V BRK_GATE", None, "4.7 k pull-up of the open-collector output; it also charges the brake FET gate."),
   ("R|BRK_GATE BRK_DIV", None, "2.2 M positive feedback: about 0.8 V hysteresis so the clamp does not chatter."),
   ("Q|BRK_GATE BRK_R", "drain = resistor bank, source = GND", "Brake switch, 100 V FET."),
   ("R|VMOT BRK_M", None, "Brake resistors, upper pair (2 x 10 R 2 W in parallel)."),
   ("R|BRK_M BRK_R", None, "Brake resistors, lower pair. Total 10 ohm, four parts share the pulse energy."),
   ("R|BRK_GATE BRAKE_ACTIVE", None, "100 k top of the divider that tells the MCU the brake is on."), ("R|BRAKE_ACTIVE GND", None, "39 k bottom: 3.2 V when braking."),
  ]),
  ("Buck converters +12V, +5V, +5V_CM5 (TPS54560, three identical circuits)", BUCK_ROWS + [
   ("C|+12V GND", None, "Output capacitors of the 12 V rail (4 x 22 uF + 100 nF)."),
   ("C|+5V GND", None, "Output capacitors of the 5 V peripheral rail."),
   ("C|+5V_CM5 GND", None, "Output capacitors of the compute-module 5 V rail."),
  ]),
  ("+3V3 converter (TPS62933)", [
   ("D|V3IN +5V", None, "Schottky diode from +5V. With the second diode forms an OR, so neither source can feed the other."),
   ("D|V3IN VBUS_C", None, "Schottky diode from the USB-C port: USB alone can power the MCU for flashing."),
   ("U|B3_SW|TPS62933*", "VIN = V3IN, SW, BST, FB, SS; EN and RT open", "Synchronous 3 A buck. EN open = on, RT open = 500 kHz."),
   ("C|V3IN GND", None, "Input capacitors (10 uF + 100 nF)."), ("C|B3_BST B3_SW", None, "Bootstrap capacitor."),
   ("C|B3_SS GND", None, "Soft-start capacitor 33 nF."), ("L|B3_SW +3V3", None, "4.7 uH output inductor."),
   ("R|+3V3 B3_FB", None, "31.6 k top feedback: 0.8 V x 4.16 = 3.33 V."), ("R|B3_FB GND", None, "10 k bottom feedback."),
   ("C|+3V3 GND", None, "Output capacitors (2 x 22 uF + 100 nF)."),
  ]),
  ("Indicators", LED_ROWS),
 ],
 checks=[
  ("DS", "LM74700 SOT-23-6 pin numbers as drawn: 1 VCAP, 2 GND, 3 EN, 4 CATHODE, 5 GATE, 6 ANODE."),
  ("DS", "Ideal-diode FET direction: source to the fused input, drain to the output node, on both inputs."),
  ("CALC", "Ideal-diode loss at 15 A: 2 FETs x (7.5 A)^2 x about 9 milliohm (hot) = about 1.0 W on VIN; about 1.2 W on VMOT (7 milliohm part, hot)."),
  ("DS", "TPS2493 TSSOP-14 pin numbers: 1 UVEN, 2 VREF, 3 PROG, 4 TIMER, 5 OV, 6 IMON, 7 GND, 8 PG, 9 FLT, 10 NC, 11 OUT, 12 GATE, 13 SENSE, 14 VCC."),
  ("CALC", "Current limit = 50 mV / 2.5 milliohm = 20 A (18-22 A). Loss in the sense resistor at 15 A = 0.56 W."),
  ("RULE", "Power rating of sense resistor LR2512-21R0025F4 was not confirmed from its datasheet. It must be at least 1 W."),
  ("CALC", "FET power limit: VPROG = 4 V x 12.4 / 112.4 = 0.441 V; PLIM = 10 x 20 A x 0.441 V = 88 W. Compare with the IPB033N10N5LF safe-operating-area curve at 52 V for 1.5 ms."),
  ("CALC", "Fault timer = 10 nF x 4 V / 27 uA = about 1.5 ms. Retry about 0.2 s (duty under 1 %)."),
  ("CALC", "Inrush: 22 uA / 100 nF = 220 V/s. VMOT rail about 2.0 mF gives 0.44 A for 0.25 s at 52 V (23 W in the FET). +24V rail about 0.6 mF gives 0.13 A. Check against the FET's DC safe-operating-area line."),
  ("CALC", "VIN window (0.5 V diode drop included; thresholds 1.35 V rising, 1.25 V falling): on above 20.2 V, off below 18.7 V, off above 30.2 V. Divider 205 k / 5.1 k / 10 k."),
  ("CALC", "VMOT window: on above 19.2 V, off below 17.8 V, off above 52.5 V, back on below 49 V. Divider 357 k / 18 k / 10 k."),
  ("RULE", "VMOT over-voltage point 52.5 V +/-3 % (51.0-54.1 V) sits between the 50 V maximum supply setting and the 53.6 V brake level (52.5-54.7 V). Margins are small. Decide whether the tolerance stack is acceptable or whether 0.1 % resistors are needed."),
  ("CALC", "Current monitor: IMON = 48 x I x 2.5 milliohm = 0.12 V/A; 15 A reads 1.8 V; output clamps near 2.7 V, below the 3.3 V ADC limit."),
  ("CALC", "VIN_SENSE: 33 V gives 3.0 V. VMOT_SENSE: 55 V gives 2.67 V."),
  ("RULE", "PWR_LOSS divider (100 k / 15 k) gives 3.13 V at 24 V but 3.9 V at 30 V, above the 3.3 V supply. Current is limited to a few uA by the 100 k. Confirm MCU pin PC0 is 5 V tolerant in digital mode, or change 15 k to 12 k."),
  ("CALC", "Brake trip = 2.495 V x (205 k + 10 k) / 10 k = 53.6 V. Re-calculate the hysteresis made by the 2.2 M feedback resistor (design note says about 0.8 V)."),
  ("CALC", "Brake current = 53.6 V / 10 ohm = 5.4 A, 287 W peak in four 2 W resistors. Acceptable only as short pulses. Check the pulse-energy rating of RPL-12K10R0FT against the kinetic energy of the heaviest axis."),
  ("RULE", "Follower Q (MMBTA06, SOT-23) carries about 5 mA with about 37 V across it at VMOT = 53 V: about 0.2 W, close to the SOT-23 limit. Decide whether a larger package or a higher collector resistor is needed."),
  ("CALC", "TL431 bias = (11.3 V - 2.5 V) / 4.7 k = 1.9 mA, above its 1 mA minimum."),
  ("DS", "LM393 SOIC-8: 1 OUT A, 2 IN- A, 3 IN+ A, 4 GND, 5 IN+ B, 6 IN- B, 7 OUT B, 8 VCC. Inputs sit at 2.5 V with an 11.3 V supply: inside the common-mode range."),
  ("CALC", "Buck outputs: 0.8 V x (1 + 140 k / 10 k) = 12.0 V; 0.8 V x (1 + 53.6 k / 10 k) = 5.09 V. Frequency 400 kHz from RT = 243 k."),
  ("CALC", "Inductors: 15 uH for 12 V and 6.8 uH for 5 V give about 30 % ripple at 28 V in and 5 A. Check saturation current (6.5 A / 8.5 A parts) against the 6.3 A minimum switch current limit."),
  ("CALC", "Buck start voltage = 1.2 V x (1 + 2.2 M / 205 k) - 1.2 uA x 2.2 M = about 11.4 V."),
  ("CALC", "Compensation values (12 V: 12.4 k, 15 nF, 68 pF; 5 V: 10.7 k, 6.8 nF, 68 pF) came from the datasheet equations. Re-calculate crossover (about 14 kHz and 20 kHz) and phase margin."),
  ("CALC", "+3V3 = 0.8 V x (1 + 31.6 k / 10 k) = 3.33 V."),
  ("RULE", "The +3V3 converter is fed through an SS14 diode (1 A). Add up the 3.3 V load (MCU, hub, SD card, ten driver logic supplies, LEDs) and confirm the input current stays under 1 A, or fit a larger diode."),
  ("RULE", "There is no surge suppressor on VMOT (none exists with 48 V stand-off and a clamp below 55 V). Protection is the over-voltage lock-out, 2 mF of capacitance and the brake clamp. Decide if this is acceptable."),
  ("RULE", "If a 48 V supply is unplugged and reconnected reversed within about a minute, the still-charged capacitors plus the reversed supply put up to 96 V across the LM74700 (75 V limit). The bleeder reduces the window. Decide if this needs a hardware fix."),
  ("CALC", "Bleeder: 9.4 k across about 2 mF, time constant about 19 s; loss at 48 V = 0.245 W shared by two 1206 parts."),
  ("MEAS", "On the prototype: start-up into real loads over the whole input range, short-circuit trip and retry, live plug-in overshoot at VIN_P / VMOT_P (limit 65 V), load-step response of every rail, catch-diode temperature at full load, hold-up time after power loss."),
 ])

# ------------------------------------------------------------------------------------------------------------------------------
chapter(key="mcu", sheets=["mcu"], title="MCU core (STM32H743IIT6)",
 purpose="""The real-time controller. It runs Klipper or Marlin firmware, generates step pulses, reads sensors and switches heaters and fans.
This sheet holds the MCU with its supply decoupling, 25 MHz crystal, reset and boot buttons, debug connector, settings EEPROM, status LED,
expansion header and test points. Every I/O pin and its use is listed in the MCU pin table in chapter 3.""",
 blocks=[
  ("MCU and its supplies", [
   ("U|OSC_IN|STM32*", "see pin table", "Main controller. VBAT is tied to +3V3 (no backup battery). PDR_ON is tied high so the internal power-down reset is always active. VREF+ is tied to VDDA."),
   ("C|+3V3 GND|100n", None, "100 nF decoupling: one per VDD pin (14), one for VBAT, one for the EEPROM. Each must sit at its pin."),
   ("C|+3V3 GND|4.7u", None, "Bulk capacitor for the VDD pins."), ("C|+3V3 GND|1u", None, "Decoupling of the USB transceiver supply pin VDD33_USB."),
   ("C|VCAP? GND", None, "2.2 uF on each VCAP pin: output capacitors of the MCU's internal 1.2 V core regulator. Value and low ESR are required by ST."),
   ("FB|+3V3 VDDA", None, "Ferrite bead feeding the analog supply. Keeps digital switching noise out of the ADC supply and reference."),
   ("C|VDDA GND", None, "Analog supply and reference decoupling (1 uF + 2 x 100 nF)."),
  ]),
  ("Clock, reset, boot, debug", [
   ("Y|OSC_IN", "pins 1 and 3 crystal, 2 and 4 GND", "25 MHz crystal, 10 pF load. Accurate clock for USB, CAN and step timing."),
   ("C|OSC_* GND", None, "12 pF load capacitors: 2 x (10 pF - about 4 pF stray) = 12 pF."),
   ("C|NRST GND", None, "100 nF on reset as ST recommends; filters glitches."), ("SW|NRST GND", None, "Reset button."),
   ("R|BOOT0 GND", None, "10 k pull-down: normal start from flash."),
   ("R|+3V3 BOOT0_BTN", None, "1 k feeding the boot button, so pressing it cannot short the supply if BOOT0 is also driven."),
   ("SW|BOOT0_BTN BOOT0", None, "Boot button: hold while resetting to enter the built-in USB/UART loader."),
   ("J|SWDIO", "ARM 10-pin 1.27 mm: 1 +3V3, 2 SWDIO, 3 GND, 4 SWCLK, 5 GND, 6 SWO, 9 GND, 10 NRST", "Debug and programming connector, standard Cortex pinout."),
  ]),
  ("EEPROM, status LED, expansion header, test points", [
   ("U|I2C_SCL|24C32*", "address pins and WP to GND", "32 kbit EEPROM for firmware settings (Marlin). Address 0x50, write protection off."),
   ("R|+3V3 I2C_S*", None, "2.2 k I2C pull-ups, shared with the expansion header."),
   ("R|STATUS_LED LED_STATUS", None, "1 k LED resistor."), ("D|GND LED_STATUS", None, "Blue status LED driven by the MCU."),
   ("J|EXP_TX", "1 +3V3, 2 +5V, 3-4 GND, 5 TX, 6 RX, 7 SCL, 8 SDA, 9-13 GPIO, 14 NRST", "Expansion header: spare UART, I2C and five GPIO for future add-ons."),
   ("TP|*", None, "Test pad for bring-up and production test. The value names the net."),
  ]),
 ],
 checks=[
  ("DS", "Every VDD / VSS / VDDA / VREF+ / VCAP / VBAT / PDR_ON pin of the LQFP-176 package against ST datasheet DS12110. The tool check found 14 VDD pins, and there are 14 x 100 nF."),
  ("DS", "VCAP capacitors: 2.2 uF each, low ESR, as required for the internal regulator."),
  ("DS", "Every signal in the MCU pin table can really use the listed peripheral on that pin (alternate-function table). This was checked by script against ST's pin data file; a human spot check of the timers, ADC3 channels, SDMMC1, FDCAN1 and USB pins is still advised."),
  ("RULE", "USB device mode without VBUS sensing: PA9 is used as a UART pin, so the firmware must switch VBUS sensing off. Confirm this is acceptable."),
  ("RULE", "PC2_C and PC3_C are the direct analog pads (ADC3 channels 0 and 1). Confirm the firmware can open the analog switches as needed and that the two current-monitor signals are on valid ADC3 inputs."),
  ("CALC", "Crystal load: 2 x (10 pF - stray). With 4 pF stray this is 12 pF. Check drive level and the crystal's ESR against ST application note AN2867."),
  ("CALC", "BOOT0 when the compute module drives it through 1 k against the 10 k pull-down: 3.0 V, above the high threshold."),
  ("RULE", "No external reset supervisor. Brown-out reset level is an option-byte setting and must be programmed in production (level 3 advised)."),
  ("MEAS", "Clock start-up, ADC noise with motors running."),
 ])

# ------------------------------------------------------------------------------------------------------------------------------
chapter(key="drvpwr", sheets=["drvpwr"], title="Driver gate supply (+12V_GATE from VMOT)",
 purpose="""A fourth TPS54560 converter makes 12 V for the gate drivers of all ten stepper drivers. It is fed from VMOT, not from the 24 V rail,
so the gate supply is present whenever the bridges have power. The TMC5160 datasheet warns that the gate supply must not disappear while the motor supply is present.""",
 blocks=[("Buck converter", BUCK_ROWS + [
   ("C|VMOT GND", None, "Input capacitors (2 x 2.2 uF 100 V + 100 nF)."),
   ("C|+12V_GATE GND", None, "Output capacitors (2 x 22 uF + 100 nF)."),
  ] + LED_ROWS)],
 checks=[
  ("RULE", "TPS54560 input limit is 60 V (65 V absolute). VMOT can reach the brake level, up to 54.7 V. Margin is about 5 V. Decide if this is enough, including switching spikes at the VIN pin."),
  ("CALC", "Output 0.8 V x 15 = 12.0 V. Inductor 47 uH, 1.5 A part. Load is ten drivers' gate charge and analog supply: estimate about 0.3-0.5 A; confirm."),
  ("CALC", "Compensation 4.32 k, 82 nF, 180 pF for 47 uH and 44 uF: re-calculate."),
  ("DS", "Catch diode SS210 (100 V, 2 A) is adequate for 55 V input and 1.5 A."),
  ("RULE", "EN is left open (always on). The converter therefore starts at its own 4.3 V under-voltage level while VMOT ramps behind the hot-swap switch. Decide whether it needs an enable divider like the 24 V bucks."),
 ])

# ------------------------------------------------------------------------------------------------------------------------------
chapter(key="drv", sheets=[f"drv{i}" for i in range(1, 11)], title="Stepper driver channel (TMC5160A + 8 MOSFETs), 10 identical channels",
 purpose="""Each channel is a TMC5160A controller with two external full bridges (eight 100 V MOSFETs) for one two-phase stepper motor, up to 4.6 A RMS.
The MCU gives step and direction pulses and configures the driver over a shared SPI bus (SPI1); each driver has its own chip-select, enable and diagnostic line.
Only channel 1 is drawn and listed here. Channels 2 to 10 are the same circuit; appendix B lists the matching part numbers.
Net names in this chapter are written Mn_xxx; n is the channel number.""",
 blocks=[
  ("Controller and its supplies", [
   ("U|M_CS|TMC5160*", "see pin table", "Stepper controller and gate driver. SD_MODE and SPI_MODE are tied high: step/direction inputs with SPI configuration. CLK is tied to GND: internal clock. Encoder and DcStep pins are unused."),
   ("R|+12V_GATE M_VG", None, "1 ohm from the shared 12 V gate rail. Isolates this driver's gate-current pulses from the other nine."),
   ("C|M_VG GND", None, "Local 12 V storage (4.7 uF + 100 nF) at pins 12VOUT and VSA. External-supply mode from datasheet figure 3.2: VSA and 12VOUT are fed with 12 V so the internal regulator does not have to drop 48 V."),
   ("C|M_5V GND", None, "2.2 uF on 5VOUT, the internal 5 V regulator output."),
   ("R|M_5V M_VCC", None, "2.2 ohm from 5VOUT to VCC: filters the digital supply as in the datasheet's standard circuit."),
   ("C|M_VCC GND", None, "470 nF on VCC."), ("C|+3V3 GND", None, "100 nF on VCC_IO (3.3 V logic supply; sets the logic levels to match the MCU)."),
   ("C|VMOT GND|100n*", None, "100 nF at the VS pin."),
   ("C|M_CPI M_CPO", None, "22 nF charge-pump flying capacitor, 100 V rated."),
   ("C|M_VCP VMOT", None, "100 nF charge-pump storage capacitor, referred to VMOT."),
   ("R|+3V3 M_CS", None, "10 k pull-up on chip select: the driver ignores the SPI bus while the MCU is in reset."),
   ("R|+3V3 M_ENN", None, "10 k pull-up on the enable input (active low): bridges stay off until something actively enables them."),
   ("R|+3V3 M_DIAG", None, "10 k pull-up on DIAG1 (stall / fault output to the MCU)."),
  ]),
  ("Bridges (two per channel: coil A and coil B)", [
   ("C|M_C?? M_O??", None, "220 nF bootstrap capacitor of one half-bridge: supplies the high-side gate driver."),
   ("R|M_H?? M_GH??", None, "10 ohm high-side gate resistor: sets switching speed and damps ringing."),
   ("R|M_L?? M_GL??", None, "10 ohm low-side gate resistor."),
   ("Q|VMOT M_GH??", "drain VMOT, source = motor output", "High-side MOSFET, 100 V 7 milliohm."),
   ("Q|M_GL?? M_RS?", "drain = motor output, source = sense resistor", "Low-side MOSFET."),
   ("C|M_O?? GND", None, "1 nF 100 V on each motor output: reduces ringing and radio noise from the cable (datasheet figure 3.5)."),
   ("R|M_RS? GND", None, "50 milliohm 2 W sense resistor of one coil. Full-scale current = 0.325 V / 0.05 ohm = 6.5 A peak, 4.6 A RMS."),
   ("R|M_RS? M_SR?H", None, "47 ohm from the sense resistor to the positive sense input."),
   ("R|GND M_SR?L", None, "47 ohm from GND at the sense resistor to the negative sense input. The pair should be routed as a Kelvin connection."),
   ("C|M_SR?H M_SR?L", None, "2.2 nF across the sense inputs: with the 47 ohm resistors removes switching spikes."),
   ("C|VMOT GND|4.7u*", None, "4.7 uF 100 V ceramic at each bridge: supplies the fast edge current."),
   ("C|VMOT GND|100u*", None, "100 uF 63 V polymer-hybrid bulk capacitor per channel: carries chopper ripple current."),
   ("J|M_OA1", "1 A1, 2 A2, 3 B1, 4 B2", "Motor connector, Micro-Fit 3.0 2 x 2."),
  ]),
 ],
 checks=[
  ("DS", "TMC5160A-TA pin numbers against the datasheet (TQFP-48 with exposed pad), every pin in the pin table of section 7.3."),
  ("DS", "Mode pins: SD_MODE = 1 and SPI_MODE = 1 select step/direction with SPI. CLK = GND selects the internal oscillator. TST_MODE = GND."),
  ("DS", "External gate-supply connection (figure 3.2): VSA and 12VOUT tied together and fed with 12 V; 5VOUT 2.2 uF; VCC through 2.2 ohm with 470 nF."),
  ("RULE", "Voltage limits: datasheet operating limit VS 55 V (60 V absolute). VMOT can reach 54.7 V at the brake level. Margin is small; decide if acceptable with the 50 V maximum supply rule."),
  ("CALC", "Sense: 0.325 V / 0.05 ohm = 6.5 A peak = 4.6 A RMS. Loss per resistor at full current: about 1.06 W in a 2 W part."),
  ("CALC", "Bootstrap 220 nF against gate charge 30 nC: ratio over 7 x 100; adequate. Charge-pump capacitors per datasheet: 22 nF and 100 nF."),
  ("CALC", "Gate resistor 10 ohm with the driver's programmable strength: check switching time and shoot-through margin (BBM time) for Qg 30 nC, Qgd 6 nC."),
  ("DS", "MOSFET pad numbers (TDSON-8): 1-3 source, 4 gate, 5 drain tab. This had a bug earlier in the project (now fixed and checked by script); please re-check by eye."),
  ("RULE", "Motor supply present, 24 V supply absent: +3V3 is 0 V, so the enable pull-up cannot hold ENN high. The design relies on the driver's own VCC_IO under-voltage reset to keep the bridges off. Confirm from the datasheet."),
  ("RULE", "Ten drivers share SPI1 clock, data-in and data-out without series resistors. Bus length across the board is about 250 mm. Decide whether series termination at the MCU is needed, and confirm SDO is high-impedance when CS is high."),
  ("RULE", "DIAG0 is not connected (errors are read over SPI). Confirm this is acceptable."),
  ("RULE", "No temperature sensing of the bridge MOSFETs and no common-mode filter on the motor cable."),
  ("MEAS", "Bridge switching waveforms, ringing at 48 V, MOSFET temperature at rated current, stall detection."),
 ])

# ------------------------------------------------------------------------------------------------------------------------------
chapter(key="safety", sheets=["safety"], title="Safety chain, heaters, SSR outputs, driver enable gating",
 purpose="""Hardware that forces a safe state without help from firmware. SAFE_OK is high only when the emergency-stop loop is closed AND the MCU
drives SAFE_EN high. When SAFE_OK is low: the 24 V heater bus is switched off, both heater/SSR gate drivers are disabled, and every stepper driver is disabled.
The MCU pins float during reset, so pull-downs make that state safe as well. Two hotend heater outputs (low-side MOSFET, 8 A fuse each) and two
control outputs for external solid-state relays (bed and chamber) are on this sheet.""",
 blocks=[
  ("Emergency-stop loop and SAFE_OK logic", [
   ("J|ESTOP_A ESTOP_B", "pin 1 loop out, pin 2 loop return", "Connector for a normally-closed stop switch or door switch. A jumper plug is fitted when unused."),
   ("R|+24V ESTOP_A", None, "4.7 k feed from 24 V. Gives 1.4 mA wetting current and survives a loop wire shorted to GND."),
   ("R|ESTOP_B ESTOP_OK", None, "10 k series, upper part of the divider."), ("R|ESTOP_OK GND", None, "2.0 k bottom: 2.9 V when the loop is closed, 0 V when open or broken."),
   ("C|ESTOP_OK GND", None, "100 nF filter against noise picked up by the loop cable."),
   ("D|ESTOP_B GND", None, "600 W bidirectional surge suppressor on the loop return."),
   ("R|ESTOP_OK ESTOP_SENSE", None, "1 k to an MCU input so firmware can report that the loop is open."),
   ("R|SAFE_EN GND", None, "10 k pull-down: MCU in reset or not programmed means not safe."),
   ("U|SAFE_OK ESTOP_OK|74LVC1G08", "inputs ESTOP_OK and SAFE_EN, output SAFE_OK", "AND gate that makes SAFE_OK. Its inputs tolerate 5 V."),
   ("U|SAFE_BAD|74LVC1G04", "input SAFE_OK, output SAFE_BAD", "Inverter: SAFE_BAD is the opposite of SAFE_OK, used by the driver-enable gates."),
   ("C|+3V3 GND", None, "100 nF decoupling at each logic IC."),
   ("R|SAFE_OK LED_SAFE", None, "1 k LED resistor."), ("D|GND LED_SAFE", None, "Green LED: lit when the machine is allowed to heat and move."),
  ]),
  ("Switched heater bus +24V_HTR", [
   ("U|HTR_GATE|LM74502*", "VS +24V, EN/UVLO SAFE_OK, OV GND, GATE, SRC = switched bus, VCAP", "High-side switch controller. Turns the bus FET on only while SAFE_OK is high. A heater MOSFET that failed short can still be switched off this way. OV tied to GND = over-voltage function off."),
   ("C|HTR_VCAP +24V", None, "Charge-pump capacitor between VCAP and VS."), ("C|+24V GND", None, "100 nF supply bypass."),
   ("Q|HTR_GATE", "drain +24V, source +24V_HTR", "Heater-bus switch, 60 V 6 milliohm."),
   ("C|+24V_HTR GND", None, "4.7 uF on the switched bus."),
  ]),
  ("Hotend heater outputs HE0 and HE1", [
   ("U|HE0_DRV|UCC27524*", "INA HE0, INB HE1, ENA and ENB = SAFE_OK, supply +12V", "Dual gate driver. Drives the heater FET gates with 12 V (low loss) and has hardware enable pins tied to SAFE_OK."),
   ("C|+12V GND", None, "Gate-driver supply bypass."),
   ("R|HE? GND", None, "10 k pull-down on the MCU heater signal: heater off while the MCU pin floats."),
   ("R|HE?_DRV HE?_G", None, "22 ohm gate resistor."), ("R|HE?_G GND", None, "100 k gate pull-down: FET off if the driver is unpowered."),
   ("Q|HE?_G", "drain = heater return, source GND", "Low-side heater switch, 60 V 6 milliohm."),
   ("F|+24V_HTR HE?_P", None, "8 A fast fuse per heater output (soldered type). Protects wiring and connector."),
   ("D|HE?_P HE?_N", None, "Schottky across the output: clamps the turn-off spike from cable inductance."),
   ("R|HE?_P LED_HE?", None, "10 k LED resistor."), ("D|HE?_N LED_HE?", None, "Red LED across the output: lit while the heater is on."),
   ("J|HE?_P HE?_N", "pin 1 fused +24 V, pin 2 switched return", "Heater screw terminal."),
  ]),
  ("SSR control outputs (bed, chamber)", [
   ("U|BED_DRV|UCC27524*", "INA BED_SSR, INB CHAMBER_SSR, enables = SAFE_OK", "Second dual gate driver, used here for its hardware enable."),
   ("R|*_SSR GND", None, "10 k pull-down on the MCU signal."),
   ("R|*_DRV *_G", None, "100 ohm gate resistor."), ("R|*_G GND", None, "100 k gate pull-down."),
   ("Q|*_G *_N|2N7002", "drain = SSR minus, source GND", "Small low-side switch for the relay's control input (a few mA)."),
   ("F|+24V_HTR *_P", None, "100 mA resettable fuse: the output survives a short."),
   ("R|*_P LED_*", None, "10 k LED resistor."), ("D|*_N LED_*", None, "Red LED: lit while the relay is commanded on."),
   ("J|*_P *_N", "pin 1 +24 V (fused), pin 2 switched return", "Connector to the external solid-state relay's DC control input."),
  ] + LED_ROWS),
  ("Stepper enable gating", [
   ("U|M*_ENN|74LVC32*", "each gate: inputs Mn_EN (from MCU) and SAFE_BAD, output Mn_ENN (to driver)", "OR gates. A driver is enabled (ENN low) only when the MCU asks for it AND the machine is safe. Unused gates have their inputs tied to GND."),
   ("R|+3V3 M*_EN", None, "10 k pull-up on each MCU enable signal: drivers disabled while the MCU pin floats."),
  ]),
 ],
 checks=[
  ("CALC", "ESTOP_OK level: 24 V x 2.0 / (4.7 + 10 + 2.0) = 2.87 V. At 30 V supply it is 3.6 V: above 3.3 V. The AND gate input tolerates 5 V; the MCU pin PC1 sees it through 1 k. Confirm PC1 is 5 V tolerant."),
  ("DS", "ESTOP_OK also drives the EN/UVLO pin of the toolhead power switch (CAN sheet) and SAFE_OK the heater-bus switch. Check the LM74502 enable threshold (about 1.2 V) against 2.87 V and 3.3 V logic, and its pin numbers: 1 EN/UVLO, 2 GND, 3 NC, 4 VCAP, 5 VS, 6 GATE, 7 OV, 8 SRC."),
  ("DS", "LM74502 drives a single FET with drain to supply and source to load (plain load switch, no reverse blocking). Confirm this connection with the datasheet."),
  ("DS", "UCC27524: enable pins have internal pull-ups, so they must be driven low to disable: SAFE_OK does this. Input thresholds suit 3.3 V logic. Pins: 1 ENA, 2 INA, 3 GND, 4 INB, 5 OUTB, 6 VDD, 7 OUTA, 8 ENB."),
  ("CALC", "Heater FET loss at 8 A: 64 x 6 milliohm = 0.4 W. Fuse 8 A fast, FET 60 V."),
  ("RULE", "Failure analysis: list every single fault (MCU pin stuck high, AND gate output stuck high, heater FET short, bus FET short) and confirm that no single fault leaves a heater on. A stuck-high SAFE_OK defeats both the bus switch and the gate-driver enable; decide if a second independent path is needed for the product's safety claim."),
  ("RULE", "Thermal runaway protection is firmware only (plus the MCU watchdog). No independent hardware over-temperature cut-out is on the board; a thermal fuse on the heater is assumed."),
  ("DS", "74LVC32A truth table gives ENN = EN OR SAFE_BAD; TMC5160 DRV_ENN is active low."),
  ("MEAS", "Open the stop loop while heating and moving: heater bus, heater LEDs and driver enables must drop with firmware halted."),
 ])

# ------------------------------------------------------------------------------------------------------------------------------
chapter(key="fans", sheets=["fans"], title="Fans (6 PWM outputs with tachometer input, 1 always-on)",
 purpose="""Six 12 V fan outputs switched on the low side by small MOSFETs with PWM from MCU timers, each with a tachometer input.
One extra connector gives permanent 12 V. All fans share one 3 A resettable fuse.""",
 blocks=[("Fan supply and outputs", [
   ("F|+12V +12V_FAN", None, "3 A resettable fuse for all fan outputs: a shorted fan cannot pull down the 12 V rail."),
   ("C|+12V_FAN GND", None, "10 uF on the fan rail."),
   ("R|FAN? FAN?_G", None, "100 ohm gate resistor."), ("R|FAN?_G GND", None, "10 k gate pull-down: fan off while the MCU pin floats."),
   ("Q|FAN?_G", "drain = fan minus, source GND", "Low-side fan switch, 30 V logic-level FET."),
   ("D|+12V_FAN FAN?_N", None, "Schottky freewheel diode across the fan."),
   ("R|+12V_FAN LED_FAN?", None, "4.7 k LED resistor."), ("D|FAN?_N LED_FAN?", None, "Green LED across the output."),
   ("J|FAN?_N", "1 switched minus, 2 +12 V, 3 tach", "Fan connector, JST XH 3-pin."),
   ("J|GND +12V_FAN", "1 GND, 2 +12 V", "Always-on fan connector."),
  ] + din("TACH?_RAW", "TACH?", "tach"))],
 checks=[
  ("CALC", "AO3400A at 3.3 V gate drive: on-resistance about 50 milliohm; at 1 A fan current loss is 0.05 W."),
  ("RULE", "Fans are switched on the low side, so a 3-wire fan's tach signal is chopped by the PWM. Reading is reliable only at 100 % or with firmware filtering. 4-wire PWM fans are not supported. Accepted limitation; confirm."),
  ("CALC", "PWM timers: FAN1-4 on TIM4 channels 1-4, FAN5-6 on TIM8 channels 1-2."),
  ("DS", "AO3400A SOT-23 pins: 1 gate, 2 source, 3 drain."),
 ])

# ------------------------------------------------------------------------------------------------------------------------------
chapter(key="inputs", sheets=["inputs"], title="Endstops, filament sensors, probes",
 purpose="""Sixteen general digital inputs (6 endstops, 8 filament sensors), a BLTouch port and a universal probe port.
Every input has the same protection: pull-up, 10 k series resistor, Schottky clamp and 10 nF. Sensors are powered from fused 5 V; the probe can use 5 V or 24 V.""",
 blocks=[
  ("Sensor supplies", [
   ("F|+5V +5V_IO", None, "750 mA resettable fuse for all 5 V sensor supplies."), ("C|+5V_IO GND", None, "10 uF on the sensor 5 V rail."),
   ("F|+24V +24V_IO", None, "200 mA resettable fuse for a 24 V inductive probe."), ("C|+24V_IO GND", None, "1 uF on the probe 24 V rail."),
  ]),
  ("Endstop and filament inputs (14 identical circuits)", [
   ("J|ES?_RAW", "1 +5 V, 2 GND, 3 signal", "Endstop connector."), ("J|FIL?_RAW", "1 +5 V, 2 GND, 3 signal", "Filament-sensor connector."),
  ] + din("ES?_RAW", "ES?", "endstop") + din("FIL?_RAW", "FIL?", "filament sensor")),
  ("BLTouch port", [
   ("J|BLT_RAW", "1 GND, 2 +5 V, 3 servo, 4 GND, 5 signal", "BLTouch / CR-Touch connector."),
   ("R|BLT_SERVO BLT_SERVO_O", None, "100 ohm series on the servo output: protects the MCU pin against a short."),
   ("R|BLT_SERVO GND", None, "10 k pull-down: defined level while the MCU pin floats."),
   ("D|BLT_SERVO|BAT54S", "pin 3 = BLT_SERVO", "Clamp on the servo output line."),
  ] + din("BLT_RAW", "BLT_SIG", "BLTouch signal")),
  ("Universal probe port", [
   ("JP|PROBE_V", "1 +5 V, 2 probe supply, 3 +24 V", "Jumper selects the probe supply voltage."),
   ("JP|PROBE_PULL", "1 +3V3, 2 pull resistor, 3 GND", "Jumper selects pull-up (NPN sensor or switch) or pull-down (PNP sensor)."),
   ("R|PROBE_PULL PROBE_RAW", None, "4.7 k pull resistor selected by the jumper."),
   ("J|PROBE_RAW", "1 supply, 2 GND, 3 signal", "Probe connector."),
   ("R|PROBE_RAW PROBE_SIG", None, "10 k series resistor (same protection as the other inputs)."),
   ("C|PROBE_SIG GND", None, "10 nF filter."), ("D|PROBE_SIG|BAT54S", "pin 3 = PROBE_SIG", "Clamp to GND and +3V3."),
  ]),
 ],
 checks=[
  ("CALC", "24 V on a signal pin: (24 - 3.6) / 10 k = 2 mA into the clamp, which the +3V3 rail must absorb (its load is far higher, so the rail does not rise)."),
  ("CALC", "PNP 24 V probe with pull-down selected: divider 10 k series into the clamp: signal is clamped at 3.6 V; with 4.7 k pull-down the low level is 0 V. NPN open-collector with pull-up 4.7 k to 3.3 V: correct levels."),
  ("RULE", "A 5 V push-pull sensor output drives 0.14 mA through the 10 k into the clamp continuously. Acceptable; confirm."),
  ("DS", "BAT54S pins: 1 anode of diode A (GND), 2 cathode of diode B (+3V3), 3 common (signal). A swapped part would short +3V3 to GND through two diodes; check the footprint orientation."),
  ("DS", "BLTouch servo signal is 3.3 V PWM from TIM1 channel 1; BLTouch accepts 3.3 V logic. Its output is open-drain in the recommended mode."),
 ])

# ------------------------------------------------------------------------------------------------------------------------------
chapter(key="temps", sheets=["temps"], title="Temperature inputs (4 thermistor / PT1000, 2 thermocouple)",
 purpose="""Four inputs for NTC thermistors, each switchable to PT1000 by a jumper, read by ADC3 of the MCU against the filtered analog supply VDDA.
Two thermocouple inputs use MAX31856 converters on the SPI2 bus (shared with the accelerometer header).""",
 blocks=[
  ("Thermistor inputs (4 identical)", [
   ("J|TH?_RAW GND", "1 sensor, 2 GND", "Thermistor connector."),
   ("R|VDDA TH?_RAW", None, "4.7 k 0.1 % pull-up to VDDA. The ADC reference is also VDDA, so the reading is ratiometric and supply drift cancels."),
   ("R|VDDA TH?_PT", None, "1.27 k 0.1 %, switched in parallel by the jumper: 4.7 k parallel 1.27 k = 1.0 k, the right pull-up for a PT1000."),
   ("JP|TH?_PT", "closed = PT1000 mode", "PT1000 jumper."),
   ("R|TH?_RAW TH?", None, "4.7 k series resistor: protects the ADC pin if 24 V touches the sensor wire, and with the capacitor filters noise."),
   ("C|TH? GND", None, "100 nF at the ADC pin: noise filter and charge reservoir for the sampling capacitor."),
   ("D|TH?|BAT54S", "pin 3 = ADC pin", "Clamp to GND and +3V3."),
  ]),
  ("Thermocouple inputs (2 identical)", [
   ("U|TC?_P|MAX31856*", "T+ and T- from the terminal, BIAS tied to T-, SPI on SPI2, own chip select", "Thermocouple converter with cold-junction compensation and fault detection. DRDY and FAULT pins are not used; status is read over SPI."),
   ("R|TC?_SDO SPI2_MISO", None, "33 ohm in the data-out line: two converters and the accelerometer share MISO; the resistor limits current if two outputs ever drive at once."),
   ("C|+3V3 GND", None, "100 nF on AVDD and on DVDD of each converter."),
   ("C|TC?_P TC?_N", None, "10 nF across the thermocouple input: differential noise filter (datasheet typical circuit)."),
   ("R|+3V3 TC?_CS", None, "10 k pull-up on chip select: deselected while the MCU is in reset."),
   ("J|TC?_P TC?_N", "1 = +, 2 = -", "Thermocouple screw terminal, 3.5 mm."),
  ]),
 ],
 checks=[
  ("CALC", "NTC 100 k: at 25 C the divider gives 3.3 x 100 / 104.7 = 3.15 V; at 250 C (about 110 ohm) 0.076 V. Resolution at the hot end with a 16-bit ADC is adequate; confirm against the firmware tables (4.7 k pull-up)."),
  ("CALC", "PT1000 with 1.0 k pull-up: 0 C gives 1.65 V, 300 C (2120 ohm) gives 2.24 V. Sensor current 1.1-1.65 mA: check self-heating."),
  ("RULE", "The BAT54S clamp leaks (up to about 2 uA at 25 C, more when hot) into a source resistance of up to 9 k: error up to about 18 mV at room temperature on a 100 k NTC. Small at printing temperatures. Decide if a low-leakage clamp (BAV199) is wanted."),
  ("RULE", "The clamp goes to +3V3, not VDDA. Confirm."),
  ("DS", "MAX31856 TSSOP-14 pins: 1 AGND, 2 BIAS, 3 T-, 4 T+, 5 AVDD, 6 DNC, 7 DRDY, 8 DVDD, 9 CS, 10 SCK, 11 SDO, 12 SDI, 13 FAULT, 14 DGND. BIAS to T- as in the datasheet."),
  ("RULE", "Thermocouple inputs have no series resistors or ferrites and no protection against 24 V on the terminal. Decide if needed."),
  ("DS", "ADC channels: TH0 PF3 = ADC3 input 5, TH1 PF4 = input 9, TH2 PF5 = input 4, TH3 PF6 = input 8."),
 ])

# ------------------------------------------------------------------------------------------------------------------------------
chapter(key="misc", sheets=["misc"], title="microSD, RGB LED output, beeper, accelerometer header, serial TFT port",
 purpose="""Small peripherals: a microSD socket on the MCU's 4-bit SDMMC1 interface, a level-shifted data output for addressable RGB LEDs,
a passive beeper, a header for an accelerometer breakout on SPI2, and a 5-pin serial port for a touch screen (used with Marlin when no compute module is fitted).""",
 blocks=[
  ("microSD", [
   ("J|SD_D0", "DAT0-3, CMD, CLK, VDD, VSS, card detect", "microSD socket with card-detect switch."),
   ("R|SD_CK SD_CLK_C", None, "22 ohm series on the clock at the MCU side: damps reflections."),
   ("R|+3V3 SD_DET", None, "10 k pull-up on card detect (switch closes to GND)."),
   ("R|+3V3 SD_*", None, "47 k pull-ups on the four data lines and CMD, as the SD specification requires."),
   ("C|+3V3 GND", None, "Card supply bypass (10 uF + 100 nF): absorbs the insertion surge."),
  ]),
  ("RGB LED output", [
   ("U|RGB_5V|74AHCT*", "input RGB (3.3 V), output RGB_5V, output-enable to GND, supply +5V_RGB", "Buffer with TTL input thresholds on a 5 V supply: converts the 3.3 V MCU signal to the 5 V level the LEDs need."),
   ("R|RGB GND", None, "10 k pull-down: output low while the MCU pin floats."),
   ("R|RGB_5V RGB_OUT", None, "330 ohm series: damps ringing on the cable and protects the buffer."),
   ("C|+5V_RGB GND", None, "220 uF bulk for the LED strip plus 100 nF at the buffer."),
   ("F|+5V +5V_RGB", None, "1.5 A resettable fuse for the LED strip supply."),
   ("J|RGB_OUT", "1 +5 V, 2 data, 3 GND", "RGB LED connector."),
  ]),
  ("Beeper", [
   ("R|BEEPER BEEP_G", None, "100 ohm gate resistor."), ("R|BEEP_G GND", None, "10 k gate pull-down."),
   ("Q|BEEP_G", "drain = beeper minus, source GND", "Low-side switch."),
   ("BZ|BEEP_N", "1 +5 V, 2 switched", "Passive beeper, driven with a tone from TIM3 channel 4."),
   ("D|+5V BEEP_N", None, "Freewheel diode across the beeper coil."),
  ]),
  ("Accelerometer header", [
   ("J|ACCEL_CS", "1 +3V3, 2 GND, 3 SCK, 4 MISO, 5 MOSI, 6 CS, 7 +5 V, 8 GND", "Header for an ADXL345 / LIS2DW breakout (input shaping)."),
   ("R|+3V3 ACCEL_CS", None, "10 k pull-up on chip select."),
  ]),
  ("Serial TFT port", [
   ("F|+5V +5V_TFT", None, "750 mA resettable fuse for the screen supply."), ("C|+5V_TFT GND", None, "10 uF on the screen supply."),
   ("J|TFT_RST", "1 +5 V, 2 GND, 3 TX (board to screen), 4 RX, 5 reset", "Serial touch-screen connector, common 5-pin order."),
   ("R|TFT_TX TFT_TX_O", None, "100 ohm series on the transmit line."), ("D|TFT_TX_O|BAT54S", "pin 3 = line", "Clamp on the transmit line."),
   ("R|TFT_RX_RAW TFT_RX", None, "1 k series on the receive line: limits current from a 5 V screen output into the clamp to 1.4 mA."),
   ("R|+3V3 TFT_RX", None, "10 k pull-up: line idles high with no screen fitted."), ("D|TFT_RX|BAT54S", "pin 3 = line", "Clamp on the receive line."),
   ("R|NRST TFT_RST", None, "1 k from the MCU reset line: the screen is reset together with the MCU."),
  ]),
 ],
 checks=[
  ("DS", "SDMMC1 pins: D0 PC8, D1 PC9, D2 PC10, D3 PC11, CK PC12, CMD PD2. Socket DM3AT pin numbers against the Hirose drawing."),
  ("RULE", "No ESD protection array on the SD lines (socket is inside the enclosure). Decide if needed."),
  ("DS", "74AHCT1G125: pin 1 output-enable (low = on), 2 input, 3 GND, 4 output, 5 supply. High threshold 2.0 V at 5 V supply."),
  ("RULE", "TFT pin order (5V, GND, TX, RX, RST) follows common BTT/MKS screens; no standard exists. Confirm against the screen to be sold with the printer."),
  ("CALC", "Beeper: 42 ohm at 5 V = 120 mA peak through the AO3400A."),
 ])

# ------------------------------------------------------------------------------------------------------------------------------
chapter(key="can", sheets=["can"], title="CAN-FD toolhead port",
 purpose="""One connector carries switched 24 V and a CAN-FD bus to a toolhead board. The transceiver connects the MCU's FDCAN1 to the bus.
Toolhead power is switched by the emergency-stop loop only (not by firmware), and has its own 5 A fuse.""",
 blocks=[
  ("Transceiver", [
   ("U|CANH|TCAN*", "TXD, RXD to MCU; VCC +5V; VIO +3V3; STB to GND", "CAN-FD transceiver. VIO sets its logic level to 3.3 V. STB low = normal mode always."),
   ("C|+5V GND", None, "100 nF on VCC."), ("C|+3V3 GND", None, "100 nF on VIO."),
   ("R|+3V3 CAN_TX", None, "10 k pull-up on TXD: bus stays recessive (idle) while the MCU is in reset."),
   ("D|CANH CANL|NUP*", "1 CANH, 2 CANL, 3 GND", "Bus surge and ESD suppressor."),
   ("R|CANH CAN_TERM", None, "120 ohm bus termination, connected by the jumper."),
   ("JP|CAN_TERM", "closed = terminated", "Termination jumper (fit when the board is at the end of the bus, the usual case)."),
  ]),
  ("Toolhead power switch", [
   ("U|CANP_GATE|LM74502*", "VS +24V, EN/UVLO = ESTOP_OK, OV GND, GATE, SRC = switched output", "High-side switch controller, on while the stop loop is closed. Independent of firmware so the toolhead MCU is alive before the main firmware starts."),
   ("C|CANP_VCAP +24V", None, "Charge-pump capacitor."), ("C|+24V GND", None, "100 nF supply bypass."),
   ("Q|CANP_GATE", "drain +24V, source = switched output", "Toolhead power switch, 60 V 6 milliohm."),
   ("F|+24V_CAN_SW +24V_CAN", None, "5 A fast fuse for the toolhead cable."),
   ("C|+24V_CAN GND", None, "4.7 uF at the connector."),
   ("J|CANH", "1 +24 V, 2 GND, 3 CANH, 4 CANL", "Toolhead connector, Micro-Fit 3.0 2 x 2."),
  ] + LED_ROWS),
 ],
 checks=[
  ("DS", "TCAN1044V SOIC-8 pins: 1 TXD, 2 GND, 3 VCC, 4 RXD, 5 VIO, 6 CANL, 7 CANH, 8 STB."),
  ("DS", "FDCAN1 on PD0 (RX) and PD1 (TX)."),
  ("RULE", "No common-mode choke and no split termination (two 60 ohm with a capacitor). Decide if needed for emissions at 1 Mbit/s and above."),
  ("RULE", "Connector pin order (24 V, GND, CANH, CANL) is this board's own; no standard. Confirm against the toolhead board to be used."),
  ("CALC", "Hot-plugging a toolhead with large input capacitors: the switch has no inrush limit apart from the FET turn-on speed; the 5 A fast fuse may blow. Decide if a slow fuse or gate slew capacitor is needed."),
 ])

# ------------------------------------------------------------------------------------------------------------------------------
chapter(key="usb", sheets=["usb"], title="USB-C, multiplexers, hub, USB-A ports",
 purpose="""With a compute module fitted, its host port feeds a 4-port hub: port 1 goes to the MCU (Klipper link), ports 2 and 3 to two USB-A sockets
(camera, storage), port 4 is disabled. The USB-C socket normally goes to the compute module's device port (for writing its eMMC). Fitting the jumper
"USB-C TO MCU" turns both multiplexers so the USB-C socket goes straight to the MCU instead (use without compute module, or MCU flashing).""",
 blocks=[
  ("USB-C socket and multiplexers", [
   ("J|USBC_DP|USB-C", "VBUS, GND, CC1, CC2, D+, D-, shield", "USB-C receptacle, USB 2.0 device only."),
   ("R|USBC_CC? GND", None, "5.1 k on each CC pin: tells the host this is a device and requests default 5 V."),
   ("C|VBUS_C GND", None, "10 uF on VBUS (maximum allowed for a device)."),
   ("U|USBC_DP|USBLC6*", "data pair passes through, pin 5 to VBUS", "ESD protection of the USB-C data lines."),
   ("R|USB_SEL GND", None, "10 k pull-down: default route (jumper open)."),
   ("JP|USB_SEL", "closed = USB-C to MCU", "Route-select jumper, pulls USB_SEL to +3V3."),
   ("U|USBC_DP|FSUSB42*", "common = USB-C; position 1 = compute-module device port; position 2 = cross link USBX", "Multiplexer 1."),
   ("U|USB_MCU_DP|FSUSB42*", "common = MCU; position 1 = hub port 1; position 2 = cross link USBX", "Multiplexer 2. With SEL high both multiplexers select the cross link, joining USB-C to the MCU."),
  ]),
  ("Hub", [
   ("U|HUB_XI|USB2514*", "upstream = compute-module host pair; port 1 MCU; ports 2, 3 USB-A; port 4 strapped off", "4-port USB 2.0 hub, configured by strap resistors only (no I2C)."),
   ("C|+3V3 GND", None, "Supply decoupling of hub and multiplexers (100 nF each pin, 4.7 uF bulk)."),
   ("C|HUB_CRFILT GND", None, "Filter capacitor of the hub's internal core regulator."), ("C|HUB_PLLFILT GND", None, "Filter capacitor of the hub's PLL regulator."),
   ("R|HUB_RBIAS GND", None, "12.0 k 1 % bias resistor, value fixed by the datasheet."),
   ("R|+3V3 HUB_P4?", None, "10 k pull-ups on both data pins of port 4: this strap disables the port."),
   ("R|+3V3 HUB_OCS", None, "10 k pull-up on the four over-current inputs: no over-current reported (ports use resettable fuses)."),
   ("R|HUB_CFG? GND", None, "10 k pull-downs on both configuration-select pins: default strap configuration."),
   ("R|HUB_NR1 GND", None, "Strap, with NR0: marks port 1 (MCU) as non-removable."), ("R|+3V3 HUB_NR0", None, "Strap, see above; also selects self-powered."),
   ("R|+3V3 HUB_RST", None, "10 k of the reset delay."), ("C|HUB_RST GND", None, "1 uF: holds the hub in reset for about 10 ms after power-up."),
   ("Y|HUB_XI", "pins 1, 3 crystal; 2, 4 GND", "24 MHz crystal for the hub."), ("C|HUB_X? GND", None, "15 pF load capacitors."),
  ]),
  ("USB-A ports", [
   ("F|+5V USBA?_VBUS", None, "1.1 A resettable fuse per port."), ("C|USBA?_VBUS GND", None, "100 uF per port, close to the USB minimum of 120 uF per hub port."),
   ("J|USBA?_DP", "VBUS, D-, D+, GND, shield", "USB-A socket."),
   ("U|USBA?_DP|USBLC6*", "data pair, pin 5 to port VBUS", "ESD protection of the port."),
  ]),
 ],
 checks=[
  ("DS", "FSUSB42: SEL low connects the common port to HSD1, high to HSD2; OE low = enabled. Pins against the MSOP-10 datasheet."),
  ("DS", "USB2514B straps against Microchip datasheet DS00001692: CFG_SEL1:0 = 00, NON_REM1:0 = 01 (port 1 non-removable), port 4 disabled by both data pins high, RBIAS 12.0 k, self-powered. VBUS_DET is tied to the compute module's 3.3 V so the hub attaches only when the module is powered."),
  ("RULE", "PRTPWR pins are not used; USB-A ports are always powered through fuses. Over-current is not reported to the host. Confirm acceptable."),
  ("CALC", "Port capacitance 100 uF is below the 120 uF the USB standard asks of a hub port. Decide: change to 150 uF?"),
  ("RULE", "USB-C VBUS goes through a Schottky diode into the 3.3 V converter only; it never feeds +5V. Shield is tied directly to GND. Confirm."),
  ("RULE", "Stub: when the jumper is open, the cross link USBX hangs unterminated on neither path (both multiplexers isolate it). Confirm no stub exists in either position."),
  ("MEAS", "Hub enumeration, high-speed eye quality on the USB-A ports."),
 ])

# ------------------------------------------------------------------------------------------------------------------------------
chapter(key="cm5", sheets=["cm5"], title="Compute Module 5 socket, HDMI, camera and display connectors",
 purpose="""Optional Raspberry Pi Compute Module 5 (runs Klipper host software, web interface, camera, touch display). It plugs into two 100-pin connectors.
It has its own 5 V converter. Links to the MCU: a UART through 1 k resistors, USB through the hub, and two control lines with which the module can reset
the MCU and put it in boot mode for flashing. HDMI, one camera connector (MIPI0) and one display connector (MIPI1) are passed through with ESD protection.""",
 blocks=[
  ("Module connectors and supply", [
   ("J|*|CM5 pins 1-100*", "see pin table", "First 100-pin board-to-board connector (module pins 1-100)."),
   ("J|*|CM5 pins 101-200*", "see pin table", "Second 100-pin connector (module pins 101-200)."),
   ("C|+5V_CM5 GND", None, "5 V bypass at the module connector (2 x 22 uF + 100 nF)."),
   ("C|CM5_3V3 GND", None, "Bypass of the module's own 3.3 V output, which powers the camera/display connectors and LEDs."),
  ]),
  ("Links to the MCU", [
   ("R|CM5_TXD MCU_RX_CM5", None, "1 k in the UART line module to MCU: when only one side is powered, the other side cannot be back-fed through the signal."),
   ("R|MCU_TX_CM5 CM5_RXD", None, "1 k in the UART line MCU to module."),
   ("R|CM5_MCU_RST GND", None, "10 k pull-down: no reset while the module is booting or absent."),
   ("Q|CM5_MCU_RST", "gate = module GPIO23, drain = NRST, source GND", "Lets the module pull the MCU reset line low."),
   ("R|CM5_MCU_BOOT GND", None, "10 k pull-down on GPIO24."), ("R|CM5_MCU_BOOT BOOT0", None, "1 k: module GPIO24 can raise BOOT0 for in-system flashing."),
  ]),
  ("Module support", [
   ("JP|CM5_NRPIBOOT", "closed = USB boot", "Jumper pulls nRPIBOOT low so the module's eMMC can be written over USB-C."),
   ("SW|CM5_PWR_BTN GND", None, "Module power button."),
   ("R|CM5_3V3 LED_CM5*", None, "1 k LED resistors."), ("D|CM5_N* LED_CM5*", None, "Activity (green) and power (red) LEDs, driven low by the module."),
   ("J|CM5_VBAT", "1 +, 2 GND", "Connector for a 3 V clock battery."),
   ("J|CM5_FAN_PWM", "1 +5 V, 2 PWM, 3 GND, 4 tach", "Module cooling fan, Raspberry Pi 5 fan connector pinout."),
  ]),
  ("HDMI", [
   ("J|HDMI_D2P|HDMI", "three data pairs, clock pair, CEC, SCL, SDA, hot-plug, +5 V", "HDMI type A socket on the module's HDMI0 port."),
   ("U|*|TPD4E05*", "4 lines each, straight through", "Low-capacitance ESD arrays: two for the four high-speed pairs, one for the control lines."),
   ("D|HDMI_5V_D +5V", None, "Schottky in the 5 V feed to the monitor: a powered monitor cannot back-feed the board."),
   ("F|HDMI_5V_D HDMI_5V", None, "200 mA resettable fuse on the HDMI 5 V pin."), ("C|HDMI_5V GND", None, "100 nF at the connector."),
  ]),
  ("Camera and display connectors", [
   ("J|CAM_D0N", "Raspberry Pi 22-pin order", "Camera connector, 22-pin 0.5 mm flat cable, four-lane MIPI0."),
   ("J|DSI_D0N", "Raspberry Pi 22-pin order", "Display connector, same pinout, MIPI1."),
   ("F|CM5_3V3 *_3V3", None, "500 mA resettable fuse on each connector's 3.3 V pin."), ("C|*_3V3 GND", None, "10 uF at each connector."),
   ("R|CM5_3V3 DSI_S*", None, "2.2 k I2C pull-ups for the display bus (module pins ID_SD / ID_SC have none on the module)."),
  ]),
 ],
 checks=[
  ("DS", "All 200 module pins against the official Compute Module 5 datasheet pin table. Pin names in this manual were parsed from that table by script."),
  ("RULE", "Connector part: the list has Hirose DF40C-100DS-0.4V(51); the CM5 datasheet names Amphenol 10164227-1001A1RLF. Confirm they mate at the right stacking height, or change the part."),
  ("RULE", "Connector positions on the board were taken from the datasheet drawing, not from CAD data. Check against the official STEP/DXF before fabrication."),
  ("RULE", "HDMI 5 V: +5V (5.09 V) minus Schottky (about 0.3 V) minus fuse drop gives about 4.75 V at the socket. HDMI requires 4.8-5.3 V. Likely slightly low: decide whether to replace the diode with an ideal-diode switch or feed from a higher node."),
  ("RULE", "Camera I2C uses module pins SDA0 / SCL0 and assumes pull-ups on the module (as on CM4). Display I2C uses ID_SD / ID_SC with 2.2 k pull-ups on this board. Confirm both against the CM5 datasheet and the Raspberry Pi 5 / CM5 IO board schematic, including which I2C bus each MIPI port expects."),
  ("DS", "22-pin connector order: 1 GND, 2 D0-, 3 D0+, 4 GND, 5 D1-, 6 D1+, 7 GND, 8 CLK-, 9 CLK+, 10 GND, 11 D2-, 12 D2+, 13 GND, 14 D3-, 15 D3+, 16 GND, 17 GPIO, 18 not connected, 19 GND, 20 SCL, 21 SDA, 22 3.3 V. Also confirm contact side (top or bottom) of the chosen connector."),
  ("DS", "TPD4E05U06 pins 1, 2, 4, 5 are the lines; 3 and 8 GND; 6, 7, 9, 10 are the flow-through pads (left unconnected in the schematic, joined by the track underneath in layout)."),
  ("RULE", "Found in layout (Nov 2026): with pads 6, 7, 9, 10 of the HDMI ESD chips U43 and U44 left without a net, the layout tools cannot run a fast pair through the chip, and the HDMI pairs could not be routed. Decide: give each flow-through pad the net of its line pin (follow the TPD4E05U06 datasheet layout example), or choose an ESD part whose pin order keeps each pair together and place it at the jack. Either way the layout of this corner must be redone."),
  ("RULE", "Found in layout (Nov 2026): the module's 3.3 V output (CM5_3V3) feeds the camera and display connectors through two 500 mA fuses (F16, F17), plus the LEDs and display I2C pull-ups. The fuses allow up to about 1 A in total. Check the CM5 datasheet for the maximum current of this output (believed to be a few hundred mA, not confirmed) and add up the worst-case camera and display load. If it is exceeded, feed the connectors from the board's own +3V3 converter instead."),
  ("CALC", "Module supply: up to 5 A at 5 V from its own TPS54560 (limit at least 6.3 A)."),
  ("RULE", "GPIO_VREF is tied to the module's 3.3 V (3.3 V GPIO levels). MCU UART pins are 3.3 V. Confirm."),
  ("RULE", "HDMI, USB and MIPI pairs need impedance control (100 ohm / 90 ohm differential). This is a layout item and is not yet done."),
 ])

# ------------------------------------------------------------------------------------------------------------------------------
# Short feature summary per part type (first matching value glob wins). Passives without an entry get a generic line.
FEATURES = [
 ("LM74700*", "Ideal-diode controller for an external N-MOSFET. 3.2-65 V, blocks reverse voltage to -65 V, about 20 mV forward drop regulation, fast reverse-current turn-off. Automotive grade."),
 ("NTMFS5C670NL*", "N-MOSFET 60 V, about 6 milliohm, logic-level gate, 5 x 6 mm SO-8FL. Pads 1-3 source, 4 gate, 5 drain."),
 ("BSC070N10NS5", "N-MOSFET 100 V, 7 milliohm at 10 V gate, gate charge about 30 nC, 5 x 6 mm TDSON-8. Needs about 10 V gate drive. Pads 1-3 source, 4 gate, 5 drain."),
 ("IPB033N10N5LF", "N-MOSFET 100 V, 3.3 milliohm, 'Linear FET' with wide safe operating area for slow turn-on. D2PAK: pin 1 gate, tab/2 drain, 3 source."),
 ("TPS2493*", "Hot-swap controller 9-80 V (100 V absolute). Current limit by 50 mV sense, programmable FET power limit, fault timer with automatic retry, under- and over-voltage inputs, analog current monitor output, fault output."),
 ("TPS54560*", "Step-down converter 4.5-60 V input, 5 A, internal high-side switch, needs external catch diode, frequency set by resistor, 0.8 V reference, external compensation, thermal pad."),
 ("TPS62933*", "Synchronous step-down converter 3.8-30 V input, 3 A, 0.8 V reference, 500 kHz default, soft-start pin, SOT-583."),
 ("LM393", "Dual comparator, open-collector outputs, 2-36 V supply."),
 ("TL431*", "Adjustable shunt voltage reference, 2.495 V, needs at least 1 mA."),
 ("MMBTA06", "NPN transistor 80 V, 0.5 A, SOT-23: 1 base, 2 emitter, 3 collector."),
 ("SMCJ33CA", "Bidirectional surge suppressor diode, 1500 W peak, 33 V stand-off, clamps near 53 V."),
 ("SMBJ33CA", "Bidirectional surge suppressor diode, 600 W peak, 33 V stand-off."),
 ("12V BZT52C12", "12 V Zener diode, SOD-123."),
 ("1N4148W", "Small-signal switching diode, 75 V, 150 mA, SOD-123."),
 ("PDS760*", "Schottky rectifier 60 V, 7 A, PowerDI-5 with thermal pad."),
 ("SS14", "Schottky rectifier 40 V, 1 A, SMA."), ("SS210*", "Schottky rectifier 100 V, 2 A, SMA."), ("SS36*", "Schottky rectifier 60 V, 3 A."),
 ("STM32H743IIT6", "32-bit Cortex-M7 microcontroller, up to 480 MHz, 2 MB flash, 1 MB RAM, LQFP-176, 140 I/O, three 16-bit ADCs, CAN-FD, SD card interface, USB, many timers."),
 ("24C32*", "I2C EEPROM, 32 kbit, SOIC-8."),
 ("TMC5160A*", "Stepper motor controller and gate driver for external MOSFETs. 8-60 V, SPI and step/direction, silent and high-torque chopper modes, stall detection, short-circuit detection, internal charge pump and 5 V / 12 V regulators. TQFP-48 with thermal pad."),
 ("74LVC1G08", "Single 2-input AND gate, 1.65-5.5 V, inputs tolerate 5 V."), ("74LVC1G04", "Single inverter, same family."),
 ("74LVC32A*", "Quad 2-input OR gate, 3.3 V, inputs tolerate 5 V."),
 ("LM74502*", "High-side switch controller for an external N-MOSFET (same family as the ideal-diode controller but without reverse blocking). 3.2-65 V, charge pump, enable / under-voltage input, over-voltage input."),
 ("UCC27524*", "Dual low-side gate driver, 5 A peak, 4.5-18 V, logic-compatible inputs, one enable pin per channel with internal pull-up."),
 ("2N7002", "Small N-MOSFET 60 V, about 0.3 A, SOT-23: 1 gate, 2 source, 3 drain."),
 ("AO3400A", "N-MOSFET 30 V, 5.7 A, fully on at 2.5 V gate, SOT-23: 1 gate, 2 source, 3 drain."),
 ("BAT54S", "Two Schottky diodes in series, 30 V, 200 mA, SOT-23. Used as a rail-to-rail clamp."),
 ("MAX31856*", "Thermocouple-to-digital converter, 19-bit, all common thermocouple types, built-in cold-junction sensor, open-circuit and range fault detection, mains-frequency filter, SPI."),
 ("74AHCT1G125", "Single buffer with 5 V supply and TTL input thresholds: level shifter from 3.3 V to 5 V."),
 ("TCAN1044V*", "CAN-FD transceiver up to 8 Mbit/s, separate logic-supply pin (1.8-5 V), standby mode, bus pins protected to +/-58 V."),
 ("NUP2105L", "Dual surge / ESD suppressor for CAN bus lines, SOT-23."),
 ("USBLC6-2SC6", "ESD protection for one USB data pair plus VBUS, very low capacitance."),
 ("FSUSB42*", "USB 2.0 high-speed two-way switch (2 : 1 multiplexer for a data pair)."),
 ("USB2514B*", "4-port USB 2.0 high-speed hub controller, configured by pin straps or I2C, QFN-36."),
 ("TPD4E05U06*", "4-line ESD protection array, 0.5 pF, for HDMI / USB 3 speed lines."),
 ("*ATO blade*", "Holder for a standard automotive blade fuse, fitted with a 15 A fuse, 80 V rated."),
 ("8A fast*", "Surface-mount fast fuse 8 A, 125 V (Littelfuse Nano2)."), ("5A fast*", "Surface-mount fast fuse 5 A, 125 V (Littelfuse Nano2)."),
 ("PTC *", "Resettable (polymer) fuse. Trips at about twice the hold current and recovers when the fault is removed."),
 ("2.5mR*", "Current-sense resistor 2.5 milliohm, 1 %, 2512."), ("50mR*", "Current-sense resistor 50 milliohm, 1 %, 2 W, 2512."),
 ("10R 2W", "Power resistor 10 ohm, 2 W, 2512, used for brake pulses."),
 ("330u 63V", "Aluminium electrolytic capacitor 330 uF, 63 V, 10 mm radial."), ("470u 50V", "Aluminium electrolytic capacitor 470 uF, 50 V, 10 mm radial."),
 ("100u 63V polymer", "Polymer-hybrid aluminium capacitor 100 uF, 63 V, high ripple current, SMD 10 x 10.5 mm."),
 ("220u 10V", "SMD aluminium electrolytic capacitor 220 uF, 10 V."), ("100u 10V", "SMD aluminium electrolytic capacitor 100 uF, 10 V."),
 ("15u 6.5A*", "Shielded power inductor 15 uH, 6.5 A, 10 x 10 mm."), ("6.8u 8.5A*", "Shielded power inductor 6.8 uH, 8.5 A, 10 x 10 mm."),
 ("4.7u 4.5A*", "Shielded power inductor 4.7 uH, 4.5 A, 5 x 5 mm."), ("47u 1.5A", "Shielded power inductor 47 uH, 1.5 A, 8 x 8 mm."),
 ("600R@100MHz", "Ferrite bead, 600 ohm at 100 MHz, 0603."),
 ("25MHz*", "Quartz crystal 25 MHz, 10 pF load, 3.2 x 2.5 mm."), ("24MHz*", "Quartz crystal 24 MHz, 12 pF load, 3.2 x 2.5 mm."),
 ("SEA-12095*", "Passive electromagnetic beeper, 5 V, 42 ohm, 12 mm."),
 ("RESET", "Tactile push button."), ("BOOT", "Tactile push button."), ("CM5 POWER", "Tactile push button."),
]
CONNECTOR_FEATURES = [
 ("*KF128*", "Screw terminal 2-pole, 5.08 mm pitch, rated 24 A."), ("*KF350*", "Screw terminal 2-pole, 3.5 mm pitch."),
 ("*Micro-Fit*", "Molex Micro-Fit 3.0, 2 x 2, locking, for motor and toolhead cables."),
 ("*JST_XH*", "JST XH wire-to-board header, 2.5 mm pitch, 3 A per pin."), ("*JST_PH*", "JST PH header, 2.0 mm pitch."), ("*JST_SH*", "JST SH header, 1.0 mm pitch."),
 ("*PinHeader*", "Pin header."), ("*DF40*", "100-pin 0.4 mm board-to-board connector for the compute module."),
 ("*HDMI*", "HDMI type A socket."), ("*USB_C*", "USB-C receptacle, 16-pin USB 2.0 type."), ("*USB_A*", "USB-A socket."),
 ("*FPC*", "22-pin 0.5 mm flat-cable connector."), ("*microSD*", "microSD push-push socket with card-detect switch."),
 ("*TestPoint*", "Bare test pad, 1.5 mm."), ("*LED_0603*", "Indicator LED, 0603."),
]
