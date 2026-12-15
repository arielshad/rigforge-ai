"""Drives the packaged add-on in a fresh bpy process, as a user would (used by test_addon.py).

    python addon_driver.py <addon.zip> <fixture.glb> <out_file_mode> <out_selected_mode> <command>
Prints ``ADDON {json}`` with what the add-on reported and imported.
"""

import json
import sys

import bpy

zip_path, glb, out_file, out_sel, cmd = sys.argv[1:6]
res = {}
res["install"] = list(bpy.ops.preferences.addon_install(filepath=zip_path, overwrite=True))
res["enable"] = list(bpy.ops.preferences.addon_enable(module="rigforge_addon"))
bpy.context.preferences.addons["rigforge_addon"].preferences.command = cmd

# 1. a file, as the CLI user would give it
p = bpy.context.scene.rigforge
p.source, p.input_path, p.out_dir, p.import_result = "FILE", glb, out_file, True
res["file_run"] = list(bpy.ops.rigforge.run_pipeline())
res["file_status"], res["file_message"] = p.status, p.message
cols = [c for c in bpy.data.collections if c.name.startswith("RigForge ")]
res["imported"] = sorted(o.name for c in cols for o in c.objects)
bpy.ops.rigforge.open_report()
res["report_text"] = "rigforge_report.md" in bpy.data.texts

# 2. the selection in the open scene, the way an artist works
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.preferences.addon_enable(module="rigforge_addon")
bpy.context.preferences.addons["rigforge_addon"].preferences.command = cmd
bpy.ops.import_scene.gltf(filepath=glb)
for o in bpy.context.scene.objects:
    o.select_set(o.type == "MESH")
p = bpy.context.scene.rigforge
p.source, p.asset_name, p.out_dir, p.import_result = "SELECTED", "Car", out_sel, False
res["sel_run"] = list(bpy.ops.rigforge.run_pipeline())
res["sel_status"] = p.status

# 3. re-run one stage from its predecessor's checkpoint
p.stage = "S5"
res["stage_run"] = list(bpy.ops.rigforge.run_stage())
res["stage_status"] = p.status
print("ADDON " + json.dumps(res))
