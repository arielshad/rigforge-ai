"""RigForge Blender add-on (FR-46, T-404): run the pipeline from the 3D viewport.

Sidebar (N) > RigForge. The add-on never runs the pipeline inside your session: the pipeline
resets the scene and opens checkpoint files. It exports the selected objects (or takes a file),
calls the same ``rigforge`` command line the CLI user runs, shows the report, and imports the
rigged, animated result into a new collection.

Set the command in Preferences > Add-ons > RigForge if ``rigforge`` is not on PATH, e.g.
``/path/to/venv/bin/rigforge`` (a Python 3.13 environment with ``pip install rigforge``).
"""

bl_info = {
    "name": "RigForge",
    "author": "RigForge contributors",
    "version": (0, 0, 1),
    "blender": (4, 2, 0),
    "location": "View3D > Sidebar > RigForge",
    "description": "Segment, name, rig and animate AI-generated vehicles, drones and tanks",
    "category": "Rigging",
}

import json  # noqa: E402
import os  # noqa: E402
import shlex  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import webbrowser  # noqa: E402
from pathlib import Path  # noqa: E402

import bpy  # noqa: E402
from bpy.props import BoolProperty, EnumProperty, FloatProperty, PointerProperty, StringProperty  # noqa: E402

STAGES = [(f"S{i}", f"S{i} {n}", "") for i, n in enumerate(
    ["Ingest", "Analyse", "Orient", "Segment", "Name", "Pivot", "Rig", "Physics", "Animate", "Export"])]
STATUS_ICON = {"READY": "CHECKMARK", "NEEDS_REVIEW": "ERROR", "FAILED": "CANCEL", "INCOMPLETE": "TIME"}


def prefs(context):
    a = context.preferences.addons.get(__name__)
    return a.preferences if a else None


def split_command(cmd: str, windows: bool | None = None) -> list[str]:
    """Split the configured command into arguments.

    A bare path to an existing file is one argument, spaces and all. On Windows, POSIX splitting
    would eat the backslashes of ``C:\\venv\\Scripts\\rigforge.exe``, so quotes are honoured but
    backslashes are kept.
    """
    cmd = cmd.strip()
    if Path(cmd.strip('"')).is_file():
        return [cmd.strip('"')]
    if windows if windows is not None else os.name == "nt":
        return [a[1:-1] if len(a) > 1 and a[0] == a[-1] == '"' else a for a in shlex.split(cmd, posix=False)]
    return shlex.split(cmd)


def command(context) -> list[str]:
    p = prefs(context)
    cmd = (p.command if p else "").strip() or os.environ.get("RIGFORGE_COMMAND", "")
    if cmd:
        return split_command(cmd)
    found = shutil.which("rigforge")
    if not found:
        raise RuntimeError("rigforge command not found: set it in Preferences > Add-ons > RigForge")
    return [found]


def out_dir(props) -> Path:
    return Path(bpy.path.abspath(props.out_dir)).resolve()


class RigForgePreferences(bpy.types.AddonPreferences):
    bl_idname = __name__
    command: StringProperty(
        name="Command", description="How to run the rigforge CLI, e.g. /path/venv/bin/rigforge", default="")

    def draw(self, context):
        self.layout.prop(self, "command")


class RigForgeProps(bpy.types.PropertyGroup):
    source: EnumProperty(name="Source", items=[
        ("SELECTED", "Selected objects", "Export the selected meshes and process them"),
        ("FILE", "File", "Process a GLB, FBX or OBJ file")], default="SELECTED")
    input_path: StringProperty(name="File", subtype="FILE_PATH")
    asset_name: StringProperty(name="Asset name", description="Name for exported selections (default: active object)")
    out_dir: StringProperty(name="Output", subtype="DIR_PATH", default="//rigforge_out")
    family: EnumProperty(name="Family", items=[
        ("AUTO", "Detect", ""), ("wheeled", "Wheeled", ""), ("rotor", "Rotor", ""), ("tracked", "Tracked", "")])
    length_m: FloatProperty(name="Length (m)", description="Real-world length; 0 = from a family prior", min=0.0)
    import_result: BoolProperty(name="Import result", default=True)
    stage: EnumProperty(name="Stage", items=STAGES, default="S3")
    # results of the last run
    status: StringProperty()
    message: StringProperty()
    score: StringProperty()
    problems: StringProperty(description="JSON list of the non-passing checks")
    report_dir: StringProperty()


def run_cli(context, extra: list[str]) -> dict:
    props = context.scene.rigforge
    out = out_dir(props)
    out.mkdir(parents=True, exist_ok=True)
    if props.source == "SELECTED":
        sel = [o for o in context.selected_objects if o.type == "MESH"]
        if not sel:
            raise RuntimeError("select at least one mesh")
        name = bpy.path.clean_name(props.asset_name or (context.active_object or sel[0]).name)
        src = out / "input" / f"{name}.glb"
        src.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(filepath=str(src), export_format="GLB", use_selection=True,
                                  export_animations=False, export_materials="NONE")
    else:
        src = Path(bpy.path.abspath(props.input_path))
        if not src.is_file():
            raise RuntimeError(f"no such file: {src}")
    args = [*command(context), "run", str(src), "--out", str(out), "--no-vlm", *extra]
    if props.family != "AUTO":
        args += ["--family", props.family]
    if props.length_m > 0:
        args += ["--length-m", f"{props.length_m:g}"]
    p = subprocess.run(args, capture_output=True, text=True)
    rep_path = out / "report.json"
    if not rep_path.is_file():
        raise RuntimeError(f"rigforge did not write a report (exit {p.returncode}): {p.stderr.strip()[-400:]}")
    rep = json.loads(rep_path.read_text())
    props.status, props.message, props.score = rep["status"], rep["message"], str(rep["score"])
    props.problems = json.dumps([f"{c['gate']} {c['id']}: {c['message']}" for c in rep["checks"]
                                 if c["status"] != "PASS"])
    props.report_dir = str(out)
    subprocess.run([*command(context), "view", str(out)], capture_output=True, text=True)
    return rep


def import_result(context, rep: dict) -> int:
    out = Path(context.scene.rigforge.report_dir)
    glb = out / rep.get("outputs", {}).get("glb", "")
    if not glb.is_file():
        return 0
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(glb))
    new = [o for o in bpy.data.objects if o not in before]
    col = bpy.data.collections.new(f"RigForge {rep['asset']}")
    context.scene.collection.children.link(col)
    for o in new:
        for c in list(o.users_collection):
            c.objects.unlink(o)
        col.objects.link(o)
        if o.type == "MESH" and o.name.startswith("Icosphere"):  # glTF bone-shape helper
            bpy.data.objects.remove(o)
    return len(new)


class RIGFORGE_OT_run_pipeline(bpy.types.Operator):
    bl_idname = "rigforge.run_pipeline"
    bl_label = "Run pipeline"
    bl_description = "Run all stages S0-S9 and import the rigged result"

    def execute(self, context):
        try:
            rep = run_cli(context, [])
        except RuntimeError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        n = import_result(context, rep) if context.scene.rigforge.import_result else 0
        level = "INFO" if rep["status"] == "READY" else "WARNING"
        self.report({level}, f"{rep['status']}: {rep['message']}" + (f" ({n} objects imported)" if n else ""))
        return {"FINISHED"}


class RIGFORGE_OT_run_stage(bpy.types.Operator):
    bl_idname = "rigforge.run_stage"
    bl_label = "Run stage"
    bl_description = "Re-run one stage from the previous stage's checkpoint in the output folder"

    def execute(self, context):
        s = context.scene.rigforge.stage
        extra = ["--to-stage", s] + (["--from-stage", s] if s != "S0" else [])
        try:
            rep = run_cli(context, extra)
        except RuntimeError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        self.report({"INFO"}, f"{s}: {rep['status']}")
        return {"FINISHED"}


class RIGFORGE_OT_open_report(bpy.types.Operator):
    bl_idname = "rigforge.open_report"
    bl_label = "Open report"
    bl_description = "Open the 3D report in a web browser and report.md in the text editor"

    def execute(self, context):
        out = Path(context.scene.rigforge.report_dir)
        md = out / "report.md"
        if md.is_file():
            txt = bpy.data.texts.get("rigforge_report.md") or bpy.data.texts.new("rigforge_report.md")
            txt.from_string(md.read_text())
        html = out / "viewer.html"
        if html.is_file() and not bpy.app.background:
            webbrowser.open(html.as_uri())
        return {"FINISHED"}


class RIGFORGE_PT_panel(bpy.types.Panel):
    bl_label = "RigForge"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "RigForge"

    def draw(self, context):
        p = context.scene.rigforge
        col = self.layout.column()
        col.prop(p, "source")
        col.prop(p, "input_path" if p.source == "FILE" else "asset_name")
        col.prop(p, "out_dir")
        col.prop(p, "family")
        col.prop(p, "length_m")
        col.prop(p, "import_result")
        col.operator("rigforge.run_pipeline", icon="PLAY")
        row = col.row(align=True)
        row.prop(p, "stage", text="")
        row.operator("rigforge.run_stage")
        if p.status:
            box = self.layout.box()
            box.label(text=f"{p.status}  ·  score {p.score}", icon=STATUS_ICON.get(p.status, "INFO"))
            for line in json.loads(p.problems or "[]")[:8]:
                box.label(text=line[:90])
            box.operator("rigforge.open_report", icon="TEXT")


CLASSES = (RigForgePreferences, RigForgeProps, RIGFORGE_OT_run_pipeline, RIGFORGE_OT_run_stage,
           RIGFORGE_OT_open_report, RIGFORGE_PT_panel)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.rigforge = PointerProperty(type=RigForgeProps)


def unregister():
    del bpy.types.Scene.rigforge
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
