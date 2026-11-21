KiCanvas (https://kicanvas.org, source https://github.com/theacodes/kicanvas), vendored build.
Downloaded 2026-11-22 from https://kicanvas.org/kicanvas/kicanvas.js
sha256 ca910f25276c3efb9aacb3a5d6341d4d9af4736d4c875fb0440d2cc856865ab7
Licence: see LICENSE.md in this folder.
Tested with the KiCad 10 files in design-source (Phase 0/1). Known: KiCad 10 pads carry net names only, which
KiCanvas does not parse, so net highlighting on the board is drawn by the app's own overlay (web/src/kicanvas.ts).
The app drives undocumented internals (viewer.select, zoom_to_selection, project.set_active_page): re-test on upgrade.
