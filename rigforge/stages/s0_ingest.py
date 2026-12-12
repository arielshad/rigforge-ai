"""S0 Ingest: load GLB/FBX/OBJ into one cleaned, triangulated mesh object ``rf_source`` (FR-01)."""

from __future__ import annotations

# isort: off
import bpy  # bpy must be imported before bmesh
import bmesh
# isort: on
import numpy as np

from rigforge.blender import io, scene
from rigforge.geometry.mesh import boundary_edge_count, isolated_face_fraction
from rigforge.stages.base import RunContext, check


class Ingest:
    id = "S0"
    name = "Ingest"
    strategies = ("default",)

    def run(self, ctx: RunContext) -> None:
        bad = io.count_non_finite(ctx.input_path)
        if bad:
            ctx.scratch["non_finite"] = bad
            ctx.scratch["tris"] = -1  # not imported
            return
        try:
            io.import_file(ctx.input_path)
        except io.ImportFailed as e:
            ctx.scratch["import_error"] = str(e)
            return
        meshes = scene.mesh_objects()
        tris = 0
        for o in meshes:  # bake world transforms before parents (empties, armatures) are removed
            if o.data.users > 1:
                o.data = o.data.copy()
            o.data.transform(o.matrix_world)
            o.parent = None
            o.matrix_world.identity()
            o.modifiers.clear()
            o.data.calc_loop_triangles()
            tris += len(o.data.loop_triangles)
        for o in list(bpy.data.objects):
            if o.type != "MESH":
                bpy.data.objects.remove(o)
        ctx.scratch["tris"] = tris
        if not meshes:
            return
        if tris > ctx.options["max_tris"]:
            return  # do not spend time cleaning a mesh the gate will reject
        if len(meshes) > 1:
            io.select_only(meshes)
            bpy.ops.object.join()
        src = bpy.context.view_layer.objects.active if len(meshes) > 1 else meshes[0]
        src.name = "rf_source"
        V = scene.to_arrays(src).V
        if not np.isfinite(V).all():
            ctx.scratch["non_finite"] = int((~np.isfinite(V)).any(axis=1).sum())
            return
        diag = float(np.linalg.norm(np.ptp(V, axis=0))) if len(V) else 0.0
        bm = bmesh.new()
        bm.from_mesh(src.data)
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=max(1e-5 * diag, 1e-7))
        bmesh.ops.dissolve_degenerate(bm, edges=bm.edges[:], dist=1e-7 * max(diag, 1e-9))
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        loose = [v for v in bm.verts if not v.link_faces]
        bmesh.ops.delete(bm, geom=loose, context="VERTS")
        bm.to_mesh(src.data)
        bm.free()
        src.data.materials.clear()
        m = scene.to_arrays(src)
        ctx.manifest["source"]["tris"] = int(len(m.F))
        ctx.manifest["source"]["boundary_edges"] = boundary_edge_count(m.F)
        ctx.scratch["soup"] = isolated_face_fraction(m.F)

    def gate(self, ctx: RunContext) -> list[dict]:
        err = ctx.scratch.get("import_error")
        if err:
            return [check("readable", False, err)]
        tris = ctx.scratch.get("tris", 0)
        if tris < 0:
            return [check("finite", False, f"{ctx.scratch['non_finite']} vertices have NaN or infinite "
                                   "coordinates in the file (importers would silently zero them)")]
        checks = [check("readable", True, "input imported")]
        if tris == 0:
            return checks + [check("non_empty", False, "the file contains no mesh geometry")]
        checks.append(check("non_empty", True, f"{tris} triangles"))
        limit = ctx.options["max_tris"]
        if tris > limit:
            return checks + [check("triangle_limit", False, f"{tris} triangles exceeds the limit of {limit}")]
        checks.append(check("triangle_limit", True, f"{tris} <= {limit}"))
        bad = ctx.scratch.get("non_finite")
        if bad:
            return checks + [check("finite", False, f"{bad} vertices have NaN or infinite coordinates")]
        checks.append(check("finite", True, "all coordinates finite"))
        soup = ctx.scratch.get("soup", 0.0)
        checks.append(check("connected", soup <= 0.5,
                            f"{soup:.0%} of faces share no edge (triangle soup)" if soup > 0.5
                            else f"{soup:.1%} isolated faces"))
        return checks
