"""Research spike (not production code). See docs/01-research.md section 2.

Run:  pip install bpy==5.3.1 numpy && python spike_blender_roundtrip.py
Builds a synthetic car twice (parts merely joined vs. boolean-fused), counts mesh
islands, then segments/names/pivots/rigs the unfused one, exports FBX + GLB and
re-imports both to check that names, bone pivots, scale and the clip survive.
"""
import bpy, bmesh, math, json, sys, time
from mathutils import Vector
import numpy as np

def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)

def make_car(fused):
    reset()
    bpy.ops.mesh.primitive_cube_add(size=1, location=(0,0,0.7)); body=bpy.context.object
    body.scale=(1.8,4.4,1.0); bpy.ops.object.transform_apply(scale=True)
    wheels=[]
    for sx in (-1,1):
        for sy in (-1,1):
            bpy.ops.mesh.primitive_cylinder_add(radius=0.35, depth=0.25, vertices=32,
                location=(sx*0.85, sy*1.4, 0.35), rotation=(0, math.pi/2, 0))
            wheels.append(bpy.context.object)
    if fused:
        for w in wheels:
            m=body.modifiers.new("u","BOOLEAN"); m.operation='UNION'; m.object=w; m.solver='EXACT'
            bpy.context.view_layer.objects.active=body
            bpy.ops.object.modifier_apply(modifier=m.name)
            bpy.data.objects.remove(w)
    else:
        bpy.ops.object.select_all(action='DESELECT')
        for o in wheels+[body]: o.select_set(True)
        bpy.context.view_layer.objects.active=body
        bpy.ops.object.join()
    body.name="Mesh_001"

    return body

def islands(obj):
    bpy.ops.object.select_all(action='DESELECT'); obj.select_set(True)
    bpy.context.view_layer.objects.active=obj
    bpy.ops.object.mode_set(mode='EDIT'); bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.mesh.separate(type='LOOSE'); bpy.ops.object.mode_set(mode='OBJECT')
    return [o for o in bpy.context.scene.objects if o.type=='MESH']

def classify(parts):
    info=[]
    for o in parts:
        pts=np.array([o.matrix_world@v.co for v in o.data.vertices])
        c=pts.mean(0); ext=pts.max(0)-pts.min(0)
        vol=float(np.prod(ext)); info.append((o,c,ext,vol))
    body=max(info,key=lambda t:t[3]); out={}
    for o,c,ext,vol in info:
        if o is body[0]: out[o]="Body"; continue
        e=sorted(ext); roundish=abs(e[1]-e[2])/e[2]<0.1 and e[0]<e[1]
        if roundish:
            lr='L' if c[0]<body[1][0] else 'R'; fr='F' if c[1]<body[1][1] else 'R'
            out[o]=f"Wheel_{fr}{lr}"
    return out

def process(obj):
    parts=islands(obj); names=classify(parts)
    for o,n in names.items():
        o.name="Car_"+n
        bpy.ops.object.select_all(action='DESELECT'); o.select_set(True)
        bpy.context.view_layer.objects.active=o
        bpy.ops.object.origin_set(type='ORIGIN_GEOMETRY', center='BOUNDS')
    # armature, rigid binding
    bpy.ops.object.armature_add(location=(0,0,0)); arm=bpy.context.object; arm.name="Car_Rig"
    bpy.ops.object.mode_set(mode='EDIT'); eb=arm.data.edit_bones
    root=eb[0]; root.name="root"; root.head=(0,0,0); root.tail=(0,0.3,0)
    for o,n in names.items():
        if n=="Body": continue
        b=eb.new(n); b.head=o.location; b.tail=o.location+Vector((0,0.2,0)); b.parent=root
    bpy.ops.object.mode_set(mode='OBJECT')
    for o,n in names.items():
        vg=o.vertex_groups.new(name="root" if n=="Body" else n)
        vg.add(range(len(o.data.vertices)),1.0,'REPLACE')
        o.parent=arm; m=o.modifiers.new("Armature","ARMATURE"); m.object=arm
    # spin clip
    arm.animation_data_create(); act=bpy.data.actions.new("Wheel_Spin"); arm.animation_data.action=act
    for pb in arm.pose.bones:
        if pb.name.startswith("Wheel"):
            pb.rotation_mode='XYZ'
            for f,a in ((1,0),(25,2*math.pi)):
                pb.rotation_euler[0]=a; pb.keyframe_insert("rotation_euler",frame=f)
    return names, arm

def verify_roundtrip(path, kind):
    reset()
    if kind=='fbx': bpy.ops.import_scene.fbx(filepath=path)
    else: bpy.ops.import_scene.gltf(filepath=path)
    arms=[o for o in bpy.context.scene.objects if o.type=='ARMATURE']
    meshes=sorted(o.name for o in bpy.context.scene.objects if o.type=='MESH')
    bones={b.name:[round(x,3) for x in (arms[0].matrix_world@b.head_local)] for b in arms[0].data.bones} if arms else {}
    return dict(meshes=meshes,bones=bones,actions=[a.name for a in bpy.data.actions],
                arm_scale=[round(s,4) for s in arms[0].scale] if arms else None)

res={}
for fused in (False,True):
    obj=make_car(fused)
    n=len(islands(obj)); res[f"islands_fused={fused}"]=n
obj=make_car(False); t=time.time(); names,arm=process(obj)
res["names"]=sorted(names.values()); res["process_s"]=round(time.time()-t,3)
bpy.ops.export_scene.fbx(filepath="car.fbx", add_leaf_bones=False, bake_anim=True)
bpy.ops.export_scene.gltf(filepath="car.glb")
res["fbx"]=verify_roundtrip("car.fbx",'fbx'); res["glb"]=verify_roundtrip("car.glb",'glb')
print("RESULT",json.dumps(res,indent=1))
