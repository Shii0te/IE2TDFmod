"""Read saved character meshes without changing the source Blender file."""
import bpy,json,sys
from pathlib import Path
from mathutils import Matrix

out=Path(sys.argv[sys.argv.index('--')+1]);out.mkdir(parents=True,exist_ok=True)
if bpy.context.object and bpy.context.object.mode!='OBJECT':bpy.ops.object.mode_set(mode='OBJECT')
body=next(o for o in bpy.data.collections['gabarit'].objects if o.type=='ARMATURE')
head=body.data.bones.get('head')
if head is None:raise ValueError('Le gabarit de référence doit posséder son os head.')
anchor=body.matrix_world@Matrix.Translation(head.head_local)
to_ds=Matrix(((1,0,0,0),(0,0,1,0),(0,-1,0,0),(0,0,0,1)))@anchor.inverted()
helpers={bone.custom_shape for obj in bpy.context.scene.objects if obj.type=='ARMATURE' for bone in obj.pose.bones if bone.custom_shape}
result={'parts':{},'materials':{},'images':{}}
for slot in ('visage','coiffure'):
    objects=[o for o in bpy.data.collections[slot].objects if o.type=='MESH' and o not in helpers]
    if len(objects)!=1:raise ValueError(f'{slot} : un seul maillage attendu, hors repères d’os.')
    obj=objects[0];mesh=obj.data;uv=mesh.uv_layers.active
    if not uv:raise ValueError(f'{slot} : UV absents.')
    for modifier in obj.modifiers:
        if modifier.type!='ARMATURE':raise ValueError(f'{slot} : appliquer les modificateurs géométriques avant import.')
    polys=[]
    for p in mesh.polygons:
        if len(p.vertices) not in (3,4) or p.area<1e-10:raise ValueError(f'{slot} : face {p.index} invalide.')
        mat=mesh.materials[p.material_index]
        nodes=[n for n in mat.node_tree.nodes if n.type=='TEX_IMAGE' and n.image]
        if len(nodes)!=1:raise ValueError(f'{mat.name} : une image par matériau requise ; plusieurs matériaux sont acceptés.')
        image=nodes[0].image
        if image.name not in result['images']:
            filename=f'image_{len(result["images"])}.rgba'
            (out/filename).write_bytes(bytes(round(max(0,min(1,v))*255) for v in image.pixels[:]))
            result['images'][image.name]={'file':filename,'size':list(image.size)}
        result['materials'][mat.name]={'image':image.name,'extension':nodes[0].extension,'culling':bool(mat.use_backface_culling)}
        polys.append({'material':mat.name,'vertices':[list(to_ds@obj.matrix_world@mesh.vertices[i].co) for i in p.vertices],
                      'uv':[list(uv.data[i].uv) for i in p.loop_indices]})
    result['parts'][slot]={'object':obj.name,'polygons':polys}
(out/'character.json').write_text(json.dumps(result,ensure_ascii=False),encoding='utf-8')
