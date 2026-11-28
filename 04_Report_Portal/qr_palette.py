"""Expose the shared toolkit palette to standalone QR page and PDF entry points."""

import os
from pathlib import Path
import sys

kit_code = os.environ.get("KIT_CODE") or str(Path(__file__).resolve().parents[1] / "02_Onhire_Report_Kit")
if kit_code not in sys.path:
    sys.path.append(kit_code)

from stock_palette import PRINT_INKS, STOCK_PALETTE_CSS
