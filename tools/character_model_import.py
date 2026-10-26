"""Rigid custom face/hair compiler. Body, clothes and animations remain native."""
import copy,json,struct,subprocess,os,tempfile
from pathlib import Path
from collections import defaultdict
from PIL import Image
import numpy as np
import bmd0,bmd0write,bmd0scene,gxenc,btx0write
from character_blender import blender_path,ROOT


def extract(blend,folder):
    executable=blender_path()
    if not executable:raise ValueError('Blender introuvable.')
    options={'creationflags':subprocess.CREATE_NO_WINDOW} if os.name=='nt' else {}
    run=subprocess.run([str(executable),'--factory-startup','--background',str(Path(blend).resolve()),'--python-exit-code','1','--python',str(ROOT/'tools/blender_character_extract.py'),'--',str(Path(folder).resolve())],capture_output=True,text=True,encoding='utf-8',errors='replace',**options)
    if run.returncode:raise ValueError('Extraction du personnage échouée :\n'+run.stdout[-2000:]+run.stderr[-2000:])
    return json.loads((Path(folder)/'character.json').read_text(encoding='utf-8'))


def tex_section(images,slot,primary_palette):
    names=[];entries=[];palette_names=[];palette_entries=[];texdata=bytearray();paldata=bytearray();specs={}
    for index,(name,image) in enumerate(images.items()):
        w,h=image.size
        if w not in (8,16,32,64,128,256,512,1024) or h not in (8,16,32,64,128,256,512,1024):raise ValueError('Dimensions de texture DS invalides.')
        arr=np.array(image);clear=bool((arr[:,:,3]<128).any())
        colors=len(set(map(tuple,arr[arr[:,:,3]>=128,:3])))
        fmt=3 if colors+clear<=16 else 4
        data,palette=btx0write.encode_image(image,fmt,clear)
        tex=('face' if slot=='visage' else 'head')+f'{index:02d}'
        pal=primary_palette if index==0 else ('op_pl' if slot=='visage' and index==1 else f'{tex}_pl')
        names.append(tex);palette_names.append(pal)
        param=((w.bit_length()-4)<<4)|((h.bit_length()-4)<<7)|(fmt<<10)|(0x2000 if clear else 0)
        entries.append(struct.pack('<HHI',len(texdata)//8,param,0x80000000|(h<<11)|w));texdata+=data;texdata+=bytes(-len(texdata)%8)
        paldata+=bytes(-len(paldata)%16);palette_entries.append(struct.pack('<HH',len(paldata)//8,0));paldata+=palette
        specs[name]=(tex,pal,w,h)
    td=bmd0write.pack_dict(names,entries,8);pd=bmd0write.pack_dict(palette_names,palette_entries,4)
    paldata+=bytes(-len(paldata)%8)
    texoff=60+len(td)+len(pd);paloff=texoff+len(texdata)
    header=bytearray(60);header[:4]=b'TEX0';struct.pack_into('<I',header,4,paloff+len(paldata))
    struct.pack_into('<HH',header,12,len(texdata)//8,60);struct.pack_into('<I',header,20,texoff)
    struct.pack_into('<HH',header,28,0,60);struct.pack_into('<II',header,36,paloff,paloff)
    struct.pack_into('<III',header,48,len(paldata)//8,60+len(td),paloff)
    return bytes(header)+td+pd+texdata+paldata,specs


def compile_part(catalog,scene,folder,slot,bank,key):
    donor=100
    model=copy.deepcopy(bmd0.read_bmd0(catalog.block('data_iz/model/char/'+bank,donor))[0])
    polys=scene['parts'][slot]['polygons'];groups=defaultdict(list)
    for polygon in polys:groups[polygon['material']].append(polygon)
    images={}
    for material in groups:
        name=scene['materials'][material]['image'];spec=scene['images'][name]
        w,h=spec['size'];raw=(Path(folder)/spec['file']).read_bytes()
        images[name]=Image.frombytes('RGBA',(w,h),raw).transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    original_mat=model.materials[0]
    texture,specs=tex_section(images,slot,original_mat.palette)
    model.materials=[];model.pieces=[];model.header['tex_pairs']=[];model.header['pal_pairs']=[]
    for index,(name,faces) in enumerate(groups.items()):
        tex,pal,w,h=specs[scene['materials'][name]['image']]
        mat=copy.deepcopy(original_mat);mat.name=f'{tex}_{key//100:04d}_';mat.texture=tex;mat.palette=pal;mat.width=w;mat.height=h
        raw=bytearray(mat.raw);struct.pack_into('<HH',raw,32,w,h)
        # Native geometry is unlit, double sided; clamp UVs if Blender uses EXTEND.
        param=struct.unpack_from('<I',raw,20)[0]&~0xf0000
        if scene['materials'][name]['extension']=='REPEAT':param|=0x30000
        struct.pack_into('<I',raw,20,param);mat.raw=bytes(raw);model.materials.append(mat)
        model.header['tex_pairs'].append((tex,[index]));model.header['pal_pairs'].append((pal,[index]))
        mesh=bmd0.Mesh()
        for face in faces:
            start=len(mesh.verts);ring=tuple(range(start,start+len(face['vertices'])))
            for vertex,uv in zip(face['vertices'],face['uv']):
                if any(abs(v)>=7.99 for v in vertex):raise ValueError(f'{slot} : sommet hors du domaine local DS ±8.')
                mesh.verts.append(tuple(vertex));mesh.uvs.append((uv[0]*w,(1-uv[1])*h));mesh.colors.append((31,31,31))
            mesh.polys.append(ring)
        model.pieces.append(bmd0.Piece(f'piece{index:02d}',gxenc.encode_mesh(mesh)))
    # Retain the native skeleton traversal and insert all material draws at its head node.
    render=bytearray();inserted=False
    for opcode,args in bmd0scene.render_ops(model.render_cmds):
        if opcode in (4,0x24,0x44):continue
        if opcode==5:
            if not inserted:
                for index in range(len(model.pieces)):render+=bytes((4,index,5,index))
                inserted=True
            continue
        render+=bytes((opcode,*args))
    model.render_cmds=bytes(render);model.name=f'{bank}{key:08d}'
    for obj in model.objects:
        if obj.name.startswith(('pbf','psf','pbh','psh')):obj.name=model.name
    model.header['counts']=bmd0write.count_prims(model.pieces)
    if model.header['counts'][1]>2048 or model.header['counts'][0]>6144:raise ValueError('Budget géométrique DS dépassé.')
    # A conservative local box; skeleton and inverse binds stay native.
    points=[v for p in model.pieces for v in bmd0.decode_piece(p.gpu).verts]
    low=[min(v[i] for v in points) for i in range(3)];high=[max(v[i] for v in points) for i in range(3)]
    model.header['bbox']=tuple(max(-32768,min(32767,round(v*4096))) for v in low+[high[i]-low[i] for i in range(3)])
    native=bmd0write.write_bmd0(model)
    mdl=native[20:];total=24+len(mdl)+len(texture)
    return b'BMD0'+struct.pack('<HHIHHII',0xfeff,2,total,16,2,24,24+len(mdl))+mdl+texture


def clone_icon(rom,old_face,new_face):
    base='data_iz/pic3d/ih';header=bytearray(rom.getFileByName(base+'.pkh'));body=bytes(rom.getFileByName(base+'.pkb'))
    count=struct.unpack_from('<H',header,22)[0];stride=struct.unpack_from('<I',header,28)[0]
    records={}
    for i in range(count):
        key,size=struct.unpack_from('<II',header,48+i*8)
        records[key]=(size,body[i*stride:(i+1)*stride])
    if old_face not in records:raise ValueError('Icône 2D du modèle absente.')
    records[new_face]=records[old_face]
    out=bytearray(header[:48]);data=bytearray()
    for key,(size,raw) in sorted(records.items()):
        out+=struct.pack('<II',key,size);data+=raw
    out+=b'\xff'*4;out+=b'\xff'*(-len(out)%16)
    struct.pack_into('<H',out,22,len(records))
    # PackNum stores the header length in the low halfword; the high halfword
    # carries format flags (0x0002 for ih) that the game needs to read icons.
    if len(out)>0xffff:raise ValueError('Table des icônes trop grande.')
    struct.pack_into('<H',out,16,len(out))
    rom.setFileByName(base+'.pkh',out);rom.setFileByName(base+'.pkb',data)


def apply_to_character(catalog,blend,player_id):
    from separate_custom_map import write_entries,packed
    ub_name='data_iz/logic/fr/unitbase.dat';unit=bytearray(catalog.rom.getFileByName(ub_name))
    index=next((i for i in range(len(unit)//96) if struct.unpack_from('<H',unit,i*96+0x42)[0]==player_id),None)
    if index is None:raise ValueError('Joueur cible absent de la ROM.')
    offset=index*96;old_face=struct.unpack_from('<H',unit,offset+0x44)[0]
    from character_face_id import choose_private_face_id
    face=old_face if old_face==player_id and player_id>=2931 else choose_private_face_id(catalog,player_id)
    with tempfile.TemporaryDirectory(dir=ROOT/'rom/build',prefix='_tmp_character_import_') as directory:
        scene=extract(blend,directory)
        compiled={bank:compile_part(catalog,scene,directory,slot,bank,face*100)
                  for slot,banks in [('visage',('pbf','psf')),('coiffure',('pbh','psh'))] for bank in banks}
        for bank,data in compiled.items():
            base='data_iz/model/char/'+bank;entries=dict(catalog.entries(base));entries[face*100]=packed(data);write_entries(catalog.rom,base,entries)
    # Face ID also selects portraits/icons. Preserve the chosen 2D base at the new ID.
    for bank in ('fac','fab'):
        base='data_iz/face2d/'+bank;entries=dict(catalog.entries(base))
        additions={face*100+k%100:raw for k,raw in entries.items() if k//100==old_face}
        if additions:entries.update(additions);write_entries(catalog.rom,base,entries)
    if face!=old_face:clone_icon(catalog.rom,old_face,face)
    struct.pack_into('<H',unit,offset+0x44,face);catalog.rom.setFileByName(ub_name,unit)
    catalog.cache.clear();catalog.metadata.clear()
    return {'player_id':player_id,'index':index,'old_face':old_face,'new_face':face,
            'body_shape':unit[offset+0x4e],'body_build':unit[offset+0x54],
            'native_sizes':{b:len(d) for b,d in compiled.items()}}


def main():
    import argparse
    from character_assets import CharacterAssets
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--blend',type=Path,required=True);parser.add_argument('--character',type=int,required=True)
    args=parser.parse_args()
    if args.output.resolve()==(ROOT/'rom/original/jeu.nds').resolve():raise ValueError('La ROM originale ne doit pas être écrasée.')
    catalog=CharacterAssets(args.input);report=apply_to_character(catalog,args.blend,args.character)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    temporary=args.output.with_suffix('.importing.nds')
    try:catalog.rom.saveToFile(str(temporary));temporary.replace(args.output)
    finally:temporary.unlink(missing_ok=True)
    print(json.dumps(report,ensure_ascii=True))


if __name__=='__main__':main()
