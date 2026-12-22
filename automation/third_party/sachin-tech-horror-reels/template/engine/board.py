# board.py <dir> <title> : joins shot stills into labelled storyboard sheets (8 per sheet)
import sys,glob
from PIL import Image,ImageDraw,ImageFont
d,title=sys.argv[1:3];fs=sorted(glob.glob(d+'/[0-9][0-9].jpg'));F=lambda s:ImageFont.truetype(__file__.replace('board.py','fonts/Anton-Regular.ttf'),s)
for k in range(0,len(fs),8):
    g=fs[k:k+8];w,h=450,800;S=Image.new('RGB',(4*w+100,((len(g)+3)//4)*(h+20)+110),'#0b0b10');D=ImageDraw.Draw(S);D.text((24,22),f'{title}   ({k//8+1}/{-(-len(fs)//8)})',font=F(44),fill='#ffd34d')
    for i,f in enumerate(g):
        x,y=20+(i%4)*(w+20),95+(i//4)*(h+20);S.paste(Image.open(f).resize((w,h),1),(x,y));D.rectangle((x,y,x+58,y+54),fill='#c4151c');D.text((x+12,y+2),str(k+i+1),font=F(34),fill='#fff')
    S.save(f'{d}/board{k//8+1}.jpg',quality=92)
