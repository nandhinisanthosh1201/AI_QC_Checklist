# CAD QC: vector PDF / v1 only

This package runs only `arch_vs_submittal_v1`. It contains no LLM client and needs no API key. It does not include the original drawing PDFs, previous PNG crops, or old metadata. Reimport the original architectural and submittal PDFs to create vector PDF crops and matching metadata. A PDF made by converting a PNG does not restore vector text.

## Install and run

Python 3.11+; install Tesseract OCR and its English language data for the fallback. Install Python packages with `pip install -r requirements.txt`.

```bash
python import_pdfs.py --arch /path/to/architectural.pdf --submittal /path/to/submittal.pdf
python src/main.py
```

To run one metadata file, use `python src/main.py 'meta_data_json/<PDF name>/<sheet>/<sheet>.json'`. To use a different schedule workbook, provide its path as another argument; otherwise the included `schedule.json` is used. The bundled schedule includes five kitchen equipment entries. Display and sanitary rules need matching schedule rows to execute.

The importer writes `source_file` pointing to the cropped vector PDF. It still creates a sheet overlay image for import inspection, but does not save view PNG crops. Markup is rendered from PDF only for FAIL and REVIEW_REQUIRED. Output JSON remains in the existing structure.

Native PDF text is extracted first; local Tesseract OCR runs if a crop has fewer than 12 text characters. This fallback is for image-only crops. If extraction fails, the result is REVIEW_REQUIRED. A partial or misread extraction can still cause a wrong QC classification, so check the results against known drawing examples before production use. The existing logic searches the whole submittal view for any rule note; it does not add a tag-proximity gate.

`python -m unittest discover -s tests -v` runs offline decision-matrix and text-matching checks.

## Updating an earlier PDF-crop import

Re-run the same `python import_pdfs.py --arch ... --submittal ...` command. The importer recognizes earlier crop formats and rebuilds the PDF crops and metadata. The view PDF exporter converts detected display rectangles to unrotated PDF cropbox coordinates, including rotated sheets. Then run `python src/main.py` again.
