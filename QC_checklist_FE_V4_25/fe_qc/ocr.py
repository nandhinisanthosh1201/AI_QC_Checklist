"""Text detection with RapidOCR (free PaddleOCR ONNX models)."""
from dataclasses import dataclass
import cv2

_engine = None


@dataclass
class Text:
    text: str
    conf: float
    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def cx(self):
        return (self.x0 + self.x1) / 2

    @property
    def cy(self):
        return (self.y0 + self.y1) / 2

    def as_dict(self):
        return {"text": self.text, "conf": round(self.conf, 3),
                "bbox": [round(self.x0), round(self.y0), round(self.x1), round(self.y1)]}


def run_ocr(img, upscale=None, min_conf=0.5):
    """Run OCR. Small drawings are upscaled so tiny CAD text is readable."""
    global _engine
    if _engine is None:
        from rapidocr import RapidOCR
        _engine = RapidOCR()
    h, w = img.shape[:2]
    s = upscale or (3 if max(h, w) < 2000 else 1)
    big = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC) if s != 1 else img
    res = _engine(big)
    out = []
    if res.boxes is None:
        return out
    for box, txt, conf in zip(res.boxes, res.txts, res.scores):
        if conf < min_conf:
            continue
        xs = [p[0] / s for p in box]
        ys = [p[1] / s for p in box]
        out.append(Text(txt.strip(), float(conf), min(xs), min(ys), max(xs), max(ys)))
    return out
