"""Carte « Aperçu du joueur » : portrait, icône, sprite et 3D côte à côte."""
import tkinter as tk
from tkinter import ttk

from PIL import Image,ImageOps,ImageTk

BG='#2d2d30'
VIEWS=(('Face',4),('Dos',0),('Profil',6))


class PlayerPreviewCard(ttk.LabelFrame):
    def __init__(self,parent,with_3d=True):
        super().__init__(parent,text='Aperçu du joueur',style='Section.TLabelframe',padding=8)
        self._slots={}
        self._photos={}
        self._frames=[]
        self._sequences=[]
        self._job=None
        self._step=0
        self.viewer=None
        row=ttk.Frame(self)
        row.pack(fill='x')
        for name,title,size in (('portrait','Portrait',72),('icon','Icône',72),('sprite','Sprite complet',72)):
            self._slots[name]=self._make_slot(row,title,size)
        sprite_box=self._make_slot(row,'Tête animée',72)
        self._slots['anim']=sprite_box
        controls=ttk.Frame(self)
        controls.pack(fill='x',pady=(6,0))
        self.var_animation=tk.StringVar()
        self.var_view=tk.StringVar(value=VIEWS[0][0])
        self.cb_animation=ttk.Combobox(controls,textvariable=self.var_animation,state='readonly',width=14)
        self.cb_animation.pack(side='left')
        self.cb_view=ttk.Combobox(controls,textvariable=self.var_view,values=[name for name,_ in VIEWS],
                                  state='readonly',width=8)
        self.cb_view.pack(side='left',padx=6)
        for box in (self.cb_animation,self.cb_view):
            box.bind('<<ComboboxSelected>>',lambda _e:self._restart())
        self.lbl_note=ttk.Label(self,text='',wraplength=420,justify='left')
        self.lbl_note.pack(anchor='w',pady=(4,0))
        if with_3d:
            from asset_preview_widget import AssetPreview3D
            holder=ttk.LabelFrame(self,text='3D (tête + corps du jeu)',padding=4)
            holder.pack(fill='x',pady=(8,0))
            self.viewer=AssetPreview3D(holder,compact=True)
            self.viewer.pack(fill='both',expand=True)

    def _make_slot(self,parent,title,size):
        box=ttk.Frame(parent)
        box.pack(side='left',padx=(0,8),anchor='n')
        ttk.Label(box,text=title).pack(anchor='center')
        holder=tk.Frame(box,width=size+8,height=size+8,bg=BG,relief='solid',bd=1)
        holder.pack()
        holder.pack_propagate(False)
        label=tk.Label(holder,text='—',bg=BG,fg='white')
        label.pack(fill='both',expand=True)
        label.size=size
        return label

    def set_image(self,name,image):
        label=self._slots[name]
        if image is None:
            label.configure(image='',text='—')
            self._photos.pop(name,None)
            return
        scale=max(1,min(label.size//max(1,image.width),label.size//max(1,image.height)))
        if scale>1:image=image.resize((image.width*scale,image.height*scale),Image.Resampling.NEAREST)
        elif max(image.size)>label.size:image.thumbnail((label.size,label.size),Image.Resampling.NEAREST)
        photo=ImageTk.PhotoImage(image,master=label)
        self._photos[name]=photo
        label.configure(image=photo,text='')

    def set_note(self,text):
        self.lbl_note.configure(text=text)

    def set_sprite_frames(self,frames,sequences):
        """Frames: list of PIL images; sequences: output of character_sprite_import.native_sequences."""
        self._frames=list(frames)
        self._sequences=list(sequences) if sequences else []
        groups=len(self._sequences)//8
        self.cb_animation.configure(values=[f'Animation {i+1}' for i in range(groups)])
        current=self.var_animation.get()
        if not groups:
            self.var_animation.set('')
        elif current not in self.cb_animation.cget('values'):
            first=next((i for i in range(groups) if len(self._sequences[i*8+4]['steps'])>1),0)
            self.var_animation.set(f'Animation {first+1}')
        self._restart()

    def clear_sprite(self):
        self._frames=[];self._sequences=[]
        self._cancel()
        self.set_image('anim',None)

    def _cancel(self):
        if self._job is not None:
            try:self.after_cancel(self._job)
            except tk.TclError:pass
            self._job=None

    def _restart(self):
        self._cancel()
        self._step=0
        if self._frames and self._sequences:self._tick()

    def current_sequence(self):
        if not self._sequences:return None
        group=self.cb_animation.current()
        if group<0:group=0
        view=dict(VIEWS).get(self.var_view.get(),4)
        index=min(group*8+view,len(self._sequences)-1)
        return self._sequences[index]

    def _tick(self):
        sequence=self.current_sequence()
        if sequence is None or not self._frames:return
        steps=sequence['steps']
        self._step%=len(steps)
        frame,duration=steps[self._step]
        image=self._frames[min(frame,len(self._frames)-1)]
        if sequence['mirror']:image=ImageOps.mirror(image)
        self.set_image('anim',image)
        self._step+=1
        delay=max(60,min(400,int(duration*1000/60)))
        self._job=self.after(delay if len(steps)>1 else 500,self._tick)

    def destroy(self):
        self._cancel()
        super().destroy()
