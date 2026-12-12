"""S4 Name: roles, names, hierarchy (FR-13, FR-14, FR-16)."""

from __future__ import annotations

from collections import Counter

import bpy

from rigforge.blender import io
from rigforge.families import MOVING_ROLES, REQUIRED_ROLES
from rigforge.geometry import naming
from rigforge.stages.base import RunContext, check


class Name:
    id = "S4"
    name = "Name"
    strategies = ("default",)

    def run(self, ctx: RunContext) -> None:
        parts = ctx.manifest["parts"]
        meshes = [ctx.part_mesh(p) for p in parts]
        rl = naming.roles(meshes, ctx.family)
        # FR-16: parts without a confident role are merged into the body, never exported unnamed
        body = next(i for i, (r, _) in enumerate(rl) if r == "body")
        others = [i for i, (r, _) in enumerate(rl) if r == "other"]
        merged = []
        if others:
            objs = [ctx.part_object(parts[body])] + [ctx.part_object(parts[i]) for i in others]
            io.select_only(objs)
            bpy.ops.object.join()
            bp = parts[body]
            for i in others:
                bp["faces"] += parts[i]["faces"]
                bp["cap_faces"] = bp.get("cap_faces", 0) + parts[i].get("cap_faces", 0)
                merged.append(parts[i]["id"])
            bm = ctx.part_mesh(bp)
            bp["area"], bp["bbox"] = bm.area, bm.bbox().tolist()
        keep = [i for i in range(len(parts)) if i not in others]
        parts = [parts[i] for i in keep]
        rl = [rl[i] for i in keep]
        meshes = [ctx.part_mesh(p) for p in parts]
        names, issues = naming.names(ctx.asset, ctx.family, meshes, [r for r, _ in rl])
        ctx.scratch["issues"] = issues
        by_role = {}
        for p, (role, conf), nm in zip(parts, rl, names, strict=True):
            p["role"], p["confidence"], p["name"], p["decided_by"] = role, conf, nm, "heuristic"
            p["moving"] = role in MOVING_ROLES
            p["bone"] = naming.bone_name(ctx.asset, nm) if p["moving"] else "root"
            by_role.setdefault(role, p["id"])
        for p in parts:
            pr = naming.parent_role(ctx.family, p["role"])
            p["parent"] = by_role.get(pr) if pr else None
        for p in parts:  # rename in two passes so that names never collide transiently
            ctx.part_object(p).name = "rf_tmp_" + p["id"]
            p["object"] = "rf_tmp_" + p["id"]
        for p in parts:
            obj = ctx.part_object(p)
            obj.name = p["name"]
            obj.data.name = p["name"]
            p["object"] = obj.name
        ctx.manifest["parts"] = parts
        ctx.manifest["merged_into_body"] = merged

    def gate(self, ctx: RunContext) -> list[dict]:
        parts = ctx.manifest["parts"]
        names = [p["name"] for p in parts]
        dup = [n for n, c in Counter(names).items() if c > 1]
        checks = [check("names_unique", not dup, "all names unique" if not dup else f"duplicates: {dup}")]
        bad = [n for n in names if not naming.NAME_RE.match(n or "")]
        checks.append(check("names_valid", not bad, "names match the naming convention" if not bad
                            else f"invalid names: {bad}"))
        objs_ok = all(bpy.data.objects.get(p["object"]) is not None and p["object"] == p["name"] for p in parts)
        checks.append(check("objects_named", objs_ok, "scene objects carry the part names"))
        roles = Counter(p["role"] for p in parts)
        missing = [f"{r} x{n}" for r, n in REQUIRED_ROLES[ctx.family].items() if roles[r] < n]
        checks.append(check("required_roles", not missing, "required roles present" if not missing
                            else f"missing: {', '.join(missing)}"))
        unbalanced = []
        for role in ("wheel", "door", "track"):
            sides = Counter(p["name"][-1] for p in parts if p["role"] == role)
            if sides["L"] != sides["R"]:
                unbalanced.append(f"{role} L={sides['L']} R={sides['R']}")
        checks.append(check("left_right_balanced", not unbalanced, "left/right counts balanced"
                            if not unbalanced else "; ".join(unbalanced)))
        for issue in ctx.scratch.get("issues", []):
            checks.append(check("naming_issue", False, issue))
        merged = ctx.manifest.get("merged_into_body", [])
        checks.append(check("unassigned_parts", not merged, "every part has a role" if not merged
                            else f"merged into body without a role: {', '.join(merged)}", warn_only=True))
        return checks


