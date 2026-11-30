import base64
import hashlib
import json
import os
import unittest
import zlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import inspection_workbook_evidence as evidence


class PrivateSourceTests(unittest.TestCase):
    def test_service_configuration_and_checksum(self):
        raw = json.dumps({"assets": {}, "mmg_asset_ids": ["rental:example"], "stock_lines": {}}).encode()
        payload = base64.b64encode(zlib.compress(raw)).decode()
        bundle = hashlib.sha256(raw).hexdigest() + "." + payload
        with patch.dict(os.environ, {"MMG_NOVEMBER_REGISTER_DATA": bundle}, clear=True):
            self.assertEqual(evidence.source()["mmg_asset_ids"], {"rental:example"})
            os.environ["MMG_NOVEMBER_REGISTER_DATA"] = "invalid." + payload
            with self.assertRaises(OSError):
                evidence.source()

    def test_no_private_file_required_for_existing_registers(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(evidence.source()["assets"])
            with TemporaryDirectory() as folder:
                path = Path(folder) / "register.json"
                path.write_text('{"assets": {}, "stock_lines": {}, "mmg_asset_ids": ["example"]}')
                os.environ["MMG_REGISTER_WORKBOOK_FILE"] = str(path)
                self.assertEqual(evidence.source()["mmg_asset_ids"], {"example"})
