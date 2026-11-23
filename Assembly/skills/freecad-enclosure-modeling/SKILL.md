---
name: freecad-enclosure-modeling
description: Create or modify a FreeCAD 3D-printable enclosure in an Assembly file around existing PCB, screen, sensor, connector, and fastener geometry while preserving the source board geometry and parametric assembly relationships. Use for enclosure, cover, shell, calibration-plate, support-post, button-cap, clearance, or print-export changes inside an Assembly document; do not use for PCB design, firmware, or general MAGX project work.
---

# FreeCAD Enclosure Modeling

Use this skill only for the enclosure and assembly geometry contained in an `Assembly` FreeCAD document.

## Scope

- Preserve the internal geometry and relative placement of imported PCB STEP models and all original board components.
- Model the lower shell, top cover, calibration plate, support posts, fastener interfaces, connector openings, screen opening, and switch cap as separate editable solids.
- Prefer FreeCAD Spreadsheet/Expressions or equivalent recomputable parameters. Do not create a property-only “parameters” object that does not drive geometry.
- Treat the source PCB STEP files as read-only inputs. Keep them in the Assembly `source/` directory and never overwrite them.

## Required workflow

1. Determine the work mode before modeling:
   - **New model**: if no usable Assembly model exists, ask for the relevant PCB STEP files and any screen, sensor, connector, switch, mechanical drawing, or 2D plan files that define the real envelope. Do not start from a screenshot or guessed outline when a source file is available.
   - **Modification**: if an Assembly FCStd, STEP assembly, or existing enclosure part is present, inspect it first. Read the existing object tree, Spreadsheet/Expressions, named parameters, placements, and source STEP geometry before making changes. Preserve existing values and relationships unless the user explicitly changes them.
2. In modification mode, treat the existing STEP files as the minimum geometric truth even if the parameter table is incomplete. Extract board, component, mounting-hole, connector, and shell bounds from the STEP and compare them with the current FCStd placements. Do not reset the model to guessed defaults.
3. Read `references/modeling-rules.md` for the non-obvious geometry constraints and `references/assembly-constraints.md` when changing Z positions, supports, screws, or calibration features.
4. Measure the actual imported board, screen, FPC, connector, switch, sensor, and mounting-hole bounds. Establish a collision/clearance pass before adding cosmetic features. Resolve PCB-to-shell, connector-to-window, screw-to-board, and cover-to-component interference first.
5. Make enclosure changes from named parameters and expressions. In modification mode, extend or repair the existing parameter set instead of creating a second competing set. Keep the PCB and its components as rigid assemblies when a board-level position must change.
6. Keep lower shell, top cover, calibration plate, and switch cap as independent solids. Avoid fusing source boards or fasteners into printable shell solids.
7. Present the simple enclosure form and the functional openings/reinforcements for user review before applying the final continuous exterior chamfers. Do not spend time on global exterior edge treatment while the basic placement, clearances, openings, or fastening points are still being corrected.
8. After the user confirms the overall form is acceptable, apply the final exterior chamfers/fillets as continuous, matching transitions around the whole outside surface. Recheck that the final edge treatment did not close an opening or reduce a required clearance.
9. Export only the requested final parts. Keep source board STEP files under `source/` and printable STEP files under `product/`.

## Design decisions that must remain explicit

- The lower shell supports the base PCB on four raised hollow M2 posts; the PCB back side remains suspended above the shell floor.
- Left-side M2 posts are outward bosses tied into adjacent walls with continuous webs. Right-side positions follow the requested screw-hole/clearance treatment; do not add an unrequested visible nut ring.
- Any two ribs around a screw boss must connect into a continuous T-shaped or boxed reinforcement with a smooth exterior transition.
- The screen opening must clear the visible display area and have a continuous chamfer or fillet. Keep the screen surface clearance parameterized.
- The sensor area uses a removable calibration plate inserted from above. The plate is not a side-sliding part, and its pocket edges have a generous lead-in chamfer.
- A switch cap is a separate part with enough clearance to clip over the switch and remain usable through the enclosure opening.
- Connector windows should first provide an internal solid relief, then open through the outer wall so the connector body is supported instead of floating in a large gap.

## Functional opening and reinforcement sequence

- For Type-C, switches, sliders, buttons, or any part that must be inserted, operated, or plugged in, first create an internal recessed relief/seat (挖槽/沉降) that follows the real component envelope, then cut the through-window in the outer wall. This keeps the part supported and avoids a large unsupported gap between PCB and shell.
- Put the functional opening at the measured operating location. Do not move the PCB or its components just to make a window appear centered.
- Any screw boss, post, or load-bearing protrusion must connect to adjacent shell faces with real intersecting material. Two isolated ribs that only appear to meet are not sufficient.
- Add the requested locating pockets, raised keys, tabs, or corner stops for PCB retention and assembly orientation. They must be separate from electrical keep-outs and must not press on board components.
- For parts that are placed into or removed from a pocket, use a simple lead-in chamfer on the pocket edge. Keep the chamfer local to the insertion/removal interface until the user approves the overall form.

## Output naming

Use names without `Final` or timestamp suffixes:

- `MAGX_Enclosure.FCStd`
- `MAGX_Enclosure.step`
- `product/MAGX_LowerShell.step`
- `product/MAGX_TopCover.step`
- `product/MAGX_CalibrationPlate.step`
- `product/MAGX_SwitchCap.step`

Keep a short project note only as documentation; the reusable instructions belong in this skill directory.
