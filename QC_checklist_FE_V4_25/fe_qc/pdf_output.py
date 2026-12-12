"""Export annotated full sheets as a raster PDF, retaining markup header and colors."""
import os
import fitz
from PIL import Image


def export(path, report, out_dir, base, image_key="markup_image", suffix="_annotated.pdf"):
    target=os.path.join(out_dir,base+suffix)
    with fitz.open(path) as source, fitz.open() as output:
        for p in report['pages']:
            image=p[image_key]
            with Image.open(image) as im: w,h=im.size
            width=source[p['page']-1].rect.width
            page=output.new_page(width=width,height=width*h/w)
            page.insert_image(page.rect,filename=image)
        output.save(target,deflate=True)
    return target
