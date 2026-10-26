"""Installation locale du convertisseur libre, depuis la publication officielle."""
import hashlib,io,json,urllib.request,zipfile
from pathlib import Path

URL='https://github.com/scurest/apicula/releases/download/continuous/apicula-latest-windows.zip'

def install(root=None):
    root=Path(root) if root else Path(__file__).resolve().parents[1]/'.tools/apicula'
    root=root.resolve();root.mkdir(parents=True,exist_ok=True)
    with urllib.request.urlopen(urllib.request.Request(URL,headers={'User-Agent':'IE2-Mod-Studio'}),timeout=30) as response:
        data=response.read(32*1024*1024+1)
    if len(data)>32*1024*1024:raise ValueError('Archive du convertisseur trop volumineuse.')
    archive=zipfile.ZipFile(io.BytesIO(data))
    if sum(info.file_size for info in archive.infolist())>128*1024*1024:raise ValueError('Archive décompressée trop volumineuse.')
    for entry in archive.infolist():
        if not (root/entry.filename).resolve().is_relative_to(root):raise ValueError('Chemin d’archive invalide.')
    archive.extractall(root)
    (root/'source.json').write_text(json.dumps(dict(url=URL,sha256=hashlib.sha256(data).hexdigest()),indent=2),encoding='utf-8')
    if not (root/'apicula.exe').is_file():raise ValueError('Exécutable absent de l’archive.')
    return root/'apicula.exe'

if __name__=='__main__':print(install())
