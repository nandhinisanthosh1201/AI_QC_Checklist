import os
import cv2
import numpy as np
from .io_utils import load_pages
from .ocr import run_ocr
from .vector import extract

def pages(path, legacy=False, dpi=200, no_ocr=False):
    if not legacy and os.path.splitext(path)[1].lower()=='.pdf':
        import fitz
        with fitz.open(path) as doc:
            for p in doc:
                pix=p.get_pixmap(dpi=dpi,alpha=False)
                img=cv2.cvtColor(np.frombuffer(pix.samples,np.uint8).reshape(pix.height,pix.width,3),cv2.COLOR_RGB2BGR)
                texts, seg=extract(p,pix,dpi/72)
                if not texts: texts=[] if no_ocr else run_ocr(img); source='OCR disabled; no native text' if no_ocr else 'OCR'
                else: source='native PDF text (not OCR-verified)'
                yield img,texts,seg,source
    else:
        for img in load_pages(path,dpi): yield img,([] if no_ocr else run_ocr(img)),None,('OCR disabled' if no_ocr else 'OCR')
