from pathlib import Path
import tempfile
import unittest

from scopedesk.core import FIELDS, Workspace, body_metadata


class Integrity(unittest.TestCase):
    def test_body_comparison(self):
        key = b"workspace-one"
        a = body_metadata({"content":{"text":"hello"}},key)
        b = body_metadata({"content":{"encoding":"base64","text":"aGVsbG8="}},key)
        self.assertEqual(a,b)
        self.assertEqual(a[0],5)
        self.assertNotEqual(a,body_metadata({"content":{"text":"hello"}},b"other"))
        self.assertEqual(body_metadata({},key),(None,None))

    def test_stale_review(self):
        with tempfile.TemporaryDirectory() as folder:
            w = Workspace(Path(folder))
            try:
                data = {k:"" for k in FIELDS}
                data["title"]="Original"
                item = w.save(data,[])
                snapshot = w.report(item)
                data["title"]="Revised"
                w.save(data,[],item,snapshot)
                with self.assertRaisesRegex(ValueError,"changed"):
                    w.review(item,"Candidate","reviewer",True,snapshot)
                with self.assertRaisesRegex(ValueError,"changed"):
                    w.save(data,[],item,snapshot)
            finally:
                w.db.close()

