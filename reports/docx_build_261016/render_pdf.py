from pathlib import Path
import sys
import pypdfium2 as pdfium
from PIL import Image,ImageDraw

src=Path(sys.argv[1]); out=Path(sys.argv[2]);out.mkdir(parents=True,exist_ok=True)
pdf=pdfium.PdfDocument(src)
thumbs=[]
for i,p in enumerate(pdf):
    im=p.render(scale=1.7).to_pil().convert('RGB')
    im.save(out/f'page-{i+1}.png')
    im.thumbnail((300,425))
    tile=Image.new('RGB',(320,455),'#dddddd');tile.paste(im,((320-im.width)//2,20))
    ImageDraw.Draw(tile).text((10,435),str(i+1),fill='black')
    thumbs.append(tile)
for start in range(0,len(thumbs),6):
    tiles=thumbs[start:start+6]
    sheet=Image.new('RGB',(960,910),'white')
    for j,tile in enumerate(tiles):sheet.paste(tile,((j%3)*320,(j//3)*455))
    sheet.save(out/f'contact-{start//6+1}.png')
print(len(pdf))
