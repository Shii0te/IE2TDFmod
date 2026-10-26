"""Explorateur séparé des assets : catalogue, variantes 2D et extraction native."""
import json
import tkinter as tk
from tkinter import ttk,filedialog,messagebox,simpledialog
from pathlib import Path
from PIL import Image,ImageTk
from character_assets import CharacterAssets,MODEL_BANKS,VERSION_USAGE,CATEGORIES,canonical_bank,version_bank

ROOT=Path(__file__).resolve().parents[1]

class AssetExplorer(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title('IE2 — Atelier des apparences')
        self.geometry('1440x860');self.minsize(1180,740)
        self.catalog=None;self.current=None;self.images=[]
        self.assembly={}
        self.preview_mode='piece';self.viewer_version=tk.StringVar(value='S')
        self.names_path=ROOT/'rom/projets/noms_assets.json'
        try:self.asset_names=json.loads(self.names_path.read_text(encoding='utf-8'))
        except (OSError,ValueError):self.asset_names={}
        style=ttk.Style(self);style.theme_use('clam')
        style.configure('TFrame',background='#f4f6fb');style.configure('TLabel',background='#f4f6fb',foreground='#19263b',font=('Segoe UI',10))
        style.configure('TButton',padding=7);style.configure('Treeview',rowheight=27,font=('Segoe UI',10))
        top=ttk.Frame(self,padding=14);top.pack(fill='x')
        ttk.Label(top,text='Atelier des apparences',font=('Segoe UI',18,'bold')).pack(side='left')
        ttk.Button(top,text='Choisir une ROM…',command=self.choose_rom).pack(side='right')
        ttk.Label(self,text='Explorer et extraire • La ROM reste intacte',padding=(16,0,16,8)).pack(anchor='w')
        tabs=ttk.Notebook(self);tabs.pack(fill='both',expand=True,padx=14,pady=6)
        people=ttk.Frame(tabs,padding=10);models=ttk.Frame(tabs,padding=10)
        tabs.add(people,text='Personnages & variantes 2D');tabs.add(models,text='Pièces 3D & animations')
        people.columnconfigure(0,weight=1);people.columnconfigure(1,weight=1);people.rowconfigure(1,weight=1)
        self.search=tk.StringVar();self.search.trace_add('write',lambda *_:self.filter())
        ttk.Entry(people,textvariable=self.search).grid(row=0,column=0,sticky='ew',padx=(0,12),pady=(0,8))
        listing=ttk.Frame(people);listing.grid(row=1,column=0,sticky='nsew',padx=(0,12))
        self.tree=ttk.Treeview(listing,columns=('name','shared'),show='headings',selectmode='browse')
        self.tree.heading('name',text='Personnage');self.tree.heading('shared',text='Même forme 2D')
        self.tree.column('name',width=230);self.tree.column('shared',width=110,stretch=False)
        self.tree.pack(side='left',fill='both',expand=True)
        scrollbar=ttk.Scrollbar(listing,command=self.tree.yview);scrollbar.pack(side='right',fill='y');self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.bind('<<TreeviewSelect>>',self.select)
        right=ttk.Frame(people);right.grid(row=0,column=1,rowspan=2,sticky='nsew')
        self.heading=ttk.Label(right,text='Choisis un personnage',font=('Segoe UI',14,'bold'));self.heading.pack(anchor='w')
        self.preview=ttk.Frame(right);self.preview.pack(anchor='w',pady=12)
        self.piclabels=[]
        for column,caption in enumerate(('Portrait','Icône de liste','Sur la map')):
            ttk.Label(self.preview,text=caption).grid(row=0,column=column,padx=8)
            label=ttk.Label(self.preview);label.grid(row=1,column=column,padx=8);self.piclabels.append(label)
        ttk.Label(right,text='Couleurs existantes pour cette forme de tête').pack(anchor='w',pady=(12,4))
        self.palette=tk.StringVar();self.palette_box=ttk.Combobox(right,textvariable=self.palette,state='readonly',width=44);self.palette_box.pack(anchor='w')
        self.palette_box.bind('<<ComboboxSelected>>',lambda event:self.preview_character())
        self.details=tk.Text(right,height=12,width=46,wrap='word',font=('Segoe UI',10),relief='flat',background='#fff');self.details.pack(fill='x',pady=12)
        ttk.Button(right,text='Extraire les ressources liées…',command=self.export_person).pack(anchor='w')
        ttk.Label(right,text='Les couleurs choisies ici concernent le sprite 2D.\nLes petites et grandes silhouettes ne sont pas encore\nregroupées en catégories fiables.',wraplength=430).pack(anchor='w',pady=10)
        # Reserve the footer's natural height; only the preview row shrinks.
        models.columnconfigure(0,weight=1);models.rowconfigure(3,weight=1)
        self.bank=tk.StringVar(value='pbh');self.bankbox=ttk.Combobox(models,values=[f'{key} — {name}' for key,name in CATEGORIES.items()],state='readonly',width=50);self.bankbox.current(1);self.bankbox.grid(row=0,column=0,sticky='w')
        self.bankbox.bind('<<ComboboxSelected>>',lambda event:self.load_bank())
        usage_label=ttk.Label(models,text=VERSION_USAGE,wraplength=1250);usage_label.grid(row=1,column=0,sticky='ew',pady=4)
        models.bind('<Configure>',lambda event:usage_label.configure(wraplength=max(400,event.width-25)))
        versions=ttk.Frame(models);versions.grid(row=2,column=0,sticky='ew')
        ttk.Label(versions,text='Aperçu :').pack(side='left')
        for version in ('B','S'):ttk.Radiobutton(versions,text=f'Vue {version}',variable=self.viewer_version,value=version,command=self.change_viewer_version).pack(side='left',padx=5)
        ttk.Label(versions,text='Export : B + S disponibles, quel que soit l’aperçu choisi.').pack(side='left',padx=12)
        browser=ttk.Frame(models);browser.grid(row=3,column=0,sticky='nsew',pady=8)
        left=ttk.Frame(browser);left.pack(side='left',fill='both',expand=True,padx=(0,10))
        self.model_search=tk.StringVar();self.model_search.trace_add('write',lambda *_:self.load_bank())
        ttk.Entry(left,textvariable=self.model_search).pack(fill='x',pady=(0,5))
        self.modeltree=ttk.Treeview(left,columns=('key','name'),show='headings',height=10)
        self.modeltree.heading('key',text='N°');self.modeltree.heading('name',text='Pièce / personnage')
        self.modeltree.column('key',width=70,stretch=False);self.modeltree.column('name',width=260)
        self.modeltree.pack(side='left',fill='both',expand=True)
        scroll=ttk.Scrollbar(left,command=self.modeltree.yview);scroll.pack(side='right',fill='y');self.modeltree.configure(yscrollcommand=scroll.set)
        from asset_preview_widget import AssetPreview3D
        assembly=ttk.LabelFrame(browser,text='Personnage 3D',padding=10);assembly.pack(side='right',fill='y',padx=(10,0))
        ttk.Label(assembly,text='Réunis les trois pièces',font=('Segoe UI',11,'bold')).pack(anchor='w')
        ttk.Label(assembly,text='Le maillot dépend de l’équipe en jeu.',wraplength=210).pack(anchor='w',pady=(3,12))
        self.assembly_labels={}
        for slot,title in [('visage','Visage'),('coiffure','Coiffure'),('gabarit','Gabarit')]:
            row=ttk.Frame(assembly);row.pack(fill='x',pady=6)
            ttk.Label(row,text=title,font=('Segoe UI',10,'bold')).pack(anchor='w')
            label=ttk.Label(row,text='À choisir',wraplength=210);label.pack(anchor='w');self.assembly_labels[slot]=label
            commands=ttk.Frame(row);commands.pack(anchor='w')
            ttk.Button(commands,text='Voir',command=lambda slot=slot:self.view_assembly_piece(slot)).pack(side='left')
            ttk.Button(commands,text='Retirer',command=lambda slot=slot:self.remove_assembly_piece(slot)).pack(side='left',padx=3)
        ttk.Button(assembly,text='Ajouter la pièce sélectionnée →',command=self.add_assembly_piece).pack(fill='x',pady=10)
        self.assembly_progress=tk.StringVar(value='0 / 3 pièces')
        ttk.Label(assembly,textvariable=self.assembly_progress).pack(anchor='w')
        self.assembly_export=ttk.Button(assembly,text='Exporter l’ensemble…',command=self.export_assembly,state='disabled');self.assembly_export.pack(fill='x',pady=8)
        self.assembly_preview=ttk.Button(assembly,text='Voir l’ensemble en 3D',command=self.preview_assembly,state='disabled');self.assembly_preview.pack(fill='x',pady=4)
        ttk.Label(assembly,text='Fichiers Personnage_B.blend et Personnage_S.blend à ouvrir directement dans Blender.',wraplength=210).pack(anchor='w')
        self.model_view=AssetPreview3D(browser);self.model_view.pack(side='right',fill='both',expand=True)

        self.modeltree.bind('<<TreeviewSelect>>',self.model_info)
        self.model_details=tk.Text(models,height=3,wrap='word',font=('Segoe UI',10));self.model_details.grid(row=4,column=0,sticky='ew')
        actions=ttk.Frame(models);actions.grid(row=5,column=0,sticky='ew',pady=6)
        self.action_buttons=[]
        for index,(text,command) in enumerate([
            ('Exporter la pièce…',self.export_model),('Nommer la sélection…',self.rename_asset),
            ('Formats natifs du jeu…',self.export_native_model),
            ('Convertir un ancien export…',self.convert_saved_export),
            ('Préparer le convertisseur 3D',self.install_converter)]):
            button=ttk.Button(actions,text=text,command=command)
            button.grid(row=index//3,column=index%3,sticky='ew',padx=3,pady=3)
            self.action_buttons.append(button)
        for column in range(3):actions.columnconfigure(column,weight=1,uniform='actions')
        links=ttk.Frame(models);links.grid(row=6,column=0,sticky='ew',pady=3)
        ttk.Label(links,text='Ressources liées :').pack(side='left')
        self.related_box=ttk.Combobox(links,state='readonly',width=65);self.related_box.pack(side='left',fill='x',expand=True,padx=6)
        self.related_box.bind('<<ComboboxSelected>>',self.open_related)
        self.related=[]
        ttk.Label(models,text='Export Blender : textures intégrées et articulations conservées. Réimport ROM encore en développement.',wraplength=950).grid(row=7,column=0,sticky='w')
        self.status=tk.StringVar(value='Chargement de la ROM originale…');ttk.Label(self,textvariable=self.status,padding=12).pack(side='bottom',fill='x',before=tabs)
        self.after(100,lambda:self.load_rom(ROOT/'rom/original/jeu.nds'))

    def choose_rom(self):
        path=filedialog.askopenfilename(parent=self,title='ROM à explorer',filetypes=[('ROM Nintendo DS','*.nds')])
        if path:self.load_rom(path)

    def refresh_assembly(self):
        for slot,label in self.assembly_labels.items():
            piece=self.assembly.get(slot)
            label.configure(text=self.piece_label(*piece) if piece else 'À choisir')
        self.assembly_progress.set(f'{len(self.assembly)} / 3 pièces')
        self.assembly_export.configure(state='normal' if len(self.assembly)==3 else 'disabled')
        self.assembly_preview.configure(state='normal' if len(self.assembly)==3 else 'disabled')

    def add_assembly_piece(self):
        selected=self.modeltree.selection()
        if not self.catalog or not selected:return
        bank=self.bank.get();key=int(selected[0])
        slot={'pbf':'visage','psf':'visage','pbh':'coiffure','psh':'coiffure','pbb':'gabarit','psb':'gabarit'}.get(bank)
        if slot is None:
            self.status.set('Choisis un visage, une coiffure ou un corps pour définir le gabarit.');return
        self.assembly[slot]=(canonical_bank(bank),key);self.refresh_assembly()
        if len(self.assembly)==3:self.preview_assembly()
        self.status.set('Pièce ajoutée au personnage 3D.')

    def remove_assembly_piece(self,slot):
        self.assembly.pop(slot,None);self.refresh_assembly()
        self.model_view.clear()

    def view_assembly_piece(self,slot):
        if slot in self.assembly:self.select_asset(*self.assembly[slot])

    def preview_assembly(self):
        if not self.catalog or len(self.assembly)!=3:return
        self.preview_mode='assembly'
        selection={slot:(version_bank(bank,self.viewer_version.get()),key) for slot,(bank,key) in self.assembly.items()}
        missing=[slot for slot,(bank,key) in selection.items() if key not in self.catalog.entries('data_iz/model/char/'+bank)]
        if missing:
            self.model_view.clear();self.model_view.caption.set('Vue '+self.viewer_version.get()+' indisponible pour : '+', '.join(missing)+'. Essaie l’autre vue.');return
        self.model_view.load_assembly(self.catalog,selection)

    def change_viewer_version(self):
        if self.preview_mode=='assembly':self.preview_assembly()
        else:self.model_info()

    def piece_label(self,bank,key):
        variants=self.catalog.variants(bank,key)
        if not variants:return f'Pièce {key} absente'
        label=self.catalog.asset_info(*variants[0])['label']
        if canonical_bank(bank) in ('pbf','pbh','pbb','pbs'):label+=' · '+ ' + '.join(b[1].upper() for b,_ in variants)
        return label

    def export_assembly(self):
        if len(self.assembly)!=3:return
        target=self.output_folder('Personnage_3D')
        if target is None:return
        try:
            from character_blender import export_blender_assembly
            self.status.set('Création des personnages Blender B et S…');self.update_idletasks()
            files=export_blender_assembly(self.catalog,self.assembly,target)
            self.status.set(f'Blender : {", ".join(files)} dans {target}')
            messagebox.showinfo('Export Blender terminé','Dans Blender, utilise Fichier > Ouvrir et choisis :\n'+ '\n'.join(str(target/name) for name in files),parent=self)
        except Exception as error:messagebox.showerror('Export du personnage 3D',str(error),parent=self)

    def load_rom(self,path):
        try:
            self.status.set('Lecture des ressources…');self.update_idletasks()
            catalog=CharacterAssets(path)
            self.assembly.clear();self.refresh_assembly()
            self.catalog=catalog;self.current=None;self.search.set('');self.filter();self.load_bank()
            self.status.set(f'{Path(path).name} • {len(catalog.db.characters)} personnages • lecture seule')
        except Exception as error:messagebox.showerror('Lecture impossible',str(error),parent=self)

    def filter(self):
        if self.catalog is None:return
        self.tree.delete(*self.tree.get_children())
        query=self.search.get().casefold()
        for ch in self.catalog.db.characters:
            if query in ch.full_name.casefold() or query in ch.short_name.casefold():
                self.tree.insert('','end',iid=str(ch.index),values=(ch.full_name,len(self.catalog.shapes[ch.spr_id])))

    def select(self,event=None):
        selection=self.tree.selection()
        if not selection:return
        self.current=next(ch for ch in self.catalog.db.characters if ch.index==int(selection[0]))
        variants=self.catalog.shapes[self.current.spr_id]
        self.palette_choices={f'{ch.full_name} — palette {ch.pal_id}':ch.pal_id for ch in variants}
        self.palette_box.configure(values=list(self.palette_choices))
        self.palette.set(next(name for name,value in self.palette_choices.items() if value==self.current.pal_id))
        self.preview_character()

    def preview_character(self):
        if self.current is None:return
        try:
            ch=self.current;self.heading.configure(text=ch.full_name)
            palette=self.palette_choices[self.palette.get()]
            pics=(self.catalog.portrait(ch),self.catalog.icon(ch),self.catalog.sprite(ch,palette))
            self.images=[]
            for label,picture in zip(self.piclabels,pics):
                background=Image.new('RGBA',(128,128),(34,42,58,255))
                if picture is not None:
                    resized=picture.resize((128,128),Image.Resampling.NEAREST);background.alpha_composite(resized)
                photo=ImageTk.PhotoImage(background);self.images.append(photo);label.configure(image=photo)
            variants=self.catalog.shapes[ch.spr_id]
            self.details.configure(state='normal');self.details.delete('1.0','end')
            self.details.insert('1.0',f'Forme 2D partagée par {len(variants)} personnages.\n{len({v.pal_id for v in variants})} palettes référencées pour cette forme.\n\nTenue actuelle : {self.catalog.db.wear_label(ch.outfit_row)}\n\nL’extraction fournit des atlas PNG avec toutes les images de direction et d’animation de la tête et du corps, ainsi que leurs palettes PNG.\n\nL’extraction inclut aussi les portraits disponibles et les pièces de visage/tête 3D identifiées. Les liens corps/chaussures/animations restent à compléter.')
            self.details.configure(state='disabled')
        except Exception as error:messagebox.showerror('Aperçu',str(error),parent=self)

    def output_folder(self,name):
        parent=filedialog.askdirectory(parent=self,title='Choisir le dossier de destination',initialdir=str(ROOT/'rom/export'))
        if not parent:return None
        safe=''.join(c if c.isalnum() or c in '-_' else '_' for c in name)
        target=Path(parent)/safe;counter=2
        while target.exists():target=Path(parent)/f'{safe}_{counter}';counter+=1
        return target

    def export_person(self):
        if self.current is None:return
        target=self.output_folder(self.current.full_name)
        if target is None:return
        try:
            self.catalog.export_character(self.current,target,self.palette_choices[self.palette.get()])
            self.status.set(f'Ressources extraites : {target}')
            messagebox.showinfo('Extraction terminée',f'Ressources disponibles dans :\n{target}\n\nLe manifeste indique les correspondances et les limites actuelles.',parent=self)
        except Exception as error:messagebox.showerror('Extraction',str(error),parent=self)

    def load_bank(self):
        if self.catalog is None:return
        self.bank.set(self.bankbox.get().split(' — ')[0]);self.modeltree.delete(*self.modeltree.get_children())
        if hasattr(self,'model_view'):self.model_view.clear()
        if hasattr(self,'related_box'):self.related=[];self.related_box.set('');self.related_box.configure(values=())
        bank=self.bank.get();query=self.model_search.get().casefold()
        for key in self.catalog.category_keys(bank):
            custom=self.asset_names.get(f'{self.catalog.source_hash}:{bank}:{key}','')
            label=(custom+' · ' if custom else '')+self.piece_label(bank,key)
            if query in f'{key} {label}'.casefold():self.modeltree.insert('','end',iid=str(key),values=(key,label))

    def rename_asset(self):
        selection=self.modeltree.selection()
        if not selection:return
        key=selection[0];identity=f'{self.catalog.source_hash}:{self.bank.get()}:{key}'
        name=simpledialog.askstring('Nom de la ressource','Nom pour reconnaître cette ressource (vide pour rétablir le nom automatique) :',initialvalue=self.asset_names.get(identity,''),parent=self)
        if name is None:return
        if name.strip():self.asset_names[identity]=name.strip()
        else:self.asset_names.pop(identity,None)
        try:
            self.names_path.parent.mkdir(parents=True,exist_ok=True)
            temporary=self.names_path.with_suffix('.json.tmp')
            temporary.write_text(json.dumps(self.asset_names,ensure_ascii=False,indent=2),encoding='utf-8');temporary.replace(self.names_path)
        except OSError as error:
            messagebox.showerror('Nom non enregistré',str(error),parent=self);return
        self.load_bank()
        if self.modeltree.exists(key):self.modeltree.selection_set(key);self.modeltree.see(key)

    def select_asset(self,bank,key):
        self.model_search.set('')
        if bank in ('psf','psh','psb','pss'):self.viewer_version.set('S')
        self.bankbox.current(list(CATEGORIES).index(canonical_bank(bank)));self.load_bank()
        if self.modeltree.exists(str(key)):
            self.modeltree.selection_set(str(key));self.modeltree.see(str(key));self.model_info()

    def other_version(self):
        self.viewer_version.set('B' if self.viewer_version.get()=='S' else 'S');self.change_viewer_version()

    def open_related(self,event=None):
        index=self.related_box.current()
        if 0<=index<len(self.related):self.select_asset(*self.related[index])

    def model_info(self,event=None):
        selection=self.modeltree.selection()
        if not selection:return
        try:
            self.preview_mode='piece';bank=version_bank(self.bank.get(),self.viewer_version.get());key=int(selection[0])
            if key not in self.catalog.entries('data_iz/model/char/'+bank):
                self.model_view.clear();self.model_view.caption.set('Cette pièce ne possède pas de version '+self.viewer_version.get()+'. Essaie l’autre vue.');return
            self.model_view.load(self.catalog,bank,key)
            info=self.catalog.asset_info(bank,key)
            text=f'Vue {self.viewer_version.get()} · '+info['label']+'\n'+info['details']
            self.related=self.catalog.related_assets(bank,key)
            self.related_box.configure(values=[f'{bank} {key} · '+self.catalog.asset_info(bank,key)['label'] for bank,key in self.related])
            self.related_box.set('Choisir une ressource liée…' if self.related else 'Aucun lien confirmé vers un corps ou une texture')
            self.model_details.delete('1.0','end');self.model_details.insert('1.0',text)
        except Exception as error:self.status.set(str(error))

    def install_converter(self):
        from character_blender import APICULA
        if APICULA.is_file():
            self.status.set('Le convertisseur 3D est déjà disponible.');return
        from asset_tools_setup import install
        try:
            self.status.set('Téléchargement du convertisseur libre depuis son dépôt officiel…');self.update_idletasks()
            install();self.status.set('Convertisseur 3D prêt.')
        except Exception as error:messagebox.showerror('Convertisseur 3D',str(error),parent=self)

    def export_blender(self):
        selection=self.modeltree.selection()
        if not selection:return
        bank=self.bank.get();key=int(selection[0]);target=self.output_folder(f'Base_Blender_{bank}_{key}')
        if target is None:return
        try:
            from character_blender import convert_base
            self.status.set('Préparation de la base Blender…');self.update_idletasks()
            target.mkdir(parents=True,exist_ok=False)
            variants=self.catalog.variants(bank,key)
            files=[]
            import shutil
            for variant,k in variants:
                convert_base(self.catalog,variant,k,target/variant)
                blends=list((target/variant/'blender').glob('*.blend'))
                if not blends:raise ValueError('Blender est introuvable : seuls les GLB ont été créés. Utilise Fichier > Importer > glTF 2.0 pour ces fichiers.')
                filename=f'Piece_{variant[1].upper()}.blend'
                shutil.copy2(blends[0],target/filename);files.append(filename)
            (target/'manifest.json').write_text(json.dumps({'source_sha256':self.catalog.source_hash,'variants':variants},indent=2),encoding='utf-8')
            self.status.set(f'Base Blender prête : {target}')
            messagebox.showinfo('Base Blender',f'Base préparée dans :\n{target}\n\nFichier > Ouvrir dans Blender :\n'+ '\n'.join(files),parent=self)
        except Exception as error:messagebox.showerror('Base Blender',str(error),parent=self)

    def export_model(self):
        if self.bank.get() in ('pbf','pbh','pbb','pbs'):self.export_blender()
        else:self.export_native_model()

    def convert_saved_export(self):
        if not self.catalog:return
        folder=filedialog.askdirectory(parent=self,title='Choisir le dossier exporté contenant manifest.json')
        if not folder:return
        try:
            source=Path(folder);data=json.loads((source/'manifest.json').read_text(encoding='utf-8'))
            if data.get('source_sha256')!=self.catalog.source_hash:raise ValueError('Charge dans l’atelier la ROM qui a servi à cet export avant de le convertir.')
            selection={slot:(piece['bank'],piece['key']) for slot,piece in data.get('selection',{}).items()}
            if set(selection)!={'visage','coiffure','gabarit'}:raise ValueError('Ce dossier ne contient pas un ensemble visage/coiffure/gabarit. Réexporte la pièce avec « Exporter la pièce ».')
            target=source/'Pour_Blender';counter=2
            while target.exists():target=source/f'Pour_Blender_{counter}';counter+=1
            from character_blender import export_blender_assembly
            self.status.set('Conversion de l’ancien export vers Blender…');self.update_idletasks()
            files=export_blender_assembly(self.catalog,selection,target)
            messagebox.showinfo('Conversion terminée','Fichier > Ouvrir dans Blender :\n'+'\n'.join(str(target/name) for name in files),parent=self)
            self.status.set(f'Conversion terminée : {target}')
        except Exception as error:messagebox.showerror('Conversion Blender',str(error),parent=self)

    def export_native_model(self):
        selection=self.modeltree.selection()
        if not selection:return
        bank=self.bank.get();key=int(selection[0]);target=self.output_folder(f'{bank}_{key}')
        if target is None:return
        try:
            self.catalog.export_piece(bank,key,target)
            self.status.set(f'Extraction terminée : {target}')
        except Exception as error:messagebox.showerror('Extraction',str(error),parent=self)

if __name__=='__main__':AssetExplorer().mainloop()
