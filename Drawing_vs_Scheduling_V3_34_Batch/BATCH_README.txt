V3.22 batch wrapper (V3.21 validation rules unchanged)
Python 3.10+ recommended. Install: python -m pip install -r requirements.txt
Run from this directory:
python batch_runner.py --input "D:\Input_Projects" --output "D:\Batch_Results"
Recursive PDF discovery; sequential execution; default timeout 1800 seconds per PDF.
Use --timeout 0 to disable timeout, --force to rerun completed jobs, --no-markup to skip annotated PDF.
Run the same command again to resume. Input hash and code hash protect against stale results.
Do not run concurrent batches into the same output folder. Use a dedicated output directory.
Projects/<id>/ contains state.json, terminal_log.txt and a named project subfolder with normal outputs and batch_bubbles.json (reporting evidence, not a separate bubble markup PDF).
Consolidated_Results.xlsx and Consolidated_Report.docx update after each project.
Execution completed does not mean QC passed. Zero detections require extraction review. Section direction and component matching are pending. No audit is supplied automatically.
Report aggregation tested using saved Robinhood results plus a failed-job fixture; full fresh batch not tested.
