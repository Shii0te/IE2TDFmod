"""Inspect native overworld sprite sequences and every editable atlas image."""
import math
import tkinter as tk
from tkinter import ttk

from PIL import Image,ImageOps,ImageTk


VIEWS=('Dos','Diagonale dos · miroir','Profil · miroir','Diagonale face · miroir',
       'Face','Diagonale face','Profil','Diagonale dos')


class SpriteFramesDialog(tk.Toplevel):
    def __init__(self,parent,atlas,frame_count,cell,sequences,title='Images de la tête 2D'):
        super().__init__(parent)
        if frame_count<1 or cell<1 or atlas.width!=cell*8 or atlas.height<cell*math.ceil(frame_count/8):
            raise ValueError('Dimensions de l’atlas incompatibles avec les images du modèle.')
        if not sequences or len(sequences)%8:
            raise ValueError('Table native des huit directions introuvable.')
        self.title(title)
        self.geometry('920x690')
        self.minsize(780,570)
        self.transient(parent.winfo_toplevel())
        self.frames=[atlas.crop(((i%8)*cell,(i//8)*cell,(i%8+1)*cell,(i//8+1)*cell))
                     for i in range(frame_count)]
        self.sequences=sequences
        self.sequence_index=0
        self.step_index=0
        self.image_index=0
        self.playing=False
        self.job=None
        self.photos=[]
        heading=ttk.Frame(self,padding=10)
        heading.pack(fill='x')
        ttk.Label(heading,text=f'{frame_count} images · {len(sequences)//8} animations × 8 vues',
                  font=('Segoe UI',11,'bold')).pack(anchor='w')
        ttk.Label(heading,text='L’ordre des images, les durées et le miroir viennent de la ROM. Les noms des animations ne sont pas encore identifiés.',
                  wraplength=870).pack(anchor='w',pady=(3,0))
        content=ttk.Frame(self,padding=(10,0,10,10))
        content.pack(fill='both',expand=True)
        left=ttk.Frame(content)
        left.pack(side='left',fill='y',padx=(0,12))
        holder=tk.Frame(left,width=240,height=240,bg='#202939',relief='solid',bd=1)
        holder.pack()
        holder.pack_propagate(False)
        self.preview=tk.Label(holder,bg='#202939')
        self.preview.pack(fill='both',expand=True)
        self.status=ttk.Label(left,text='',wraplength=245)
        self.status.pack(anchor='w',pady=(8,8))
        ttk.Label(left,text='Animation native').pack(anchor='w')
        self.action=tk.StringVar(value='Animation 1')
        actions=[f'Animation {i+1}' for i in range(len(sequences)//8)]
        self.action_box=ttk.Combobox(left,textvariable=self.action,values=actions,state='readonly',width=24)
        self.action_box.pack(anchor='w',pady=(2,8))
        self.action_box.bind('<<ComboboxSelected>>',self.select_sequence)
        ttk.Label(left,text='Vue / direction').pack(anchor='w')
        self.direction=tk.StringVar(value='1 · '+VIEWS[0])
        views=[f'{i+1} · {name}' for i,name in enumerate(VIEWS)]
        self.direction_box=ttk.Combobox(left,textvariable=self.direction,values=views,state='readonly',width=24)
        self.direction_box.pack(anchor='w',pady=(2,8))
        self.direction_box.bind('<<ComboboxSelected>>',self.select_sequence)
        controls=ttk.Frame(left)
        controls.pack(anchor='w')
        ttk.Button(controls,text='◀ Image',command=lambda:self.change_step(-1)).pack(side='left')
        ttk.Button(controls,text='Image ▶',command=lambda:self.change_step(1)).pack(side='left',padx=5)
        self.play_button=ttk.Button(left,text='▶ Jouer cette animation',command=self.toggle)
        self.play_button.pack(anchor='w',pady=(10,5))
        ttk.Label(left,text='Vitesse de lecture').pack(anchor='w')
        self.speed=tk.StringVar(value='0.5×')
        ttk.Combobox(left,textvariable=self.speed,values=('0.25×','0.5×','1×','2×'),
                     state='readonly',width=8).pack(anchor='w',pady=(2,8))
        ttk.Button(left,text='Fermer',command=self.destroy).pack(anchor='w',pady=(8,0))
        right=ttk.Frame(content)
        right.pack(side='left',fill='both',expand=True)
        self.gallery=tk.Canvas(right,bg='#202939',highlightthickness=0)
        self.gallery.pack(side='left',fill='both',expand=True)
        scroll=ttk.Scrollbar(right,orient='vertical',command=self.gallery.yview)
        scroll.pack(side='right',fill='y')
        self.gallery.configure(yscrollcommand=scroll.set)
        self.gallery.bind('<Button-1>',self.select_at)
        self.gallery.bind('<MouseWheel>',lambda event:self.gallery.yview_scroll(-int(event.delta/120),'units'))
        self.tile=56
        for i,frame in enumerate(self.frames):
            photo=ImageTk.PhotoImage(frame.resize((42,42),Image.Resampling.NEAREST),master=self.gallery)
            self.photos.append(photo)
            x=(i%8)*self.tile+7;y=(i//8)*self.tile+3
            self.gallery.create_image(x,y,anchor='nw',image=photo)
            self.gallery.create_text(x+2,y+43,anchor='nw',text=str(i+1),fill='white')
        self.selection=self.gallery.create_rectangle(1,1,self.tile-1,self.tile-1,outline='#ffce54',width=3)
        self.gallery.configure(scrollregion=(0,0,8*self.tile,math.ceil(frame_count/8)*self.tile))
        self.show_step()
        self.protocol('WM_DELETE_WINDOW',self.destroy)

    def select_sequence(self,event=None):
        self.sequence_index=self.action_box.current()*8+self.direction_box.current()
        self.step_index=0
        self.show_step()
        self._reschedule()

    def show_step(self):
        sequence=self.sequences[self.sequence_index]
        self.step_index%=len(sequence['steps'])
        frame,duration=sequence['steps'][self.step_index]
        self._show_image(frame,sequence['mirror'])
        self.status.configure(text=f'Animation {self.sequence_index//8+1} · vue {self.sequence_index%8+1}\n'
                              f'Étape {self.step_index+1}/{len(sequence["steps"])} · image {frame+1} · durée {duration} unités')

    def _show_image(self,index,mirror=False):
        self.image_index=index
        image=ImageOps.mirror(self.frames[index]) if mirror else self.frames[index]
        scale=max(1,min(12,220//max(image.size)))
        photo=ImageTk.PhotoImage(image.resize((image.width*scale,image.height*scale),Image.Resampling.NEAREST),master=self.preview)
        self.preview.configure(image=photo)
        self.preview.image=photo
        x=(index%8)*self.tile;y=(index//8)*self.tile
        self.gallery.coords(self.selection,x+1,y+1,x+self.tile-1,y+self.tile-1)
        self.gallery.tag_raise(self.selection)
        top=self.gallery.canvasy(0)
        if y<top or y+self.tile>top+self.gallery.winfo_height():
            total=math.ceil(len(self.frames)/8)*self.tile
            self.gallery.yview_moveto(max(0,min(1,y/max(1,total))))

    def select_at(self,event):
        x=int(self.gallery.canvasx(event.x));y=int(self.gallery.canvasy(event.y))
        index=(y//self.tile)*8+x//self.tile
        if 0<=index<len(self.frames):
            self.pause()
            self._show_image(index)
            self.status.configure(text=f'Image {index+1}/{len(self.frames)} · vue brute dans l’atlas')

    def change_step(self,delta):
        self.step_index=(self.step_index+delta)%len(self.sequences[self.sequence_index]['steps'])
        self.show_step()
        self._reschedule()

    def toggle(self):
        if self.playing:self.pause()
        else:
            self.playing=True
            self.play_button.configure(text='⏸ Pause')
            self._reschedule()

    def pause(self):
        self.playing=False
        self.play_button.configure(text='▶ Jouer cette animation')
        if self.job:
            self.after_cancel(self.job)
            self.job=None

    def _reschedule(self):
        if self.job:
            self.after_cancel(self.job)
            self.job=None
        if self.playing:
            duration=self.sequences[self.sequence_index]['steps'][self.step_index][1]
            speed=float(self.speed.get().rstrip('×'))
            delay=max(50,round(duration*1000/60/speed))
            self.job=self.after(delay,self._advance)

    def _advance(self):
        self.job=None
        if self.playing:self.change_step(1)

    def destroy(self):
        self.pause()
        super().destroy()
