"""Vue des pièces avant extraction : rotation, zoom, textures et mouvements."""
import math,tempfile,time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tkinter as tk
from tkinter import ttk
from PIL import Image,ImageTk,ImageDraw

class TextureSheet:
    def __init__(self,images):self.images=images;self.duration=0;self.warnings=[]
    def render(self,width=440,height=340,**kwargs):
        canvas=Image.new('RGBA',(width,height),(32,41,57,255));draw=ImageDraw.Draw(canvas)
        count=max(1,len(self.images));cols=min(3,count);rows=math.ceil(count/cols);cw=width//cols;ch=height//rows
        for i,(name,image) in enumerate(self.images):
            image=image.copy();scale=min((cw-12)/image.width,max(1,ch-25)/image.height)
            image=image.resize((max(1,int(image.width*scale)),max(1,int(image.height*scale))),Image.Resampling.NEAREST)
            x=(i%cols)*cw+(cw-image.width)//2;y=(i//cols)*ch+20
            canvas.alpha_composite(image,(x,y));draw.text(((i%cols)*cw+6,(i//cols)*ch+3),name,fill='white')
        return canvas

class AssetPreview3D(ttk.Frame):
    def __init__(self,parent,compact=False):
        super().__init__(parent)
        self.default_zoom=1.7 if compact else 1;self.scene=None;self.yaw=0;self.pitch=0;self.zoom=self.default_zoom;self.drag=None;self.future=None;self.cache=OrderedDict();self.render_job=None;self.stopped=False;self.playing=False;self.time=0
        root=Path(__file__).resolve().parents[1]/'rom/build';root.mkdir(parents=True,exist_ok=True)
        self.workspace=tempfile.TemporaryDirectory(dir=root,prefix='_tmp_asset_viewer_')
        self.executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix='asset-preview')
        self.canvas=tk.Canvas(self,width=260 if compact else 440,height=250 if compact else 340,bg='#202939',highlightthickness=0);self.canvas.pack(fill='both',expand=True)
        bar=ttk.Frame(self);bar.pack(fill='x',pady=3)
        self.bar=bar
        for text,command in [('Face',lambda:self.view(0,0)),('Dos',lambda:self.view(math.pi,0)),('Côté',lambda:self.view(math.pi/2,0)),('Réinitialiser',self.reset)]:ttk.Button(bar,text=text,command=command).pack(side='left',padx=2)
        self.play=ttk.Button(bar,text='▶ Mouvement',command=self.toggle,state='disabled');self.play.pack(side='left',padx=2)
        controls=ttk.Frame(self);controls.pack(fill='x',pady=3)
        self.controls=controls
        ttk.Label(controls,text='Vitesse').pack(side='left')
        self.speed=tk.StringVar(value='0.5')
        ttk.Combobox(controls,textvariable=self.speed,values=('0.1','0.25','0.5','1','2'),state='readonly',width=5).pack(side='left',padx=4)
        ttk.Label(controls,text='×').pack(side='left')
        self.loop=tk.BooleanVar(value=True);ttk.Checkbutton(controls,text='Boucle',variable=self.loop).pack(side='left',padx=8)
        ttk.Button(controls,text='− 1/30 s',command=lambda:self.step(-1/30)).pack(side='left',padx=2)
        ttk.Button(controls,text='+ 1/30 s',command=lambda:self.step(1/30)).pack(side='left',padx=2)
        self.position=tk.DoubleVar(value=0)
        self.timeline=ttk.Scale(self,from_=0,to=1,variable=self.position,command=self.scrub,state='disabled');self.timeline.pack(fill='x')
        self.clock=tk.StringVar(value='Aucun mouvement sélectionné')
        self.clock_label=ttk.Label(self,textvariable=self.clock);self.clock_label.pack(anchor='w')
        self.caption=tk.StringVar(value='Sélectionne une pièce pour la voir avant extraction.')
        ttk.Label(self,textvariable=self.caption,wraplength=450).pack(anchor='w',pady=4)
        self.canvas.bind('<ButtonPress-1>',lambda event:setattr(self,'drag',(event.x,event.y)))
        self.canvas.bind('<B1-Motion>',self.rotate);self.canvas.bind('<MouseWheel>',self.wheel)
        self.canvas.bind('<Configure>',lambda event:self.schedule_render())
        if compact:
            for widget in (self.bar,self.controls,self.timeline,self.clock_label):widget.pack_forget()
        self.poll_job=self.after(80,self.poll);self.tick_job=self.after(80,self.tick)

    def clear(self):
        if self.future:self.future.cancel()
        self.future=None;self.scene=None;self.playing=False
        self.canvas.delete('all');self.caption.set('Sélectionne une pièce pour la voir avant extraction.')
        self.play.configure(state='disabled',text='▶ Mouvement')
        self.timeline.configure(state='disabled');self.clock.set('Aucun mouvement sélectionné')

    def load(self,catalog,bank,key):
        self.submit_preview((catalog.source_hash,bank,key),self.prepare,catalog,bank,key)

    def load_assembly(self,catalog,selection):
        selection=dict(selection)
        request=(catalog.source_hash,'assembly',tuple(sorted(selection.items())))
        self.submit_preview(request,self.prepare_assembly,catalog,selection)

    def load_custom_assembly(self,catalog,body_bank,body_key,blend):
        blend=Path(blend).resolve()
        stat=blend.stat()
        request=(catalog.source_hash,'custom_assembly',body_bank,body_key,str(blend),stat.st_mtime_ns,stat.st_size)
        self.submit_preview(request,self.prepare_custom_assembly,catalog,body_bank,body_key,blend)

    def submit_preview(self,request,prepare,*arguments):
        self.playing=False;self.scene=None;self.canvas.delete('all')
        self.play.configure(state='disabled',text='▶ Mouvement')
        self.timeline.configure(state='disabled');self.clock.set('Chargement…')
        self.request=request
        if self.future:self.future.cancel()
        self.future=None
        if request in self.cache:
            self.cache.move_to_end(request);self.set_scene(*self.cache[request]);return
        self.caption.set('Préparation de l’aperçu…')
        self.future=self.executor.submit(prepare,*arguments)

    def prepare_assembly(self,catalog,selection):
        from character_preview3d import AssemblyScene
        scenes={slot:self.prepare(catalog,*piece)[0] for slot,piece in selection.items()}
        return AssemblyScene(scenes),'Ensemble en pose de repos · visage et coiffure rattachés à la tête du gabarit. Tenue de référence pour l’aperçu ; le maillot en jeu dépend de l’équipe.'

    def prepare_custom_assembly(self,catalog,body_bank,body_key,blend):
        from character_model_import import extract
        from character_preview3d import CustomHeadAssemblyScene
        with tempfile.TemporaryDirectory(dir=self.workspace.name,prefix='custom_head_') as folder:
            body=self.prepare(catalog,body_bank,body_key)[0]
            head=extract(blend,folder)
            scene=CustomHeadAssemblyScene(body,head,folder)
        return scene,'Personnage en pose de repos · tête Blender enregistrée et corps du jeu. Les textures seront adaptées au format DS lors de la compilation.'

    def prepare(self,catalog,bank,key):
        if bank=='ptb':
            import btx0
            texture=btx0.Btx0(catalog.block('data_iz/model/char/ptb',key))
            images=[(t.name,btx0.decode(texture,t,texture.palette_for(i))) for i,t in enumerate(texture.textures)]
            return TextureSheet(images),'Textures de corps · aperçu avant extraction.'
        from character_blender import convert_base
        from character_preview3d import PreviewScene
        with tempfile.TemporaryDirectory(dir=self.workspace.name,prefix='piece_') as folder:
            output=Path(folder)/'conversion'
            if bank=='pcm':
                convert_base(catalog,'pbb',0,output,animation_keys=(key,),prepare_blend=False)
                caption='Mouvement sur un corps de référence ; l’association au personnage reste à choisir.'
            else:
                convert_base(catalog,bank,key,output,prepare_blend=False)
                caption='Pièce seule · glisser pour tourner, molette pour zoomer.'
                if bank in ('pbh','psh'):caption='Tête/coiffure seule : le visage est une pièce séparée. Glisser pour tourner.'
            scene=PreviewScene(next((output/'blender').glob('*.glb')))
            return scene,caption

    def poll(self):
        if self.stopped:return
        if self.future and self.future.done():
            future=self.future;self.future=None
            try:
                result=future.result();self.cache[self.request]=result
                while len(self.cache)>8:self.cache.popitem(last=False)
                self.set_scene(*result)
            except Exception as error:self.caption.set(f'Aperçu indisponible : {error}')
        self.poll_job=self.after(80,self.poll)

    def set_scene(self,scene,caption):
        self.scene=scene;self.caption.set(caption+(' '+scene.warnings[0] if scene.warnings else ''))
        self.playing=False
        self.play.configure(state='normal' if scene.duration else 'disabled');self.play.configure(text='▶ Mouvement')
        self.timeline.configure(to=max(scene.duration,0.001),state='normal' if scene.duration else 'disabled')
        self.reset()

    def update_clock(self):
        duration=self.scene.duration if self.scene else 0
        self.position.set(self.time)
        self.clock.set(f'{self.time:.2f} / {duration:.2f} s · durée du fichier converti' if duration else 'Cette ressource ne contient pas de mouvement.')
    def scrub(self,value):
        if not self.scene or not self.scene.duration:return
        self.playing=False;self.play.configure(text='▶ Mouvement')
        self.time=min(float(value),max(0,self.scene.duration-0.000001));self.update_clock();self.schedule_render()
    def step(self,seconds):
        if self.scene and self.scene.duration:self.scrub(max(0,self.time+seconds))
    def reset(self):
        self.yaw=0;self.pitch=0;self.zoom=self.default_zoom;self.time=0;self.last_tick=time.monotonic();self.update_clock();self.schedule_render()
    def view(self,yaw,pitch):self.yaw=yaw;self.pitch=pitch;self.schedule_render()
    def rotate(self,event):
        if self.drag:
            x,y=self.drag;self.yaw+=(event.x-x)*0.012;self.pitch=max(-1.5,min(1.5,self.pitch+(event.y-y)*0.012));self.drag=(event.x,event.y);self.schedule_render()
    def wheel(self,event):self.zoom=max(0.2,min(5,self.zoom*(1.15 if event.delta>0 else 1/1.15)));self.schedule_render()
    def schedule_render(self):
        if self.scene is not None and self.render_job is None and not self.stopped:self.render_job=self.after_idle(self.render)
    def render(self):
        self.render_job=None
        if self.scene is None:return
        try:
            width=max(100,self.canvas.winfo_width());height=max(100,self.canvas.winfo_height())
            image=self.scene.render(width,height,yaw=self.yaw,pitch=self.pitch,zoom=self.zoom,time=self.time)
            self.photo=ImageTk.PhotoImage(image);self.canvas.delete('all');self.canvas.create_image(0,0,anchor='nw',image=self.photo)
        except Exception as error:self.caption.set(f'Aperçu indisponible : {error}');self.playing=False
    def toggle(self):
        if not self.scene or not self.scene.duration:return
        if self.time>=self.scene.duration-0.00001:self.time=0
        self.playing=not self.playing;self.last_tick=time.monotonic();self.play.configure(text='⏸ Pause' if self.playing else '▶ Mouvement')
    def tick(self):
        if self.stopped:return
        if self.playing and self.scene:
            now=time.monotonic();self.time+=(now-self.last_tick)*float(self.speed.get());self.last_tick=now
            if self.time>=self.scene.duration:
                if self.loop.get():self.time%=self.scene.duration
                else:self.time=max(0,self.scene.duration-0.000001);self.playing=False;self.play.configure(text='▶ Mouvement')
            self.update_clock();self.schedule_render()
        self.tick_job=self.after(80,self.tick)
    def destroy(self):
        self.stopped=True
        for job in (self.poll_job,self.tick_job,self.render_job):
            if job:
                try:self.after_cancel(job)
                except tk.TclError:pass
        self.executor.shutdown(wait=True,cancel_futures=True);self.workspace.cleanup();super().destroy()
