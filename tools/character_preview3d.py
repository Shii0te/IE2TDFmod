"""Lecture GLB et rendu orthographique texturé pour l’atelier (aucune écriture ROM)."""
import base64,json,math,struct
from pathlib import Path
import numpy as np
from PIL import Image

TYPES={'SCALAR':1,'VEC2':2,'VEC3':3,'VEC4':4,'MAT4':16}
DTYPES={5120:'i1',5121:'u1',5122:'<i2',5123:'<u2',5125:'<u4',5126:'<f4'}

def quaternion(q):
    x,y,z,w=q;length=np.linalg.norm(q)
    if not length:return np.eye(4)
    x,y,z,w=np.array(q)/length
    result=np.eye(4)
    result[:3,:3]=[[1-2*(y*y+z*z),2*(x*y-z*w),2*(x*z+y*w)],[2*(x*y+z*w),1-2*(x*x+z*z),2*(y*z-x*w)],[2*(x*z-y*w),2*(y*z+x*w),1-2*(x*x+y*y)]]
    return result

class PreviewScene:
    def __init__(self,path):
        self.path=Path(path);raw=self.path.read_bytes()
        if raw[:4]!=b'glTF':raise ValueError('Aperçu GLB invalide.')
        offset=12;self.binary=b''
        while offset<len(raw):
            size,kind=struct.unpack_from('<II',raw,offset);data=raw[offset+8:offset+8+size]
            if kind==0x4e4f534a:self.data=json.loads(data)
            elif kind==0x004e4942:self.binary=data
            offset+=8+size
        self.materials=[];self.warnings=[]
        for material in self.data.get('materials',[]):
            pbr=material.get('pbrMetallicRoughness',{});image=None;missing=False
            tex=pbr.get('baseColorTexture')
            if tex is None:
                self.warnings.append('Matière sans texture dans cette conversion : '+material.get('name','sans nom')+'.')
            if tex is not None:
                texture=self.data['textures'][tex['index']];source=self.data['images'][texture['source']]
                try:
                    import io
                    if 'bufferView' in source:
                        view=self.data['bufferViews'][source['bufferView']];start=view.get('byteOffset',0);image=Image.open(io.BytesIO(self.binary[start:start+view['byteLength']]))
                    elif source['uri'].startswith('data:'):image=Image.open(io.BytesIO(base64.b64decode(source['uri'].split(',',1)[1])))
                    else:
                        target=(self.path.parent/source['uri']).resolve()
                        if not target.is_relative_to(self.path.parent.resolve()):raise ValueError('Texture hors du dossier de conversion.')
                        image=Image.open(target)
                    image=np.array(image.convert('RGBA'))
                except (OSError,KeyError,ValueError):
                    missing=True;self.warnings.append('Une texture est absente ; sa matière est affichée en violet.')
            sampler=self.data.get('samplers',[])[texture['sampler']] if tex is not None and 'sampler' in texture else {}
            self.materials.append((image,np.array([1,0,1,1] if missing else pbr.get('baseColorFactor',[1,1,1,1])),sampler))
        self.parents={child:parent for parent,node in enumerate(self.data['nodes']) for child in node.get('children',[])}
        self.primitives=[]
        for node_index,node in enumerate(self.data['nodes']):
            if 'mesh' not in node:continue
            for primitive in self.data['meshes'][node['mesh']]['primitives']:
                if primitive.get('mode',4)!=4:raise ValueError('Type de polygones non pris en charge par l’aperçu.')
                attributes=primitive['attributes'];positions=self.accessor(attributes['POSITION'])
                indices=self.accessor(primitive['indices']).reshape((-1,3)) if 'indices' in primitive else np.arange(len(positions)).reshape((-1,3))
                self.primitives.append(dict(node=node_index,positions=positions,indices=indices,uv=self.accessor(attributes['TEXCOORD_0']) if 'TEXCOORD_0' in attributes else np.zeros((len(positions),2)),joints=self.accessor(attributes['JOINTS_0']) if 'JOINTS_0' in attributes else None,weights=self.accessor(attributes['WEIGHTS_0']) if 'WEIGHTS_0' in attributes else None,material=primitive.get('material')))
        self.duration=0.0
        for animation in self.data.get('animations',[]):
            for sampler in animation['samplers']:
                times=self.accessor(sampler['input']).reshape(-1)
                if len(times):self.duration=max(self.duration,float(times[-1]))
        resting=self.geometry(0)
        points=np.concatenate([p[0] for p in resting])
        self.center=(points.max(axis=0)+points.min(axis=0))/2
        self.radius=max(float(np.linalg.norm(points-self.center,axis=1).max()),0.001)

    def accessor(self,index):
        accessor=self.data['accessors'][index]
        if 'sparse' in accessor:raise ValueError('Accesseur GLB sparse non pris en charge.')
        view=self.data['bufferViews'][accessor['bufferView']];dtype=np.dtype(DTYPES[accessor['componentType']]);columns=TYPES[accessor['type']]
        offset=view.get('byteOffset',0)+accessor.get('byteOffset',0);stride=view.get('byteStride',columns*dtype.itemsize)
        values=np.ndarray((accessor['count'],columns),dtype=dtype,buffer=self.binary,offset=offset,strides=(stride,dtype.itemsize)).copy()
        if accessor.get('normalized') and dtype.kind in 'ui':values=values.astype(float)/np.iinfo(dtype).max
        return values

    def rest_joint(self,name):
        """Native rest transform, including every parent; no visual offset guesses."""
        index=next((i for i,node in enumerate(self.data['nodes']) if node.get('name')==name),None)
        if index is None:raise ValueError(f'Articulation « {name} » absente de cette pièce.')
        def world(i):
            node=self.data['nodes'][i]
            if 'matrix' in node:matrix=np.array(node['matrix']).reshape(4,4).T
            else:
                matrix=quaternion(node.get('rotation',[0,0,0,1]))@np.diag([*node.get('scale',[1,1,1]),1])
                matrix[:3,3]=node.get('translation',[0,0,0])
            return world(self.parents[i])@matrix if i in self.parents else matrix
        return world(index)

    def geometry(self,time=0):
        overrides={}
        animations=self.data.get('animations',[])
        if animations:
            animation=animations[0]
            for channel in animation['channels']:
                sampler=animation['samplers'][channel['sampler']];target=channel['target'];times=self.accessor(sampler['input']).reshape(-1);values=self.accessor(sampler['output'])
                if not len(times):continue
                t=time%self.duration if self.duration else 0
                right=min(int(np.searchsorted(times,t,side='right')),len(times)-1);left=max(0,right-1)
                if sampler.get('interpolation','LINEAR')=='STEP':value=values[left]
                elif sampler.get('interpolation','LINEAR')=='LINEAR':
                    weight=0 if times[right]==times[left] else (t-times[left])/(times[right]-times[left]);a,b=values[left],values[right]
                    if target['path']=='rotation' and np.dot(a,b)<0:b=-b
                    value=a*(1-weight)+b*weight
                    if target['path']=='rotation':value=value/max(np.linalg.norm(value),1e-12)
                else:raise ValueError('Interpolation d’animation non prise en charge.')
                overrides[(target['node'],target['path'])]=value
        matrices={}
        def world(index):
            if index in matrices:return matrices[index]
            node=self.data['nodes'][index]
            if 'matrix' in node:matrix=np.array(node['matrix']).reshape((4,4)).T
            else:
                rotation=overrides.get((index,'rotation'),node.get('rotation',[0,0,0,1]));translation=overrides.get((index,'translation'),node.get('translation',[0,0,0]));scale=overrides.get((index,'scale'),node.get('scale',[1,1,1]))
                matrix=quaternion(rotation)@np.diag([*scale,1]);matrix[:3,3]=translation
            if index in self.parents:matrix=world(self.parents[index])@matrix
            matrices[index]=matrix
            return matrix
        result=[]
        for primitive in self.primitives:
            positions=np.column_stack((primitive['positions'],np.ones(len(primitive['positions']))));node=self.data['nodes'][primitive['node']]
            if 'skin' in node and primitive['joints'] is not None:
                skin=self.data['skins'][node['skin']]
                inv=self.accessor(skin['inverseBindMatrices']).reshape((-1,4,4)).transpose(0,2,1) if 'inverseBindMatrices' in skin else np.repeat(np.eye(4)[None],len(skin['joints']),axis=0)
                palette=np.stack([world(joint)@inverse for joint,inverse in zip(skin['joints'],inv)])
                matrices_by_vertex=palette[primitive['joints'].astype(int)]
                transformed=np.einsum('nvij,nj->nvi',matrices_by_vertex,positions)
                points=np.einsum('nv,nvi->ni',primitive['weights'],transformed)[:,:3]
            else:points=(positions@world(primitive['node']).T)[:,:3]
            result.append((points,primitive))
        return result

    def render(self,width=440,height=340,yaw=0,pitch=0,zoom=1,time=0):
        cy,sy=math.cos(yaw),math.sin(yaw);cx,sx=math.cos(pitch),math.sin(pitch)
        rotation=np.array([[cy,0,sy],[0,1,0],[-sy,0,cy]])
        rotation=np.array([[1,0,0],[0,cx,-sx],[0,sx,cx]])@rotation
        image=np.empty((height,width,4),dtype=np.uint8);image[:]=[32,41,57,255];depth=np.full((height,width),-np.inf)
        geometry=self.geometry(time)
        all_points=np.concatenate([points for points,_ in geometry])
        center=(all_points.max(axis=0)+all_points.min(axis=0))/2
        radius=max(self.radius,float(np.linalg.norm(all_points-center,axis=1).max()))
        scale=min(width,height)*0.42/radius*zoom
        for points,primitive in geometry:
            transformed=(points-center)@rotation.T
            projected=transformed.copy();projected[:,0]=width/2+transformed[:,0]*scale;projected[:,1]=height/2-transformed[:,1]*scale
            material=self.materials[primitive['material']] if primitive['material'] is not None else (None,np.array([0.72,0.77,0.85,1]),{})
            texture,color,sampler=material
            for triangle in primitive['indices']:
                p=projected[triangle];x0=max(0,int(np.floor(p[:,0].min())));x1=min(width-1,int(np.ceil(p[:,0].max())));y0=max(0,int(np.floor(p[:,1].min())));y1=min(height-1,int(np.ceil(p[:,1].max())))
                if x1<x0 or y1<y0:continue
                a,b,c=p;den=(b[1]-c[1])*(a[0]-c[0])+(c[0]-b[0])*(a[1]-c[1])
                if abs(den)<1e-9:continue
                yy,xx=np.mgrid[y0:y1+1,x0:x1+1];xx=xx+0.5;yy=yy+0.5
                w0=((b[1]-c[1])*(xx-c[0])+(c[0]-b[0])*(yy-c[1]))/den;w1=((c[1]-a[1])*(xx-c[0])+(a[0]-c[0])*(yy-c[1]))/den;w2=1-w0-w1
                z=w0*a[2]+w1*b[2]+w2*c[2];target=depth[y0:y1+1,x0:x1+1];mask=(w0>=-1e-7)&(w1>=-1e-7)&(w2>=-1e-7)&(z>target)
                if not mask.any():continue
                if texture is not None:
                    uv=primitive['uv'][triangle];coords=w0[:,:,None]*uv[0]+w1[:,:,None]*uv[1]+w2[:,:,None]*uv[2]
                    for axis,field in enumerate(('wrapS','wrapT')):
                        mode=sampler.get(field,10497)
                        if mode==33071:coords[:,:,axis]=np.clip(coords[:,:,axis],0,1-1e-8)
                        elif mode==33648:coords[:,:,axis]=1-np.abs(coords[:,:,axis]%2-1)
                        else:coords[:,:,axis]%=1
                    tx=np.clip((coords[:,:,0]*texture.shape[1]).astype(int),0,texture.shape[1]-1);ty=np.clip((coords[:,:,1]*texture.shape[0]).astype(int),0,texture.shape[0]-1)
                    rgba=np.clip(texture[ty,tx]*color,0,255).astype(np.uint8)
                else:
                    rgba=np.empty((*mask.shape,4),dtype=np.uint8);rgba[:]=np.clip(color*255,0,255)
                mask&=rgba[:,:,3]>8
                destination=image[y0:y1+1,x0:x1+1];alpha=rgba[:,:,3:4]/255
                mixed=(rgba[:,:,:3]*alpha+destination[:,:,:3]*(1-alpha)).astype(np.uint8)
                destination[mask,:3]=mixed[mask];target[mask]=z[mask]
        return Image.fromarray(image,'RGBA')


class AssemblyScene(PreviewScene):
    """Static assembly: face in head-local space, hair reattached by its head joint."""
    def __init__(self,scenes):
        if set(scenes)!={'visage','coiffure','gabarit'}:raise ValueError('Les trois pièces sont nécessaires à l’aperçu.')
        self.materials=[];self.warnings=[];self.duration=0;self.parts=[]
        target=scenes['gabarit'].rest_joint('head')
        transforms={'gabarit':np.eye(4),'visage':target,
                    'coiffure':target@np.linalg.inv(scenes['coiffure'].rest_joint('head'))}
        for slot in ('gabarit','coiffure','visage'):
            scene=scenes[slot];offset=len(self.materials);self.materials.extend(scene.materials)
            self.warnings.extend(f'{slot} : {warning}' for warning in scene.warnings)
            for positions,primitive in scene.geometry(0):
                points=(np.column_stack((positions,np.ones(len(positions))))@transforms[slot].T)[:,:3]
                primitive=dict(primitive)
                if primitive['material'] is not None:primitive['material']+=offset
                self.parts.append((points,primitive))
        self.primitives=[primitive for _,primitive in self.parts]
        points=np.concatenate([points for points,_ in self.parts])
        self.center=(points.max(0)+points.min(0))/2
        self.radius=max(float(np.linalg.norm(points-self.center,axis=1).max()),0.001)

    def geometry(self,time=0):return self.parts


class CustomHeadAssemblyScene(PreviewScene):
    """Native body plus the two head meshes extracted from the saved .blend."""
    def __init__(self,body,head_data,folder):
        self.materials=list(body.materials)
        self.warnings=list(body.warnings)
        self.duration=0
        self.parts=list(body.geometry(0))
        target=body.rest_joint('head')
        materials={}
        for slot in ('visage','coiffure'):
            for polygon in head_data['parts'][slot]['polygons']:
                name=polygon['material']
                if name not in materials:
                    spec=head_data['materials'][name]
                    image_spec=head_data['images'][spec['image']]
                    width,height=image_spec['size']
                    image=Image.frombytes('RGBA',(width,height),(Path(folder)/image_spec['file']).read_bytes())
                    texture=np.array(image.transpose(Image.Transpose.FLIP_TOP_BOTTOM))
                    sampler={} if spec['extension']=='REPEAT' else {'wrapS':33071,'wrapT':33071}
                    materials[name]=len(self.materials)
                    self.materials.append((texture,np.ones(4),sampler))
                vertices=np.asarray(polygon['vertices'],dtype=float)
                points=(np.column_stack((vertices,np.ones(len(vertices))))@target.T)[:,:3]
                uv=np.asarray([(u,1-v) for u,v in polygon['uv']],dtype=float)
                indices=np.asarray(((0,1,2),) if len(vertices)==3 else ((0,1,2),(0,2,3)),dtype=int)
                self.parts.append((points,{'indices':indices,'uv':uv,'material':materials[name]}))
        self.primitives=[primitive for _,primitive in self.parts]
        points=np.concatenate([positions for positions,_ in self.parts])
        self.center=(points.max(0)+points.min(0))/2
        self.radius=max(float(np.linalg.norm(points-self.center,axis=1).max()),0.001)

    def geometry(self,time=0):return self.parts
