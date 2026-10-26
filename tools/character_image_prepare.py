"""Prepare a large illustration for IE2's 64x64 portrait or 32x32 icon."""
from collections import deque

from PIL import Image

from character_2d_import import _indexed


def _clear_edge_white(image, threshold=245):
    """Remove only near-white pixels connected to an image edge."""
    pixels=list(image.get_flattened_data())
    width,height=image.size
    seen=bytearray(len(pixels))
    pending=deque()
    def add(x,y):
        index=y*width+x
        if not seen[index]:
            seen[index]=1
            pending.append(index)
    for x in range(width):add(x,0);add(x,height-1)
    for y in range(height):add(0,y);add(width-1,y)
    while pending:
        index=pending.popleft()
        r,g,b,a=pixels[index]
        if a and min(r,g,b)<threshold:continue
        pixels[index]=(r,g,b,0)
        x,y=index%width,index//width
        if x:add(x-1,y)
        if x+1<width:add(x+1,y)
        if y:add(x,y-1)
        if y+1<height:add(x,y+1)
    result=Image.new('RGBA',image.size)
    result.putdata(pixels)
    return result


def resized_canvas(source,size,margin=2,remove_white=False,method='details'):
    """Resize the artwork without choosing its game palette yet."""
    if size not in (32,64):raise ValueError('Seules les images 32×32 et 64×64 sont prises en charge.')
    if not 0<=margin<size//3:raise ValueError('Marge invalide.')
    if method not in ('details','pixels'):raise ValueError('Méthode de réduction inconnue.')
    if source.width*source.height>4_000_000:
        raise ValueError('Image trop grande : limite de 4 millions de pixels.')
    image=source.convert('RGBA')
    if remove_white:image=_clear_edge_white(image)
    bounds=image.getchannel('A').getbbox()
    if not bounds:raise ValueError('Aucun dessin visible après suppression du fond.')
    image=image.crop(bounds)
    inner=size-2*margin
    scale=min(inner/image.width,inner/image.height)
    width=max(1,round(image.width*scale))
    height=max(1,round(image.height*scale))
    sampling=Image.Resampling.LANCZOS if method=='details' else Image.Resampling.NEAREST
    image=image.resize((width,height),sampling)
    canvas=Image.new('RGBA',(size,size),(0,0,0,0))
    canvas.alpha_composite(image,((size-width)//2,(size-height)//2))
    return canvas


def candidate_colors(canvas,limit=32):
    """Offer the most represented colors from a larger source palette."""
    opaque=[pixel[:3] for pixel in canvas.get_flattened_data() if pixel[3]>=128]
    if not opaque:return []
    strip=Image.new('RGB',(len(opaque),1))
    strip.putdata(opaque)
    reduced=strip.quantize(colors=min(limit,len(set(opaque))),method=Image.Quantize.MEDIANCUT,dither=Image.Dither.NONE)
    palette=reduced.getpalette()
    counts=reduced.getcolors() or []
    result=[]
    for _,index in sorted(counts,reverse=True):
        rgb=palette[index*3:index*3+3]
        color=tuple((channel*31+127)//255*255//31 for channel in rgb)
        if color not in result:result.append(color)
    return result


def apply_selected_colors(canvas,colors):
    """Map visible pixels to the user's selected DS colors."""
    if not 1<=len(colors)<=15:raise ValueError('Choisissez entre 1 et 15 couleurs.')
    palette=[tuple(color) for color in colors]
    result=Image.new('RGBA',canvas.size)
    cache={}
    pixels=[]
    for r,g,b,a in canvas.get_flattened_data():
        if a<128:
            pixels.append((0,0,0,0))
            continue
        source=(r,g,b)
        if source not in cache:
            cache[source]=min(palette,key=lambda color:3*(r-color[0])**2+4*(g-color[1])**2+2*(b-color[2])**2)
        pixels.append((*cache[source],255))
    result.putdata(pixels)
    return result


def prepare_image(source,size,margin=2,remove_white=False,method='details',selected_colors=None):
    """Return a transparent game-palette image, preserving the source aspect ratio."""
    canvas=resized_canvas(source,size,margin,remove_white,method)
    if selected_colors is not None:return apply_selected_colors(canvas,selected_colors)
    indices,palette=_indexed(canvas)
    colors=[]
    for index in range(16):
        word=int.from_bytes(palette[index*2:index*2+2],'little')
        colors.append(((word&31)*255//31,((word>>5)&31)*255//31,((word>>10)&31)*255//31,0 if index==0 else 255))
    result=Image.new('RGBA',(size,size))
    result.putdata([colors[index] for index in indices])
    return result
