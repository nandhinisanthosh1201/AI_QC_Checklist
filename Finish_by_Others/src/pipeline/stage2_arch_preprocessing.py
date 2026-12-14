import os
import json
import pandas as pd
from typing import Dict, Any

from src.models.data_models import VisibleTagsOutput

def convert_schedule_excel_to_json(excel_path: str, output_json_path: str) -> None:
    """
    Converts a human-filled Excel schedule into the structured schedule.json format.
    Assumes each sheet in the Excel file represents a different schedule category 
    (e.g., 'APPLIANCE', 'RESILIENT WALL BASE').
    """
    if not os.path.exists(excel_path):
        raise FileNotFoundError(f"Excel file not found: {excel_path}")
        
    print(f"Converting Schedule Excel to JSON: {excel_path}")
    
    # Read all sheets
    xls = pd.ExcelFile(excel_path)
    schedule_data = {}
    
    for sheet_name in xls.sheet_names:
        df = pd.read_excel(xls, sheet_name=sheet_name)
        # Convert NaN to None for clean JSON serialization
        df = df.where(pd.notnull(df), None)
        
        # Convert dataframe to list of dicts
        items = df.to_dict(orient="records")
        
        # Filter out completely empty rows
        cleaned_items = [item for item in items if any(val is not None for val in item.values())]
        
        schedule_data[sheet_name] = cleaned_items
        
    os.makedirs(os.path.dirname(output_json_path), exist_ok=True)
    with open(output_json_path, 'w') as f:
        json.dump(schedule_data, f, indent=4)
        
    print(f"Schedule JSON saved to {output_json_path}")


def _extract_arch_view_title(arch_pdf_path: str) -> str | None:
    """Extract the architectural view title from the cropped PDF using screen_captions."""
    try:
        import pymupdf as fitz
        from sheet_understanding_v19 import screen_captions

        with fitz.open(arch_pdf_path) as doc:
            if len(doc) != 1:
                return None
            caps, _ = screen_captions(doc[0])
            if not caps:
                return None
            best = max(caps, key=lambda c: c.bbox.y1)
            title = (best.title or "").strip()
            return title or None
    except Exception:
        return None


def extract_visible_tags(arch_pdf_path: str, output_json_path: str) -> None:
    """Write the existing v1 tags contract using positioned PDF text, without an LLM."""
    from src.utils.pdf_text import extract_words
    words, _, method = extract_words(arch_pdf_path)
    view_title = _extract_arch_view_title(arch_pdf_path)
    result = {
        "view_title": view_title,
        "visible_tags": [{"tag": w["text"], "bbox": [round(x) for x in w["bbox"]],
                          "nearby_text": ""} for w in words],
        "extraction_method": method,
    }
    os.makedirs(os.path.dirname(output_json_path), exist_ok=True)
    with open(output_json_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)
