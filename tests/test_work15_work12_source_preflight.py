"""Work12 historical model sources must match the immutable training manifest."""
import hashlib,json,tempfile,unittest
from pathlib import Path
from scripts.work15_work12_source_preflight import audit,NEEDED

class HistoricalSourcePreflightTests(unittest.TestCase):
    def test_verified_files_and_corruption(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);m=root/'docs/competition2026/work12'
            m.mkdir(parents=True)
            items=[]
            for name in NEEDED:
                data=name.encode()
                f=root/name;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(data)
                items.append({'path':name,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()})
            (m/'data_manifest.json').write_text(json.dumps({'files':items}))
            result=audit(root)
            self.assertEqual(result['status'],'SOURCE_READY')
            self.assertFalse(result['retraining_started'])
            self.assertFalse(result['execution_permitted'])
            (root/NEEDED[0]).write_bytes(b'corrupted')
            result=audit(root)
            self.assertEqual(result['status'],'SOURCE_FILES_NOT_LOCATED')
            self.assertFalse(result['files'][0]['verified'])
if __name__=='__main__':unittest.main()
