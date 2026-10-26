"""Rendu de libellés avec les glyphes NFTR présents dans la ROM."""
import struct
from PIL import Image, ImageFilter


def sfp_resources(raw):
    import ndspy.lz10
    data=bytes(ndspy.lz10.decompress(raw))
    base=struct.unpack_from('<I',data,16)[0]
    end=struct.unpack_from('<I',data,32)[0]
    result={}
    for offset in range(32,end,16):
        name,size,units,_=struct.unpack_from('<4I',data,offset)
        key=data[name:].split(b'\0')[0].decode('ascii')
        result[key]=data[base+units*32:base+units*32+size]
    return result


def decode_pac(pac,width,height,transparent=True):
    _,palette_offset,palette_size,map_offset,map_size,tile_offset,tile_size,_=struct.unpack_from('<8I',pac)
    assert palette_size in (32,512) and map_size>=2*(width//8)*(height//8)
    bpp=8 if palette_size==512 else 4
    colors=struct.unpack_from('<'+'H'*(palette_size//2),pac,palette_offset)
    palette=[tuple(((color>>shift)&31)*255//31 for shift in (0,5,10))+(0 if i==0 and transparent else 255,)
             for i,color in enumerate(colors)]
    result=Image.new('RGBA',(width,height))
    for ty in range(height//8):
        for tx in range(width//8):
            cell=struct.unpack_from('<H',pac,map_offset+2*(ty*(width//8)+tx))[0]
            for y in range(8):
                for x in range(8):
                    sx=7-x if cell&0x400 else x
                    sy=7-y if cell&0x800 else y
                    if bpp==8:
                        index=pac[tile_offset+(cell&1023)*64+sy*8+sx]
                    else:
                        byte=pac[tile_offset+(cell&1023)*32+sy*4+sx//2]
                        index=(byte>>(4*(sx%2)))&15
                    result.putpixel((tx*8+x,ty*8+y),palette[index])
    return result


def glyph_index(font,code):
    pointer=struct.unpack_from('<I',font,0x28)[0]
    while pointer:
        first,last,method,_=struct.unpack_from('<4H',font,pointer)
        if first<=code<=last:
            if method==0:
                return struct.unpack_from('<H',font,pointer+12)[0]+code-first
            if method==1:
                return struct.unpack_from('<H',font,pointer+12+2*(code-first))[0]
            if method==2:
                count=struct.unpack_from('<H',font,pointer+12)[0]
                for offset in range(pointer+14,pointer+14+count*4,4):
                    char,index=struct.unpack_from('<2H',font,offset)
                    if char==code: return index
        pointer=struct.unpack_from('<I',font,pointer+8)[0]
    raise ValueError(f'Caractère absent : {code:#x}')


def render_mask(font,text,letter_spacing=1):
    glyphs_pointer=struct.unpack_from('<I',font,0x20)[0]
    width,height,cell_size,baseline,max_width,bpp,flags=struct.unpack_from('<BBHBBBB',font,glyphs_pointer)
    assert flags==0 and bpp in (1,2)
    width_pointer=struct.unpack_from('<I',font,0x24)[0]
    first,last=struct.unpack_from('<2H',font,width_pointer)
    output=Image.new('L',(2048,height),0)
    cursor=0
    for char in text:
        from ie2_text import IE2_ENCODE_MAP
        code=IE2_ENCODE_MAP.get(char)
        if code is None:
            code=int.from_bytes(char.encode('cp932'),'big')
        index=glyph_index(font,code)
        assert first<=index<=last
        left,black,advance=struct.unpack_from('<bBB',font,width_pointer+8+3*(index-first))
        start=glyphs_pointer+8+cell_size*index
        cell=font[start:start+cell_size]
        for y in range(height):
            for x in range(black):
                bit=(y*width+x)*bpp
                value=(cell[bit//8]>>(8-bpp-bit%8))&((1<<bpp)-1)
                if value and 0<=cursor+left+x<2048:
                    output.putpixel((cursor+left+x,y),value*255//((1<<bpp)-1))
        cursor+=advance+letter_spacing
        if cursor>2048:
            raise ValueError('Ligne trop longue : raccourcis-la ou ajoute un retour à la ligne.')
    return output.crop((0,0,cursor,height))


def outlined(font,text,letter_spacing=1,line_gap=2):
    lines=text.replace('\r\n','\n').replace('\r','\n').split('\n')
    if len(lines)>3 or not text.strip():
        raise ValueError('Le libellé doit contenir de 1 à 3 lignes.')
    if len(lines)>1:
        images=[outlined(font,line,letter_spacing,line_gap) if line.strip() else Image.new('RGBA',(1,10)) for line in lines]
        result=Image.new('RGBA',(max(im.width for im in images),sum(im.height for im in images)+line_gap*(len(images)-1)))
        y=0
        for im in images:
            result.alpha_composite(im,((result.width-im.width)//2,y))
            y+=im.height+line_gap
        return result
    # FONT12T utilise les valeurs 1 et 2 pour les deux parties du trait.
    # Elles forment ensemble le glyphe plein, pas des niveaux d'anticrénelage.
    mask=render_mask(font,text,letter_spacing).point(lambda value:255 if value else 0)
    bounds=mask.getbbox()
    if bounds:
        mask=mask.crop(bounds)
    result=Image.new('RGBA',(mask.width+2,mask.height+2),(0,0,0,0))
    padded=Image.new('L',result.size,0)
    padded.paste(mask,(1,1))
    border=padded.filter(ImageFilter.MaxFilter(3))
    result.paste((255,255,255,255),(0,0),border)
    result.paste((246,131,8,255),(0,0),padded)
    return result


def label_canvas(font,text,scale=100,letter_spacing=1,line_gap=2,compact=False):
    """Même image pour le PAC, la zone tactile et l'aperçu ; alignement en tuiles."""
    if not (50<=scale<=200 and -1<=letter_spacing<=3 and 0<=line_gap<=8):
        raise ValueError('Taille : 50..200 %, lettres : -1..3 px, lignes : 0..8 px.')
    label=outlined(font,text,letter_spacing,line_gap)
    if scale!=100:
        label=label.resize((max(1,round(label.width*scale/100)),max(1,round(label.height*scale/100))),Image.Resampling.NEAREST)
    width=max(8 if compact else 64,((label.width+7)//8)*8)
    height=max(8 if compact else 24,((label.height+7)//8)*8)
    if width>248 or height>64:
        raise ValueError('Libellé trop grand : maximum 248 × 64 pixels et 3 lignes.')
    result=Image.new('RGBA',(width,height))
    result.alpha_composite(label,((width-label.width)//2,(height-label.height)//2))
    return result
