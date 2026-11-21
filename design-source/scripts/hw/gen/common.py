"""Shared part definitions (symbols, footprints, MPN fields) for the mainboard design."""
from sch import renumbered, box_symbol, CUSTOM

# Power N-MOSFET in onsemi SO-8FL / 5x6: pads 1,2,3 = source, 4 = gate, 5 = drain tab (verified vs NTMFS5C670NL datasheet).
renumbered("NMOS_SO8FL", "Device", "Q_NMOS", {"S": ["1", "2", "3"], "G": ["4"], "D": ["5"]})
FP_SO8FL = "Package_SO:ONSemi_SO-8FL_488AA"
R0603, R0805, R1206, R2512 = ("Resistor_SMD:R_0603_1608Metric", "Resistor_SMD:R_0805_2012Metric",
                              "Resistor_SMD:R_1206_3216Metric", "Resistor_SMD:R_2512_6332Metric")
C0603, C0805, C1206, C1210 = ("Capacitor_SMD:C_0603_1608Metric", "Capacitor_SMD:C_0805_2012Metric",
                              "Capacitor_SMD:C_1206_3216Metric", "Capacitor_SMD:C_1210_3225Metric")

def fet60(s, d, g, src, note=""):
    """60 V 6 mOhm logic-level N-MOSFET (sourcing lock: NTMFS5C670NLT1G, LCSC C179626)."""
    return s.auto(CUSTOM, "NMOS_SO8FL", "Q", "NTMFS5C670NLT1G", FP_SO8FL, LCSC="C179626", Note=note).net(D=d, G=g, S=src)

FP_TDSON8 = "Package_TO_SOT_SMD:TDSON-8-1"     # pads 1,2,3 = source, 4 = gate, 5 = drain tab (same numbering as NMOS_SO8FL)

def fet100(s, d, g, src, note=""):
    """100 V 7 mOhm standard-level N-MOSFET, Qg 30 nC, Qgd 6 nC (Infineon BSC070N10NS5, LCSC C534364, PG-TDSON-8).
    Used for motor bridges, VMOT ideal diode and brake. Second source candidates: AON6220, BSC098N10NS5 (to qualify)."""
    return s.auto(CUSTOM, "NMOS_SO8FL", "Q", "BSC070N10NS5", FP_TDSON8, LCSC="C534364", Note=note).net(D=d, G=g, S=src)

# Exact LCSC/EasyEDA footprints for mechanical parts (downloaded into lib/mainboard.pretty with easyeda2kicad)
import os as _os
from sch import CUSTOM_FPS
_LIB = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", "lib", "mainboard.pretty")
def project_fp(name):
    CUSTOM_FPS[name] = open(f"{_LIB}/{name}.kicad_mod").read()
    return f"{CUSTOM}:{name}"
FP_TERM_PWR = project_fp("CONN-TH_P5.08_KF128-5.08-2P")     # KF128-5.08-2P, 24 A screw terminal
FP_TERM_TC = project_fp("CONN-TH_P3.50_KF350-3.5-2P")       # KF350-3.5-2P
FP_FPC22 = project_fp("FPC-SMD_AFC07-S22ECA-00")            # 22-pin 0.5 mm FPC (pads 23/24 are mounting tabs)
FP_FUSE_NANO2 = "Fuse:Fuse_Littelfuse-NANO2-451_453"
