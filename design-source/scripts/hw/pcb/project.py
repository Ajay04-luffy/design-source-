"""Write board rules and net classes into hw/mainboard/mainboard.kicad_pro (JLCPCB 6-layer capability with margin)."""
import json, os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
p = f"{ROOT}/mainboard/mainboard.kicad_pro"
pro = json.load(open(p)) if os.path.exists(p) else {}
def cls(name, clr, w, vd, vh, prio):
    return {"name": name, "clearance": clr, "track_width": w, "via_diameter": vd, "via_drill": vh, "microvia_diameter": 0.3, "microvia_drill": 0.1,
            "diff_pair_width": w, "diff_pair_gap": 0.15, "diff_pair_via_gap": 0.25, "bus_width": 12, "wire_width": 6, "line_style": 0,
            "pcb_color": "rgba(0, 0, 0, 0.000)", "schematic_color": "rgba(0, 0, 0, 0.000)", "priority": prio}
classes = [cls("Default", 0.15, 0.15, 0.5, 0.25, 2147483647), cls("Power", 0.15, 0.4, 0.6, 0.3, 2), cls("HighCurrent", 0.15, 0.8, 0.8, 0.4, 1), cls("Analog", 0.15, 0.15, 0.5, 0.25, 0)]   # Analog wins: VIN_SENSE also matches VIN_*
pat = lambda c, *ps: [{"netclass": c, "pattern": x} for x in ps]
patterns = (pat("HighCurrent", "VMOT*", "+24V*", "VIN_*", "M*_O??", "M*_RS?", "BRK_R", "BRK_M", "HE?_P", "HE?_N", "B*_SW", "+12V_FAN", "FAN?_N")
            + pat("Power", "+3V3", "+5V*", "+12V", "+12V_GATE", "VDDA", "CM5_3V3", "V3IN", "M*_VG", "M*_5V", "M*_VCC", "USBA?_VBUS", "VBUS_C", "HDMI_5V*", "GND"))
pro.setdefault("meta", {"filename": "mainboard.kicad_pro", "version": 3})
pro["net_settings"] = {"classes": classes, "meta": {"version": 4}, "net_colors": None, "netclass_assignments": None, "netclass_patterns": patterns}
b = pro.setdefault("board", {}); dsn = b.setdefault("design_settings", {})
dsn["rules"] = {"min_clearance": 0.1, "min_track_width": 0.09, "min_via_diameter": 0.45, "min_via_annular_width": 0.1, "min_through_hole_diameter": 0.2,
                "min_hole_clearance": 0.2, "min_hole_to_hole": 0.25, "min_copper_edge_clearance": 0.3, "min_connection": 0.0, "min_microvia_diameter": 0.2,
                "min_microvia_drill": 0.1, "min_resolved_spokes": 1, "min_silk_clearance": 0.0, "min_text_height": 0.6, "min_text_thickness": 0.08,
                "solder_mask_to_copper_clearance": 0.0, "use_height_for_length_calcs": True}
dsn.setdefault("rule_severities", {}).update({"silk_overlap": "ignore", "silk_over_copper": "ignore", "silk_edge_clearance": "ignore", "lib_footprint_issues": "ignore",
                                              "lib_footprint_mismatch": "ignore", "text_height": "ignore", "text_thickness": "ignore", "solder_mask_bridge": "warning"})
dsn["track_widths"] = [0.0, 0.15, 0.25, 0.4, 0.8, 1.2]; dsn["via_dimensions"] = [{"diameter": 0.0, "drill": 0.0}, {"diameter": 0.5, "drill": 0.25}, {"diameter": 0.8, "drill": 0.4}]
patterns += pat("Analog", "TH?", "TH?_RAW", "TH?_PT", "TC?_P", "TC?_N", "VIN_SENSE", "VMOT_SENSE", "IMON_*", "HS?_IMON")
# analog tracks keep 0.2 mm from other tracks (a class clearance would also apply to the 0.2 mm gaps between MCU pads)
DRU = """(version 1)
(rule tight_last_mile_stub
  (condition "A.Type == 'Track' && A.Width == 0.127mm")
  (constraint clearance (min 0.1mm)))
(rule analog_spacing
  (condition "A.hasNetclass('Analog') && A.Type == 'Track' && B.Type == 'Track'")
  (constraint clearance (min 0.2mm)))
"""      # 0.127 mm tracks are only the short stubs maze.py lays in 'tight' mode at boxed-in pins; the analog rule comes last so it wins
for q in (p, p.replace(".kicad_pro", "_routed.kicad_pro")): open(q.replace(".kicad_pro", ".kicad_dru"), "w").write(DRU)      # the routed board is its own project
json.dump(pro, open(p, "w"), indent=2)
print("project rules written:", len(classes), "net classes,", len(patterns), "patterns")
