from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import sys
import main
from bubble_qc import check_bubbles
from bubble_terminal import report_bubbles
from test_v314 import d

def capture():
    stream=StringIO()
    with redirect_stdout(stream): counts=report_bubbles(check_bubbles(d))
    return counts,stream.getvalue()
counts,text=capture();assert counts['FAIL']==3 and counts['PASS']==1 and counts['REVIEW_REQUIRED']==0
assert 'TARGET_SHEET_NOT_FOUND' in text and 'TARGET_VIEW_NOT_FOUND' in text and 'REVIEW REQUIRED: 0' in text
assert 'SECTION_DIRECTION_UNVERIFIED' not in text
with TemporaryDirectory() as td:
    root=Path(td);source=root/'input.pdf';source.touch();out=root/'out';out.mkdir()
    def dump(p,data): p.write_text('{}')
    def annotate(src,dest,data): dest.touch()
    with patch.object(main,'run',return_value=d),patch.object(main,'validate',return_value={'method':'test','summary':{},'findings':[]}),patch.object(main,'dump',side_effect=dump),patch.object(main,'annotate',side_effect=annotate),patch.object(main,'output_root',return_value=out),patch.object(sys,'argv',['main.py',str(source),'--out-dir',str(out)]),redirect_stdout(StringIO()):main.main()
    assert {p.name for p in out.iterdir()}=={'result.json','qc_validation.json','qc_annotated.pdf'}
print('PASS: terminal strict failures and three standard output files')
