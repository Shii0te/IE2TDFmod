"""Catalogue et extraction en lecture seule des ressources de personnages."""
import copy
import hashlib
import json
import struct
import re
import colorsys
from pathlib import Path
import ndspy.rom
import ndspy.lz10
from PIL import Image
import mod_studio as studio

MODEL_BANKS={'pbf':'Visages — version B','psf':'Visages — version S','pbh':'Têtes / coiffures — version B','psh':'Têtes / coiffures — version S','pbb':'Corps — version B','psb':'Corps — version S','pbs':'Chaussures — version B','pss':'Chaussures — version S','ptb':'Vêtements et palettes','pcm':'Mouvements à identifier'}
CATEGORIES={'pbf':'Visages','pbh':'Coiffures','pbb':'Gabarits','pbs':'Chaussures','ptb':'Vêtements et palettes','pcm':'Mouvements à identifier'}

def canonical_bank(bank):return 'pb'+bank[2] if bank in ('psf','psh','psb','pss') else bank

def version_bank(bank,version):
    bank=canonical_bank(bank)
    return 'p'+version.lower()+bank[2] if bank in ('pbf','pbh','pbb','pbs') else bank
VERSION_USAGE=('Pourquoi B et S ? Ce sont deux versions choisies par le jeu selon la scène. '
               'S, plus détaillée dans les exemples analysés, est utilisée dans les menus d’équipement, de techniques et de maillots, ainsi que pour Tornade de feu et Le mur. '
               'B est aussi utilisée dans certaines scènes de techniques : Taureau furieux charge un participant en B et un autre en S. '
               'Tous les usages en match ne sont pas encore établis. Choisis chaque pièce une fois : les boutons Vue B / Vue S changent seulement l’aperçu, et l’export inclut les deux versions disponibles.')
PART_NAMES={'pants':'Short / pantalon','socks':'Chaussettes','uni':'Maillot / haut','sch':'Motif sch','no':'Numéro','head':'Cheveux','face':'Visage'}

def part_label(name):
    prefix=re.sub(r'\d.*$', '', name)
    return PART_NAMES.get(prefix,name)

def visible_colors(image):
    """Coarse visual descriptions, not team identity or editable palette indices."""
    counts={}
    rgba=image.convert('RGBA')
    for weight,(r,g,b,a) in rgba.getcolors(maxcolors=rgba.width*rgba.height):
        if a<128:continue
        h,s,v=colorsys.rgb_to_hsv(r/255,g/255,b/255)
        if v<0.18:name='noir'
        elif s<0.14:name='blanc' if v>0.8 else 'gris'
        elif h<0.04 or h>=0.96:name='rouge'
        elif h<0.11:name='marron' if v<0.6 else 'orange'
        elif h<0.19:name='jaune'
        elif h<0.45:name='vert'
        elif h<0.55:name='turquoise'
        elif h<0.72:name='bleu'
        elif h<0.85:name='violet'
        else:name='rose'
        counts[name]=counts.get(name,0)+weight
    total=sum(counts.values())
    return [name for name,count in sorted(counts.items(),key=lambda row:-row[1]) if count>=total*0.12][:3]

class CharacterAssets:
    def __init__(self,path):
        self.path=Path(path).resolve()
        self.rom=ndspy.rom.NintendoDSRom.fromFile(str(self.path))
        self.db=studio.GameDatabase()
        previous=studio.ROM_ORIG
        try:
            studio.ROM_ORIG=self.path
            self.db.load()
        finally:studio.ROM_ORIG=previous
        self.cache={}
        self.metadata={}
        self.source_hash=hashlib.sha256(self.path.read_bytes()).hexdigest()
        self.shapes={}
        for ch in self.db.characters:self.shapes.setdefault(ch.spr_id,[]).append(ch)

    def asset_info(self,bank,key):
        """Names describe verified contents, never infer a team from an asset ID."""
        identity=(bank,key)
        if identity in self.metadata:return self.metadata[identity]
        data=self.block('data_iz/model/char/'+bank,key)
        info={'label':f'{MODEL_BANKS[bank]} {key}','details':[], 'textures':[]}
        if bank in ('pbh','psh','pbf','psf'):
            names=list(dict.fromkeys(ch.full_name for ch in self.db.characters if ch.face_key and ch.face_key//100==key//100))
            if names:info['label']=' / '.join(names[:2])+f' · variante {key%100}'
        if data[:4]==b'BMD0':
            import bmd0
            for model in bmd0.read_bmd0(data):
                vertices,polygons,*_=model.header['counts']
                info['details'].append(f'{vertices} sommets · {polygons} polygones · {len(model.objects)} articulations/nœuds')
                for mat in model.materials:
                    match=re.search(r'_(\d{4,})_?$',mat.name)
                    if match:info['textures'].append(int(match[1]))
            info['textures']=sorted(set(info['textures']))
            if bank in ('pbb','psb'):
                descriptions=[]
                for texture in info['textures']:
                    if texture in self.entries('data_iz/model/char/ptb'):
                        descriptions.extend(self.asset_info('ptb',texture).get('colors',[]))
                info['label']=f'Corps {key} · '+(' / '.join(dict.fromkeys(descriptions)) if descriptions else 'tenue à identifier')
                info['details'].append('La silhouette et les vêtements sont distincts. Le gabarit et l’équipe ne sont pas encore identifiés automatiquement.')
            if info['textures']:info['details'].append('Textures de vêtements liées : '+', '.join(map(str,info['textures'])))
            version=bank[1].upper()
            info['details'].append(f'Version {version}. '+VERSION_USAGE)
        elif bank=='ptb':
            import btx0
            texture=btx0.Btx0(data)
            parts=list(dict.fromkeys(part_label(t.name) for t in texture.textures))
            descriptions=[]
            main_colors=[]
            for index,t in enumerate(texture.textures):
                if t.name.startswith(('uni','pants','socks')):
                    colors=visible_colors(btx0.decode(texture,t,texture.palette_for(index)))
                    descriptions.append(part_label(t.name)+' '+', '.join(colors))
                    if t.name in ('uni00','pants00'):main_colors.append(('Haut' if t.name=='uni00' else 'Short')+' '+', '.join(colors))
            info['colors']=list(dict.fromkeys(main_colors))
            info['label']=f'Vêtements {key} · '+' / '.join(info['colors'] or parts)
            info['details'].append('Pièces : '+', '.join(parts))
            info['details'].append('Couleurs : '+' / '.join(dict.fromkeys(descriptions)))
            info['details'].append('Couleurs dominantes estimées depuis les textures ; ce ne sont pas des noms d’équipes.')
            info['details'].append('Le nom de l’équipe n’est pas encore identifié ; le numéro est celui de la ressource native.')
        elif bank=='pcm':
            names=re.findall(rb'pcm[0-9A-Za-z_]+',data)
            info['details'].append('Nom natif : '+(names[0].decode('ascii') if names else f'pcm{key}'))
            info['details'].append('Mouvement squelettique : fonction inconnue. Il ne s’agit pas nécessairement d’une technique spéciale. Aperçu sur un corps de référence.')
        info['details']='\n'.join(info['details'])
        self.metadata[identity]=info
        return info

    def related_assets(self,bank,key):
        if bank=='ptb':
            return [(body_bank,body_key) for body_bank in ('pbb','psb')
                    for body_key in self.entries('data_iz/model/char/'+body_bank)
                    if key in self.asset_info(body_bank,body_key)['textures']]
        return [('ptb',texture) for texture in self.asset_info(bank,key)['textures']
                if texture in self.entries('data_iz/model/char/ptb')]

    def variants(self,bank,key):
        bank=canonical_bank(bank)
        banks=[bank,version_bank(bank,'S')] if bank in ('pbf','pbh','pbb','pbs') else [bank]
        return [(candidate,key) for candidate in banks if key in self.entries('data_iz/model/char/'+candidate)]

    def category_keys(self,bank):
        bank=canonical_bank(bank)
        keys=set(self.entries('data_iz/model/char/'+bank))
        if bank in ('pbf','pbh','pbb','pbs'):keys.update(self.entries('data_iz/model/char/'+version_bank(bank,'S')))
        return sorted(keys)

    def export_piece(self,bank,key,folder):
        variants=self.variants(bank,key)
        if not variants:raise ValueError('Pièce absente de cette ROM.')
        folder=Path(folder);folder.mkdir(parents=True,exist_ok=False)
        assets=[];textures=set()
        for variant,k in variants:
            assets.append(self.export_block(variant,k,folder))
            textures.update(self.asset_info(variant,k)['textures'])
        for texture in sorted(textures):
            if texture in self.entries('data_iz/model/char/ptb'):assets.append(self.export_block('ptb',texture,folder))
        versions=[b[1].upper() for b,_ in variants] if canonical_bank(bank) in ('pbf','pbh','pbb','pbs') else []
        manifest={'source_sha256':self.source_hash,'assets':assets,'versions':versions,
                  'missing_versions':[v for v in ('B','S') if v not in versions] if versions else []}
        (folder/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
        return manifest

    def export_assembly(self,selection,folder):
        expected={'visage':('pbf','psf'),'coiffure':('pbh','psh'),'gabarit':('pbb','psb')}
        if set(selection)!=set(expected):raise ValueError('Choisis un visage, une coiffure et un gabarit.')
        for slot,(bank,key) in selection.items():
            if bank not in expected[slot]:raise ValueError('Cette pièce ne correspond pas à son emplacement.')
            if not self.variants(bank,key):raise ValueError('Pièce absente de cette ROM.')
        folder=Path(folder);folder.mkdir(parents=True,exist_ok=False)
        manifest={'source_rom':str(self.path),'source_sha256':self.source_hash,'selection':{},'assets':[],
                  'notes':['Ensemble de trois pièces séparées, pas un modèle fusionné.',
                           'Le corps définit le gabarit. Les textures de tenue sont des références de prévisualisation ; le maillot en jeu dépend de l’équipe.',
                           'Aperçu assemblé disponible dans l’application ; export fusionné et réimport en jeu restent à développer.']}
        textures=set()
        for slot,(bank,key) in selection.items():
            variants=self.variants(bank,key)
            versions=[b[1].upper() for b,_ in variants]
            manifest['selection'][slot]={'bank':canonical_bank(bank),'key':key,'versions':versions,
                                         'missing_versions':[v for v in ('B','S') if v not in versions]}
            for variant,k in variants:
                manifest['assets'].append(self.export_block(variant,k,folder/slot))
                textures.update(self.asset_info(variant,k)['textures'])
        for key in sorted(textures):
            if key in self.entries('data_iz/model/char/ptb'):
                manifest['assets'].append(self.export_block('ptb',key,folder/'textures_reference'))
        (folder/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
        (folder/'LIRE_MOI.txt').write_text('\n'.join(manifest['notes']),encoding='utf-8')
        return folder

    def entries(self,base):
        if base not in self.cache:
            header=self.rom.getFileByName(base+'.pkh');body=self.rom.getFileByName(base+'.pkb')
            count=struct.unpack_from('<H',header,22)[0]
            if len(header)<48+12*count:raise ValueError('Cette banque ne possède pas une table de blocs standard.')
            values={}
            for i in range(count):
                key,offset,size=struct.unpack_from('<III',header,48+12*i)
                if offset+size>len(body):raise ValueError('Bloc hors des limites de la banque.')
                raw=bytes(body[offset:offset+size])
                values[key]=raw
            self.cache[base]=values
        return self.cache[base]

    def block(self,base,key):
        raw=self.entries(base)[key]
        return bytes(ndspy.lz10.decompress(raw)) if raw[:1]==b'\x10' else raw

    def icon_raw(self,face):
        h=self.rom.getFileByName('data_iz/pic3d/ih.pkh');b=self.rom.getFileByName('data_iz/pic3d/ih.pkb')
        count=struct.unpack_from('<H',h,22)[0];stride=struct.unpack_from('<I',h,28)[0]
        for i in range(count):
            key,size=struct.unpack_from('<II',h,48+i*8)
            if key==face:
                raw=bytes(b[i*stride:i*stride+size])
                return bytes(ndspy.lz10.decompress(raw)) if raw[:1]==b'\x10' else raw
        return None

    def icon(self,ch):
        face=ch.face_key//100 if ch.face_key else struct.unpack_from('<H',self.rom.getFileByName('data_iz/logic/fr/unitbase.dat'),ch.index*96+0x44)[0]
        d=self.icon_raw(face)
        if d is None:return None
        kind,offset,size,pal_offset,pal_size=struct.unpack_from('<5I',d)
        if kind!=3 or size!=512 or pal_size!=32:raise ValueError('Format d’icône non reconnu.')
        palette=studio.bgr555_to_rgba_lut(d[pal_offset:pal_offset+32])
        image=Image.new('RGBA',(32,32))
        for i in range(1024):
            index=(d[offset+i//2]>>(4*(i%2)))&15
            image.putpixel((i%32,i//32),tuple(int(x) for x in palette[index]))
        return image

    def portrait(self,ch):
        return studio.decode_face_64(self.block('data_iz/face2d/fac',ch.face_key)) if ch.face_key else None

    def sprite(self,ch,palette=None):
        ch=copy.copy(ch)
        if palette is not None:ch.pal_id=palette
        return self.db.get_body_sprite_image(ch)

    def export_block(self,bank,key,folder):
        base='data_iz/model/char/'+bank
        d=self.block(base,key)
        folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
        suffix={b'BMD0':'.nsbmd',b'BTX0':'.nsbtx',b'BCA0':'.nsbca'}.get(d[:4],'.bin')
        name=f'{bank}_{key}{suffix}'
        (folder/name).write_bytes(d)
        details={'bank':base,'key':key,'file':name}
        if d[:4] in (b'BMD0',b'BTX0'):
            import btx0
            try:
                texture_data=d
                if d[:4]==b'BMD0':
                    sections=[struct.unpack_from('<I',d,16+4*i)[0] for i in range(struct.unpack_from('<H',d,14)[0])]
                    section=next((offset for offset in sections if d[offset:offset+4]==b'TEX0'),None)
                    if section is None:raise ValueError('Texture externe')
                    length=struct.unpack_from('<I',d,section+4)[0]
                    payload=d[section:section+length]
                    texture_data=struct.pack('<4sHHIHHI',b'BTX0',0xfeff,1,20+len(payload),16,1,20)+payload
                texture=btx0.Btx0(texture_data)
                for i,t in enumerate(texture.textures):
                    btx0.decode(texture,t,texture.palette_for(i)).save(folder/f'{bank}_{key}_texture_{i}.png')
            except (ValueError,AssertionError,IndexError,struct.error):pass # A model may use an external texture bank.
        if bank=='pcm':
            offset=d.find(b'BCA0')
            if offset>=0 and offset+12<=len(d):
                length=struct.unpack_from('<I',d,offset+8)[0]
                if 16<=length<=len(d)-offset:(folder/f'{bank}_{key}.nsbca').write_bytes(d[offset:offset+length])
        if d[:4]==b'BMD0':
            import bmd0
            models=bmd0.read_bmd0(d)
            details['models']=[dict(name=m.name,counts=list(m.header['counts']),nodes=[obj.name for obj in m.objects],materials=[dict(name=mat.name,texture=mat.texture,palette=mat.palette) for mat in m.materials]) for m in models]
        return details

    def export_character(self,ch,folder,palette=None):
        folder=Path(folder)
        folder.mkdir(parents=True,exist_ok=False)
        face=struct.unpack_from('<H',self.rom.getFileByName('data_iz/logic/fr/unitbase.dat'),ch.index*96+0x44)[0]
        manifest={'format':1,'source_rom':str(self.path),'source_sha256':self.source_hash,'character_id':ch.pid,'name':ch.full_name,'face_id':face,'sprite_shape':ch.spr_id,'head_palette':ch.pal_id if palette is None else palette,'wear_row':ch.outfit_row,'assets':[],'unresolved':['Correspondance exacte corps et chaussures 3D avec la tenue et le gabarit','Sélection des animations pour ce personnage','Import Blender articulé et réinjection non implémentés']}
        for image,name in [(self.portrait(ch),'portrait.png'),(self.icon(ch),'icone.png'),(self.sprite(ch,palette),'sprite_apercu_frame0.png')]:
            if image is not None:image.save(folder/name)
        portraits=folder/'portraits';portraits.mkdir()
        for key in self.entries('data_iz/face2d/fac'):
            if key//100==face:
                studio.decode_face_64(self.block('data_iz/face2d/fac',key)).save(portraits/f'{key}.png')
        sprites=folder/'sprites';sprites.mkdir()
        from character_sprite_import import export_block_atlas
        for key in self.db.pch_entries:
            if key//100==ch.spr_id:
                pal=ch.pal_id if palette is None else palette
                palette_bytes=self.db.pph_map.get(pal) or self.db.pph_map.get(ch.spr_id)
                if palette_bytes:
                    export_block_atlas(self.block('data_iz/spr/char/pch',key),palette_bytes,sprites/f'tete_{key}_toutes_images.png')
        pal=ch.pal_id if palette is None else palette
        palette_bytes=self.db.pph_map.get(pal) or self.db.pph_map.get(ch.spr_id)
        if palette_bytes:self._export_palette_png(palette_bytes,sprites/'palette_tete.png')
        if 0<=ch.outfit_row<len(self.db.wear_rows):
            wear=self.db.wear_rows[ch.outfit_row]
            suffix=self.db.head_suffix(ch)
            bodykey=wear['group']*100+suffix+(10000 if ch.body_var==1 else 0)
            if bodykey in self.db.pcb_entries:
                body_palette=self.db.ppb_map.get(wear['pal'])
                if body_palette:
                    export_block_atlas(self.block('data_iz/spr/char/pcb',bodykey),body_palette,sprites/f'corps_{bodykey}_toutes_images.png')
                manifest['body_sprite_key']=bodykey
            if wear['pal'] in self.db.ppb_map:self._export_palette_png(self.db.ppb_map[wear['pal']],sprites/'palette_corps.png')
            manifest['wear_record']=self.rom.getFileByName('data_iz/logic/wearset.dat')[ch.outfit_row*12:ch.outfit_row*12+12].hex()
        model_folder=folder/'modeles_3d'
        for bank in ('pbf','psf','pbh','psh'):
            base='data_iz/model/char/'+bank
            for key in self.entries(base):
                if key//100==face:manifest['assets'].append(self.export_block(bank,key,model_folder))
        (folder/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
        (folder/'LIRE_MOI.txt').write_text('Extraction de référence, ROM inchangée.\nLes fichiers sprites/tete_*_toutes_images.png et corps_*_toutes_images.png montrent les 72 images de direction et d’animation. Chaque case est une image. Le Studio peut réimporter un atlas de tête modifié. Les palettes PNG montrent les 16 couleurs du format DS.\nLes NSBMD conservent les nœuds natifs ; aucun fichier Blender articulé n’est encore généré.\nLe manifeste indique les dépendances encore inconnues.\n',encoding='utf-8')
        return folder

    @staticmethod
    def _export_palette_png(raw,path):
        colors=studio.bgr555_to_rgba_lut(raw)
        result=Image.new('RGBA',(16*24,24),(0,0,0,0))
        for index in range(16):
            color=tuple(int(v) for v in colors[index])
            if index==0:color=(160,160,160,255)
            result.paste(color,(index*24,0,(index+1)*24,24))
        result.save(path)
