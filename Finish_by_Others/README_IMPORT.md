# Import PDF views

Install dependencies with `pip install -r requirements.txt`, then run from this folder:

```bash
python import_pdfs.py --arch /path/to/architectural.pdf --submittal /path/to/submittal.pdf
```

Repeat either flag for more PDFs. Crops are saved under `crop/arch_crop/<PDF name>/<sheet>/` or `crop/submittal_crop/<PDF name>/<sheet>/`. Each submittal sheet gets `meta_data_json/<PDF name>/<sheet>/<sheet>.json`. The JSON `source_file` points to the crop relative to this project folder.

The SHA-256 manifest at `crop/.import_manifest.json` skips an already imported PDF even if renamed. Architectural and submittal imports are tracked separately. A failed import is not recorded as complete.

The view detector uses native PDF text. Scanned pages without a text layer need OCR before importing. Its crop bounds are proposals; inspect image boundaries before relying on them for QC.

Run the existing validation pipeline with `python src/main.py` to load all submittal sheet JSON files, or pass a specific JSON path.
