"""Positioned PDF text extraction for v1, with local Tesseract OCR fallback."""
import os
import re
import fitz


def normalize(value):
    return re.sub(r'[^A-Z0-9]+', ' ', str(value).upper()).strip()


def _find_tessdata():
    env_dir = os.environ.get('TESSDATA_PREFIX')
    if env_dir and os.path.isdir(env_dir):
        return env_dir
    for candidate in (
        r'C:\Program Files\Tesseract-OCR\tessdata',
        r'C:\Program Files (x86)\Tesseract-OCR\tessdata',
    ):
        if os.path.isdir(candidate):
            return candidate
    return None


def extract_words(path):
    if not path or not os.path.isfile(path):
        raise FileNotFoundError(f'PDF crop unavailable: {path}')
    with fitz.open(path) as doc:
        if len(doc) != 1:
            raise ValueError(f'Expected a one-page crop: {path}')
        page = doc[0]
        # Preserve block/line reading order; sort=True sorts by unrotated (y0, x0),
        # which scrambles multi-line callouts on rotated sheets and interleaves side-by-side notes.
        words = page.get_text('words', sort=False)
        method = 'pdf_text'
        # A few incidental glyphs do not establish that the crop is readable.
        if sum(len(str(w[4])) for w in words) < 12:
            textpage = page.get_textpage_ocr(
                language='eng', dpi=300, full=True, tessdata=_find_tessdata()
            )
            words = page.get_text('words', textpage=textpage, sort=False)
            method = 'ocr'
        if not words:
            raise ValueError(f'No readable text in PDF crop: {path}')
        # get_text() returns unrotated coordinates. Markup uses a displayed
        # page pixmap, so transform boxes into display coordinates first.
        return [dict(text=str(w[4]),
                     bbox=list(fitz.Rect(w[:4]) * page.rotation_matrix),
                     block=w[5], line=w[6]) for w in words], (page.rect.width, page.rect.height), method


def match_phrase(words, phrase):
    """Match complete normalized words across PDF line breaks; return union bbox."""
    needle = normalize(phrase).split()
    if not needle:
        return None
    tokens = []
    for word in words:
        for token in normalize(word['text']).split():
            tokens.append((token, word['bbox']))
    for i in range(len(tokens) - len(needle) + 1):
        if [t[0] for t in tokens[i:i + len(needle)]] == needle:
            boxes = [t[1] for t in tokens[i:i + len(needle)]]
            return [min(b[0] for b in boxes), min(b[1] for b in boxes),
                    max(b[2] for b in boxes), max(b[3] for b in boxes)]
    return None


def normalized_bbox(box, size):
    w, h = size
    return [max(0, min(1000, round(1000 * v / dim)))
            for v, dim in zip(box, (w, h, w, h))]
