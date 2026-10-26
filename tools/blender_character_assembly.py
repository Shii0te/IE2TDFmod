"""Blender background: import all three pieces with verified native rest transforms."""
import bpy,json,sys
from pathlib import Path
from mathutils import Matrix

spec_path=Path(sys.argv[sys.argv.index('--')+1]).resolve()
spec=json.loads(spec_path.read_text(encoding='utf-8'))
bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
# glTF Y-up to Blender Z-up, matching Blender's glTF importer.
conversion=Matrix(((1,0,0,0),(0,0,-1,0),(0,1,0,0),(0,0,0,1)))
report={'parts':{},'images':[]}
for slot,piece in spec['parts'].items():
    before=set(bpy.context.scene.objects)
    bpy.ops.import_scene.gltf(filepath=piece['glb'])
    objects=set(bpy.context.scene.objects)-before
    transform=conversion@Matrix(piece['transform'])@conversion.inverted()
    for obj in objects:
        if obj.parent not in objects:obj.matrix_world=transform@obj.matrix_world
    collection=bpy.data.collections.new(slot);bpy.context.scene.collection.children.link(collection)
    for obj in objects:
        for old in list(obj.users_collection):old.objects.unlink(obj)
        collection.objects.link(obj)
    helpers={bone.custom_shape for obj in objects if obj.type=='ARMATURE' for bone in obj.pose.bones if bone.custom_shape}
    bounds=[]
    depsgraph=bpy.context.evaluated_depsgraph_get();bpy.context.view_layer.update()
    for obj in objects:
        if obj.type=='MESH' and obj not in helpers:
            evaluated=obj.evaluated_get(depsgraph);mesh=evaluated.to_mesh()
            bounds.extend(tuple(evaluated.matrix_world@v.co) for v in mesh.vertices)
            evaluated.to_mesh_clear()
    report['parts'][slot]={'meshes':sum(obj.type=='MESH' and obj not in helpers for obj in objects),
                           'bounds_min':[min(p[i] for p in bounds) for i in range(3)],
                           'bounds_max':[max(p[i] for p in bounds) for i in range(3)]}
for image in bpy.data.images:
    if image.type=='IMAGE':
        if not image.packed_file:
            if not image.has_data:image.reload()
            image.pack()
        report['images'].append(image.name)
scene=bpy.context.scene;scene['ie2_reimport_supported']=False
scene['ie2_instructions']='Pièces assemblées en pose de repos, armatures conservées séparément. Maillot de référence ; réimport ROM non disponible.'
for screen in bpy.data.screens:
    for area in screen.areas:
        if area.type=='VIEW_3D':
            area.spaces.active.shading.type='MATERIAL'
            area.spaces.active.region_3d.view_distance=35
            area.spaces.active.region_3d.view_location=(0,0,12)
target=Path(spec['target'])
bpy.ops.wm.save_as_mainfile(filepath=str(target),compress=False)
target.with_suffix('.inspection.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
