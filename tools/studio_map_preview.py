"""Aperçu de map réutilisable : provenance réelle, coordonnées et placement."""
import math
import tkinter as tk
from tkinter import ttk
from zoom_canvas import ZoomCanvas


def calculate_calibration(xmin,xmax,ymin,ymax,left=0,top=0,right=256,bottom=256):
    """Blender XY -> Studio XZ, avec Z=-Y et une image orientée nord en haut."""
    import math
    values=[xmin,xmax,ymin,ymax,left,top,right,bottom]
    if not all(math.isfinite(float(v)) for v in values) or xmax<=xmin or ymax<=ymin or right<=left or bottom<=top:
        raise ValueError('Les dimensions doivent être positives et les bornes dans le bon ordre.')
    sx=(right-left)/(xmax-xmin)
    sz=(bottom-top)/(ymax-ymin)
    return left-xmin*sx,top+ymax*sz,sx,sz


def draw_facing(canvas,x,y,degrees,sx=1,sz=1,color='#315efb'):
    """Direction moteur : 0° Est, 90° Sud ; taille constante au zoom."""
    angle=math.radians(float(degrees))
    dx,dy=math.cos(angle)*sx,math.sin(angle)*sz
    norm=math.hypot(dx,dy)
    if not norm or not math.isfinite(norm):return
    cx,cy=canvas.to_canvas(x,y)
    dx,dy=dx/norm,dy/norm
    points=(cx+dx*5,cy+dy*5,cx+dx*19,cy+dy*19)
    tk.Canvas.create_line(canvas,*points,fill='white',width=5,arrow='last',arrowshape=(10,12,5))
    tk.Canvas.create_line(canvas,*points,fill=color,width=2,arrow='last',arrowshape=(8,10,4))


class MapPreview(ttk.Frame):
    def __init__(self,parent,app,get_state,on_place=None,title='Minimap',size=320,get_direction=None):
        super().__init__(parent,padding=6)
        self.app,self.get_state,self.on_place=app,get_state,on_place
        self.get_direction=get_direction
        self.job=None
        self.traces=[]
        self.calibration=None
        ttk.Label(self,text=title,font=('Segoe UI Semibold',10)).pack(anchor='w')
        self.canvas=ZoomCanvas(self,self.refresh,view_w=size,view_h=size)
        self.canvas.toolbar(self).pack(anchor='w',pady=4)
        self.canvas.pack(anchor='w')
        self.status=ttk.Label(self,text='',wraplength=size)
        self.status.pack(anchor='w',pady=4)
        self.canvas.bind('<Button-1>',self.place)
        self.canvas.bind('<B1-Motion>',self.place)

    def watch(self,*variables):
        for variable in variables:
            self.traces.append((variable,variable.trace_add('write',self.schedule)))
        self.schedule()

    def destroy(self):
        if self.job is not None:
            self.after_cancel(self.job)
            self.job=None
        for variable,trace in self.traces:
            variable.trace_remove('write',trace)
        self.traces=[]
        super().destroy()

    def schedule(self,*_):
        if self.job is not None:
            self.after_cancel(self.job)
        self.job=self.after(160,self.refresh)

    def refresh(self):
        self.job=None
        try:
            name,position,size,editable=self.get_state()
            image,calibration,_=self.app._entry_map_view(name)
            self.calibration=calibration
            self.canvas.clear(image)
            if image is None:
                self.calibration=None
                self.status.configure(text=f'{name} : aucune minimap disponible dans la source choisie.')
                return
            message=f'{name}'
            if calibration is not None and position is not None:
                ox,oy,sx,sz=calibration
                x,y,z=map(float,position)
                px,py=ox+x*sx,oy+z*sz
                if size is not None:
                    width,_,depth=map(float,size)
                    self.canvas.create_rectangle(px-width*sx/2,py-depth*sz/2,px+width*sx/2,py+depth*sz/2,outline='#f59e0b',width=2)
                self.canvas.create_oval(px-5,py-5,px+5,py+5,fill='#315efb',outline='white',width=2)
                if self.get_direction is not None:
                    direction=self.get_direction()
                    if direction is not None:
                        draw_facing(self.canvas,px,py,direction,sx,sz)
                        message+=f' · Orientation {float(direction)%360:g}°'
                message+=f' · X={x:g} · Y={y:g} · Z={z:g}'
                message+='\nClique pour placer le point. La hauteur Y reste réglable.' if editable else '\nPosition du modèle de recrutement (lecture seule).'
            elif calibration is None:
                message+='\nMinimap non calibrée : placement désactivé.'
            else:
                message+='\nPosition du modèle non disponible.'
            self.status.configure(text=message)
        except (ValueError,KeyError,tk.TclError,OSError) as exc:
            self.calibration=None
            self.canvas.clear(None)
            self.status.configure(text=f'Aperçu indisponible : {exc}')

    def place(self,event):
        if self.calibration is None or self.on_place is None:
            return
        _,_,_,editable=self.get_state()
        if not editable:
            return
        ox,oy,sx,sz=self.calibration
        if not sx or not sz:
            return
        px,py=self.canvas.img_xy(event)
        self.on_place(round((px-ox)/sx,3),round((py-oy)/sz,3))
        self.refresh()
