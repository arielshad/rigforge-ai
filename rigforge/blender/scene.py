"""Scene helpers: reset, mesh <-> arrays, part objects, hole capping, convex hulls."""

from __future__ import annotations

# isort: off
import bpy  # bpy must be imported before bmesh
import bmesh
# isort: on
import numpy as np

from rigforge.geometry.mesh import Mesh

PART_PREFIX = ""


def reset() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def mesh_objects() -> list[bpy.types.Object]:
    return [o for o in bpy.context.scene.objects if o.type == "MESH"]


def to_arrays(obj: bpy.types.Object, world: bool = True) -> Mesh:
    me = obj.data
    me.calc_loop_triangles()
    nv = len(me.vertices)
    V = np.empty(nv * 3)
    me.vertices.foreach_get("co", V)
    V = V.reshape(-1, 3)
    nt = len(me.loop_triangles)
    F = np.empty(nt * 3, dtype=np.int64)
    me.loop_triangles.foreach_get("vertices", F)
    if world:
        M = np.array(obj.matrix_world)
        V = V @ M[:3, :3].T + M[:3, 3]
    return Mesh(V, F.reshape(-1, 3))


def from_arrays(name: str, m: Mesh, collection=None) -> bpy.types.Object:
    me = bpy.data.meshes.new(name)
    me.from_pydata(m.V.tolist(), [], m.F.tolist())
    me.update()
    obj = bpy.data.objects.new(name, me)
    (collection or bpy.context.scene.collection).objects.link(obj)
    return obj


def set_vertices(obj: bpy.types.Object, V: np.ndarray) -> None:
    obj.data.vertices.foreach_set("co", np.asarray(V, dtype=np.float64).ravel())
    obj.data.update()


def cap_holes(obj: bpy.types.Object) -> int:
    """Fill every boundary loop with a (triangulated) cap. Returns the number of cap faces."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    edges = [e for e in bm.edges if e.is_boundary]
    added = 0
    if edges:
        res = bmesh.ops.holes_fill(bm, edges=edges, sides=0)
        faces = res["faces"]
        if faces:
            tri = bmesh.ops.triangulate(bm, faces=faces)
            added = len(tri["faces"])
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()
    return added


def boundary_edges(obj: bpy.types.Object) -> int:
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    n = sum(1 for e in bm.edges if e.is_boundary)
    bm.free()
    return n


def convex_hull(name: str, points: np.ndarray, collection=None) -> bpy.types.Object:
    """Triangulated convex hull (Qhull), outward-facing, as a new object."""
    from scipy.spatial import ConvexHull

    pts = np.asarray(points, float)
    hull = ConvexHull(pts)
    used, inv = np.unique(hull.simplices, return_inverse=True)
    V, F = pts[used], inv.reshape(-1, 3)
    centre = V.mean(0)
    t = V[F]
    n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    inward = ((t.mean(1) - centre) * n).sum(1) < 0
    F[inward] = F[inward][:, ::-1]
    return from_arrays(name, Mesh(V, F), collection)


def volume(m: Mesh) -> float:
    t = m.tri
    return float(abs(np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])).sum()) / 6.0)


def ensure_collection(name: str) -> bpy.types.Collection:
    col = bpy.data.collections.get(name)
    if col is None:
        col = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(col)
    return col
