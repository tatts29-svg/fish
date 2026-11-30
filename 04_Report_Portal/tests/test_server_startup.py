"""Exercise the import path the Railway container uses to launch the report server."""
import os
from pathlib import Path
import subprocess
import sys
import unittest


class ServerStartup(unittest.TestCase):
    def test_portal_starts_without_a_preconfigured_report_kit_path(self):
        portal = Path(__file__).resolve().parents[1]
        kit = portal.parent / "02_Onhire_Report_Kit"
        env = os.environ.copy()
        env.pop("KIT_CODE", None)
        env["PYTHONPATH"] = os.pathsep.join(
            entry for entry in env.get("PYTHONPATH", "").split(os.pathsep)
            if entry and Path(entry).resolve() != kit
        )
        subprocess.run([sys.executable, "-c", "import server; import inspection_catalog"],
                       cwd=portal, env=env, check=True)
