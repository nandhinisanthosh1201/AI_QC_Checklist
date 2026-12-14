# Finish by Others · v1 QC UI

Local browser interface connected to the supplied vector PDF importer and `arch_vs_submittal_v1` rule engine. No LLM is called.

## Windows PowerShell

Open a terminal in this folder, activate your virtual environment, and run:

```powershell
python -m pip install -r requirements.txt
python -m uvicorn ui_server:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000. Install Tesseract OCR with English data for scanned PDFs. Original ARCH and submittal source PDFs are not bundled.

## Use

1. In Project setup, select a registered project or enter its ID and name. Upload an ARCH PDF and schedule Excel for a new project; for later revisions reuse those existing files. Enter the required submittal revision and upload its PDF. Click **Process files**.
2. In Run check, choose the revision, sheet, exact submittal view, v1 rule, and schedule row. Click **Run one selected check**. The backend resolves the ARCH crop within the selected project's active ARCH PDF automatically.
3. Inspect result JSON, submittal PDF and markup in Results & report. Download the CSV report. Record corrections for failed/uncertain checks in Review queue.

Project inputs and artifacts live under `projects/<project ID>/`. The included Workday and DGS schedule directories can be registered by creating those same project IDs in the UI; their existing Excel workbooks will be converted to each project's `schedule.json`. Old root-level imports are not automatically associated with a project: upload the original drawing PDFs in the UI to establish that association. The old CLI remains available.

The UI is intended for one local user and binds to loopback. Upload limit is 250 MB per file. ARCH matching with zero or multiple candidates gives REVIEW_REQUIRED when the rule reaches that gate. The UI does not expose the ARCH crop selector or preview. Human corrections are stored separately from original system results.

Run `python -m unittest discover -s tests -v` to exercise the v1 rule logic and the integrated API workflow.
