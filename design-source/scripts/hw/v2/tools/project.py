"""Write board rules and net classes next to a board: <base>.kicad_pro and <base>.kicad_dru (same base name, same folder,
otherwise kicad-cli DRC silently ignores net classes and custom rules).  usage: python3 -I project.py hw/v2/mainboard.kicad_pcb
Same rules as rev A (hw/pcb/project.py) except: vias 0.5/0.3 mm (0.1 mm ring), HighCurrent clearance 0.2 mm, no 'tight' stub rule."""
import json, os, sys
base = os.path.abspath(sys.argv[1]).rsplit(".", 1)[0]
def cls(name, clr, w, vd, vh, prio):
    return {"name": name, "clearance": clr, "track_width": w, "via_diameter": vd, "via_drill": vh, "microvia_diameter": 0.3, "microvia_drill": 0.1,
            "diff_pair_width": w, "diff_pair_gap": 0.15, "diff_pair_via_gap": 0.25, "bus_width": 12, "wire_width": 6, "line_style": 0,
            "pcb_color": "rgba(0, 0, 0, 0.000)", "schematic_color": "rgba(0, 0, 0, 0.000)", "priority": prio}
classes = [cls("Default", 0.15, 0.15, 0.5, 0.3, 2147483647), cls("Power", 0.15, 0.4, 0.6, 0.3, 2), cls("HighCurrent", 0.2, 0.8, 0.8, 0.4, 1),
           cls("Analog", 0.15, 0.15, 0.5, 0.3, 0)]                 # Analog wins: VIN_SENSE also matches VIN_*
pat = lambda c, *ps: [{"netclass": c, "pattern": x} for x in ps]
patterns = (pat("HighCurrent", "VMOT*", "+24V*", "VIN_*", "M*_O??", "M*_RS?", "BRK_R", "BRK_M", "HE?_P", "HE?_N", "B*_SW", "+12V_FAN", "FAN?_N")
            + pat("Power", "+3V3", "+5V*", "+12V", "+12V_GATE", "VDDA", "CM5_3V3", "V3IN", "M*_VG", "M*_5V", "M*_VCC", "USBA?_VBUS", "VBUS_C", "HDMI_5V*", "GND")
            + pat("Analog", "TH?", "TH?_RAW", "TH?_PT", "TC?_P", "TC?_N", "VIN_SENSE", "VMOT_SENSE", "IMON_*", "HS?_IMON"))
pro = {"meta": {"filename": os.path.basename(base) + ".kicad_pro", "version": 3}}
pro["net_settings"] = {"classes": classes, "meta": {"version": 4}, "net_colors": None, "netclass_assignments": None, "netclass_patterns": patterns}
dsn = pro.setdefault("board", {}).setdefault("design_settings", {})
dsn["rules"] = {"min_clearance": 0.15, "min_track_width": 0.09, "min_via_diameter": 0.5, "min_via_annular_width": 0.1, "min_through_hole_diameter": 0.2,
                "min_hole_clearance": 0.2, "min_hole_to_hole": 0.25, "min_copper_edge_clearance": 0.3, "min_connection": 0.0, "min_microvia_diameter": 0.2,
                "min_microvia_drill": 0.1, "min_resolved_spokes": 1, "min_silk_clearance": 0.0, "min_text_height": 0.6, "min_text_thickness": 0.08,
                "solder_mask_to_copper_clearance": 0.0, "use_height_for_length_calcs": True}
dsn["rule_severities"] = {"silk_overlap": "ignore", "silk_over_copper": "ignore", "silk_edge_clearance": "ignore", "lib_footprint_issues": "ignore",
                          "lib_footprint_mismatch": "ignore", "text_height": "ignore", "text_thickness": "ignore", "solder_mask_bridge": "warning"}
dsn["track_widths"] = [0.0, 0.15, 0.25, 0.4, 0.8, 1.2]; dsn["via_dimensions"] = [{"diameter": 0.0, "drill": 0.0}, {"diameter": 0.5, "drill": 0.3}, {"diameter": 0.6, "drill": 0.3}]
DRU = """(version 1)
(rule fine_pitch_power_pins
  (condition "A.Type == 'Pad' && B.Type == 'Pad' && ((A.memberOfFootprint('U26') && B.memberOfFootprint('U26')) || (A.memberOfFootprint('U36') && B.memberOfFootprint('U36')) || (A.memberOfFootprint('U2') && B.memberOfFootprint('U2')) || (A.memberOfFootprint('U4') && B.memberOfFootprint('U4')))")
  (constraint clearance (min 0.15mm)))
(rule analog_spacing
  (condition "A.hasNetclass('Analog') && A.Type == 'Track' && B.Type == 'Track'")
  (constraint clearance (min 0.2mm)))
"""      # analog tracks keep 0.2 mm from other tracks (a class clearance would also apply to the 0.2 mm gaps between MCU pads)
json.dump(pro, open(base + ".kicad_pro", "w"), indent=2); open(base + ".kicad_dru", "w").write(DRU)
print("rules written:", base + ".kicad_pro / .kicad_dru")
