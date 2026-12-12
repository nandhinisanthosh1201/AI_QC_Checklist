import os
import cv2
import numpy as np


def load_pages(path, dpi=200):
    """Return a list of BGR images (one per page). Supports raster images and PDF."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        import fitz  # pymupdf (free)
        pages = []
        with fitz.open(path) as doc:
            for p in doc:
                pix = p.get_pixmap(dpi=dpi)
                arr = np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.w, pix.n)
                pages.append(cv2.cvtColor(arr, cv2.COLOR_RGB2BGR if pix.n == 3 else cv2.COLOR_RGBA2BGR))
        return pages
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None:
        raise FileNotFoundError(path)
    return [img]
