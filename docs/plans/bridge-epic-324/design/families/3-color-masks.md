# Slice 3: color and masks (plan only, nothing run live)

Sources: grounding.md, reads-44312.json (1,486 rows), FACTS 257/390/432/676, pp.py help.
Read-back routes: RT = `pp.py read_timeline effects=params` (effect param values; masks have NO API, so mask params are not listed). PX = pixel diff: `cutdeck/program_frame.read_frame(premiere, seq, ticks)` (before/after RGBA, mean luma and box). PRP = `cutdeck/prproj_reader.py` on a saved copy (mask sub-component `AE.ADBE AEMask2`, Lumetri params). LUM = `native_lumetri` list/get (66 params, bound clip only).
Global rule: ExecuteCommand returns 0 even if nothing happened, and panel/clip binding decides the target. Every id needs `select_clips` first, then a read-back, then one Undo with a re-read. Run on a fixture copy only.

## Candidates (context | effect | read-back | focus | tier)
| id | context | what | read-back | focus | tier |
|---|---|---|---|---|---|
| cmd.color.togglelumetribypass | color | bypass Lumetri on selection | RT (Lumetri enabled flag) + PX | null/timeline | allow-with-guard: clip with Lumetri selected |
| cmd.color.resettone, autotone | color | reset/auto tone values | RT params + LUM get | needs Lumetri panel bound | autotone: allow-with-guard (verify not AI/cloud); resettone allow-with-guard |
| cmd.color.solomode, hslkey* (9), highdynamicrange, togglemasterclip | color | HSL secondary UI modes | none (UI state) / PX for key preview | Lumetri panel | deny until a read-back exists |
| cmd.color.exportcube/exportlook/savepreset | color | open file dialogs/write files | file on disk | dialog | deny (dialog) |
| cmd.colortools.activate* (17), next/previousoperation, nexthue/prevhue, selectnext/previousscopelevel, targetcliplevel/sequencelevel | global | move the Color panel's active control/level | none (UI cursor); Suite3 active operation maybe | Color Controls panel | deny (no read-back); revisit with ColorGrade zone reads |
| cmd.colortools.addadjustoperation / addlutoperation / addstyleoperation | global | add a ColorGrade operation | probe a: Adjust lists 19 float params; read active operation | Color Controls | allow-with-guard: ColorGrade ref lists operation count after; LUT/Style open pickers (deny those two) |
| cmd.colortools.resetoperation, toggleoperation, mutelatchedcontrol, resetlatchedcontrol | global | reset/toggle op | ColorGrade param read (19 ids) | Color Controls | allow-with-guard: only after a non-default value was written and read |
| cmd.colortools.extracthues, samplehue | global | hue extraction, eyedropper | none | UI | deny (eyedropper needs a click) |
| cmd.colortools.delete.mask.or.selection | ColorControls | delete mask | PX (box vanishes) + PRP mask count | mask selected | allow-with-guard: Undo re-read |
| cmd.edit.rename.mask.or.selection | global | rename (dialog/inline) | none | dialog | deny |
| cmd.clipgrid.pastegradetoclip.* / pastegradetoselection.* / cmd.edit.clipgrid.pastegrade* | global | paste a copied grade | RT Lumetri params vs source (FACTS 257 shows params equal) + PX luma | clips selected, a grade on clipboard | allow-with-guard: preceded by Copy of a graded clip; read params equal |
| cmd.change.to.blur.mask / effect.mask / opacity.mask / selection (Unassign) | global | convert mask type | PRP (mask sub-component) + PX | mask selected in Color Controls | allow-with-guard; blur/opacity change pixels |
| cmd.invert.mask | global | invert a mask | PX (box inverts: inside/outside luma swap) | mask selected | allow-with-guard: needs an existing mask |
| cmd.add.to.mask.or.selection, cmd.subtract.from.mask.or.selection, cmd.set.mask.blend.mode.to.add/intersect/subtract | global | combine masks | PX (box area) | mask selected | allow-with-guard; may need a click in the Program monitor to define the region: deny if so |
| cmd.tools.18-23 (Object/Ellipse/Rect/Pen/HSL/Luminance mask tools) | global | switch tool | none (tool state) | none | deny (no read-back; **Object Mask Tool (smartselection) is Adobe AI object selection, possibly credit/cloud**) |
| cmd.track.bidirectional ("Track mask") | global | mask tracking | PRP: mask path keyframe count; PX | mask selected | deny in v1; see below |
| cmd.monitor.toggle.grade | program.monitor, global | show graded/ungraded in monitor | PX via read_frame (monitor-only; may not change the export frame, so likely none) | program | deny until PX proves it changes anything |
| cmd.monitor.colormanagement.on/off/ganged | source.monitor/global | display color mgmt | PX | monitor | deny (display setting) |
| cmd.pgm.overlay.color.* (8), cmd.monitor.toggle.selection.bounding.box | global/program | overlay cosmetics | none | program | deny, low value |
| cmd.set.colorgrade.marker | global | Color Reference Marker | RT markers (color_index 6), FACTS 390 WORKS | null | already menu-proven: allow |

AI/credit flags: Object Mask Tool (tools.18) and any "Add to/Subtract from object" use the object selection model; treat cmd.add/subtract.*object as AI-suspect and deny until shown to be local. Color auto features (autotone) deny until confirmed local. `cmd.tools.24genextend` is outside this slice but stays denied.

## ColorGrade suite (19 Adjust params, ids like ColorGrade.ColorContrast.Contrast)
Never read or written on a graded clip. The active operation is Unknown on an ungraded clip, zone reads give kSPBadParameterError. Plan: add Lumetri via `cmd.colortools.addadjustoperation`, then read 19 params; write one, read back with RT params (Lumetri/ColorGrade effect) and PX; apply the same one-tick-later rule (read next tick). Batch writes are not atomic. Tier: reads allow; writes allow-with-guard (bound clip selected, read-back, inverse restore).

## Mask tracking
cmd.track.bidirectional can run for seconds to minutes. Do not run it inside Update() (blocks the host tick and every other verb). Treat as an async job: job state Running, return a job id, poll via PRP or a keyframe-count read, with a cancel path; v1 deny and keep it on the deny list.

## First proof batch (8 ids, one clip with Lumetri, fixture copy)
1. cmd.color.togglelumetribypass (RT + PX)
2. cmd.color.resettone (RT + LUM get)
3. cmd.clipgrid.pastegradetoclip.andreplace (Copy a graded clip first; RT params equal)
4. cmd.edit.clipgrid.pastegradetoclip (same)
5. cmd.colortools.addadjustoperation (ColorGrade active op count)
6. cmd.colortools.resetoperation (after one ColorGrade write)
7. cmd.set.colorgrade.marker (already menu-proven; cheap Bridge parity)
8. cmd.invert.mask on a masked adjustment layer cloned from `Blur LOGO` style donor (PX box swap, Undo)
Each: select_clips, focus null then timeline, before/after, Undo, re-read, check Premiere alive.
