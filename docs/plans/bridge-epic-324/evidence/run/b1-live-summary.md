B1 live box, Premiere 27.0.0.88, fixture copy copy-20261203-154117, helper from the b1-registry worktree at 830615c7.
1. menu_command "Sequence > Add Edit to All Tracks" focus null -> route native, focus via open_sequence (04). Foreground hwnd 5901232 (Chrome) before and after (fg-before/after.json).
2. read_timeline: V1 and A1 split at 762048000000 (03 before, 05 after).
3. menu_command "Edit > Undo" -> menu route (Ctrl+Z item), timeline restored (06, 07).
4. focus program -> not native (menu posted after Shift+4 focus), timeline unchanged (08, 09).
5. help native_command lists 63 routed ids with run, date, panel (help-native_command.txt). Removing the razorateditline.all row: routed 62, that id not routed.
6. focus-null Markers > Mark In with V1@0 selected and playhead 508032000000: route native; In set to the playhead; playhead and selection unchanged (read_timeline pre-markin/post-markin). Restored with Markers > Clear In (native), selection cleared (restored).
