"""Convertit une pièce native en base Blender, sans toucher à la ROM."""
import json
import os
import re
import shutil
import struct
import subprocess
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
APICULA=ROOT/'.tools/apicula/apicula.exe'

def export_blender_assembly(catalog,selection,folder):
    """Create ordinary .blend files at the export root, one per available version."""
    import numpy as np
    from character_assets import version_bank
    from character_preview3d import PreviewScene
    executable=blender_path()
    if not executable:raise ValueError('Blender est introuvable. Installe-le pour créer les fichiers .blend.')
    catalog.export_assembly(selection,folder)
    folder=Path(folder);written=[];missing=[]
    for version in ('B','S'):
        pieces={slot:(version_bank(bank,version),key) for slot,(bank,key) in selection.items()}
        if any(key not in catalog.entries('data_iz/model/char/'+bank) for bank,key in pieces.values()):
            missing.append(version);continue
        specs={};scenes={}
        for slot,(bank,key) in pieces.items():
            converted=folder/'ressources_blender'/version/slot
            convert_base(catalog,bank,key,converted,prepare_blend=False)
            glb=next((converted/'blender').glob('*.glb')).resolve()
            scenes[slot]=PreviewScene(glb);specs[slot]={'glb':str(glb)}
        head=scenes['gabarit'].rest_joint('head')
        transforms={'gabarit':np.eye(4),'visage':head,'coiffure':head@np.linalg.inv(scenes['coiffure'].rest_joint('head'))}
        for slot in specs:specs[slot]['transform']=transforms[slot].tolist()
        target=(folder/f'Personnage_{version}.blend').resolve()
        spec=folder/'ressources_blender'/version/'assembly.json'
        spec.write_text(json.dumps({'parts':specs,'target':str(target)},indent=2),encoding='utf-8')
        kwargs=dict(capture_output=True,text=True,encoding='utf-8',errors='replace')
        if os.name=='nt':kwargs['creationflags']=subprocess.CREATE_NO_WINDOW
        result=subprocess.run([str(executable),'--factory-startup','--background','--python',str(ROOT/'tools/blender_character_assembly.py'),'--',str(spec.resolve())],**kwargs)
        (spec.parent/'blender.log').write_text(result.stdout+'\n'+result.stderr,encoding='utf-8')
        if result.returncode or not target.is_file():raise ValueError(f'Création Blender {version} échouée ; consulte ressources_blender/{version}/blender.log.')
        written.append(target.name)
    manifest=folder/'manifest.json';data=json.loads(manifest.read_text(encoding='utf-8'))
    data['blender_files']=written;data['missing_complete_versions']=missing
    manifest.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
    (folder/'LIRE_MOI.txt').write_text('Dans Blender : Fichier > Ouvrir, puis choisir '+', '.join(written)+'.\nVisage, coiffure et gabarit sont assemblés en pose de repos. Textures intégrées au .blend.\nArmatures séparées conservées ; animation commune et réimport ROM non disponibles.\nVersions complètes absentes : '+(', '.join(missing) or 'aucune'),encoding='utf-8')
    if not written:raise ValueError('Aucune version complète B ou S disponible pour créer un personnage Blender.')
    return written

def blender_path():
    located=shutil.which('blender')
    if located:return Path(located)
    base=Path(os.environ.get('PROGRAMFILES','C:/Program Files'))/'Blender Foundation'
    candidates=sorted(base.glob('Blender */blender.exe'),reverse=True)
    return candidates[0] if candidates else None

def convert_base(catalog,bank,key,folder,animation_keys=(),blender_exe=None,prepare_blend=True):
    if bank not in ('pbb','psb','pbf','psf','pbh','psh','pbs','pss'):
        raise ValueError('Choisis une pièce de personnage (tête, visage, corps ou chaussures).')
    if not APICULA.is_file():raise ValueError('Convertisseur Apicula absent. Lance « Préparer le convertisseur 3D » dans l’atelier.')
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=False)
    native=folder/'originaux';native.mkdir()
    asset=catalog.export_block(bank,key,native)
    inputs=[native/asset['file']]
    # Body materials embed the outfit identifier in their native names.
    texture_keys=set()
    for model in asset.get('models',[]):
        for material in model['materials']:
            match=re.search(r'_(\d{4,})_?$',material['name'])
            if match:texture_keys.add(int(match[1]))
    available=catalog.entries('data_iz/model/char/ptb')
    dependencies=[]
    for texture_key in sorted(texture_keys & set(available)):
        dependency=catalog.export_block('ptb',texture_key,native)
        inputs.append(native/dependency['file']);dependencies.append(dependency)
    for animation_key in animation_keys:
        catalog.export_block('pcm',animation_key,native)
        animation=native/f'pcm_{animation_key}.nsbca'
        if not animation.is_file():raise ValueError('Animation squelettique absente du conteneur choisi.')
        inputs.append(animation)
    converted=folder/'blender';command=[str(APICULA),'convert',*[str(p) for p in inputs],'-o',str(converted),'-f','glb']
    if animation_keys:command.append('--all-animations')
    kwargs=dict(capture_output=True,text=True,encoding='utf-8',errors='replace')
    if os.name=='nt':kwargs['creationflags']=subprocess.CREATE_NO_WINDOW
    result=subprocess.run(command,**kwargs)
    (folder/'conversion.log').write_text(result.stdout+'\n'+result.stderr,encoding='utf-8')
    if result.returncode:raise ValueError('Conversion 3D échouée. Consulte conversion.log dans le dossier extrait.')
    models=list(converted.glob('*.glb'))
    if len(models)!=1:raise ValueError('La conversion doit produire exactement un modèle pour cette pièce.')
    d=models[0].read_bytes();size=struct.unpack_from('<I',d,12)[0];gltf=json.loads(d[20:20+size])
    summary={'skins':len(gltf.get('skins',[])),'joints':[len(skin['joints']) for skin in gltf.get('skins',[])],'animations':len(gltf.get('animations',[])),'meshes':len(gltf.get('meshes',[]))}
    manifest={'source_rom':str(catalog.path),'source_sha256':catalog.source_hash,'asset':asset,'texture_dependencies':dependencies,'animation_keys':list(animation_keys),'converter':'Apicula','converter_project':'https://github.com/scurest/apicula','gltf':summary,'reimport_supported':False,'notes':['Pièce seule : le personnage complet n’est pas automatiquement assemblé.','Les originaux préservent tous les nœuds natifs ; le convertisseur peut ne garder que les articulations utiles.','Aucune association automatique entre personnage et animation n’est encore confirmée.','Réimport Blender vers ROM à développer.']}
    executable=Path(blender_exe) if blender_exe else blender_path()
    if prepare_blend and executable and executable.is_file():
        blend=models[0].with_suffix('.blend')
        run=subprocess.run([str(executable),'--factory-startup','--background','--python',str(ROOT/'tools/blender_character_base.py'),'--',str(models[0]),str(blend)],**kwargs)
        (folder/'blender.log').write_text(run.stdout+'\n'+run.stderr,encoding='utf-8')
        if run.returncode or not blend.is_file():raise ValueError('Le GLB est créé mais la préparation Blender a échoué. Consulte blender.log.')
        report=blend.with_suffix('.inspection.json')
        manifest['blender_inspection']=json.loads(report.read_text(encoding='utf-8'))
    (folder/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    (folder/'LIRE_MOI.txt').write_text('Base 3D extraite du jeu. Ouvrir blender/*.blend, ou importer le GLB.\nGarder originaux/ et manifest.json pour les futurs imports.\nCeci est une pièce du personnage, pas un assemblage complet.\nLe réimport dans la ROM n’est pas encore disponible : ne pas modifier une base définitive pour le moment.\n',encoding='utf-8')
    return folder
