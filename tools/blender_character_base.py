"""Script exécuté par Blender en arrière-plan pour préparer une base native."""
import bpy,json,sys,hashlib
from pathlib import Path
args=sys.argv[sys.argv.index('--')+1:]
source=Path(args[0]).resolve();target=Path(args[1]).resolve()
bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
bpy.ops.import_scene.gltf(filepath=str(source))
report={'armatures':[],'meshes':[],'images':[],'actions':[]}
helpers={bone.custom_shape for obj in bpy.context.scene.objects if obj.type=='ARMATURE' for bone in obj.pose.bones if bone.custom_shape}
for obj in bpy.context.scene.objects:
    if obj.type=='ARMATURE':report['armatures'].append({'name':obj.name,'bones':[bone.name for bone in obj.data.bones]})
    if obj.type=='MESH' and obj not in helpers:report['meshes'].append({'name':obj.name,'vertices':len(obj.data.vertices),'polygons':len(obj.data.polygons),'uv_layers':len(obj.data.uv_layers),'vertex_groups':len(obj.vertex_groups),'armature_modifiers':sum(mod.type=='ARMATURE' for mod in obj.modifiers),'materials':[mat.name for mat in obj.data.materials if mat]})
for image in bpy.data.images:
    if image.type=='IMAGE':
        report['images'].append({'name':image.name,'size':list(image.size)})
        if image.has_data:image.pack()
for action in bpy.data.actions:report['actions'].append(action.name)
scene=bpy.context.scene
scene['ie2_native_source']=str(source)
scene['ie2_reimport_supported']=False
scene['ie2_instructions']='Base de référence. Conserver les os, groupes, UV et fichiers originaux. Réimport ROM encore en développement.'
# Evaluate deformation without changing user files.
for frame in (1,10):
    scene.frame_set(frame)
    depsgraph=bpy.context.evaluated_depsgraph_get()
    coords=[]
    for obj in scene.objects:
        if obj.type=='MESH' and obj not in helpers:
            evaluated=obj.evaluated_get(depsgraph);mesh=evaluated.to_mesh()
            coords.extend(tuple(round(float(v),6) for v in vertex.co) for vertex in mesh.vertices)
            evaluated.to_mesh_clear()
    report[f'frame_{frame}_geometry_sha256']=hashlib.sha256(json.dumps(coords).encode()).hexdigest()
scene.frame_set(1)
text=bpy.data.texts.new('LIRE_MOI_IE2');text.write(scene['ie2_instructions'])
bpy.ops.wm.save_as_mainfile(filepath=str(target))
target.with_suffix('.inspection.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
