from pathlib import Path
import tempfile, json
from app.history.checkpoints import CheckpointHistory

def test_checkpoint_history_lists_items():
    with tempfile.TemporaryDirectory() as td:
        root=Path(td); cpdir=root/'.fabrica'/'checkpoints'; cpdir.mkdir(parents=True)
        data={'timestamp':'20260101-120000','reason':'test','project':'demo','files':[{'path':'a.py','size':1}]}
        (cpdir/'20260101-120000-test.json').write_text(json.dumps(data),encoding='utf-8')
        items=CheckpointHistory(root).list()
        assert len(items)==1 and items[0].reason=='test' and items[0].file_count==1
