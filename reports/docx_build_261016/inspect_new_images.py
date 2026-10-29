from pathlib import Path
from zipfile import ZipFile
from PIL import Image, ImageDraw

base=Path(__file__).resolve().parent/'attached_images'
base.mkdir(exist_ok=True)
with ZipFile('C:/Users/RND-001/Documents/[261015] AMR_객체인식_프로그램_산출물_v2.docx') as z:
    names=[n for n in z.namelist() if n.startswith('word/media/')]
    for n in names:
        (base/Path(n).name).write_bytes(z.read(n))
sheet=Image.new('RGB',(1200,1400),'#eeeeee')
for i,n in enumerate(names):
    im=Image.open(base/Path(n).name).convert('RGB'); im.thumbnail((570,420))
    x=(i%2)*600;y=(i//2)*465
    sheet.paste(im,(x,y+30));ImageDraw.Draw(sheet).text((x+10,y+5),Path(n).name,fill='black')
sheet.save(base/'inventory.png')
