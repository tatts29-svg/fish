"""The same stock colours for browser, spreadsheet and PDF reports."""
from pathlib import Path
import re


STOCK_PALETTE_CSS = Path(__file__).with_suffix(".css").read_text(encoding="utf-8")
_light_rule = re.search(r"html\[data-theme=light\]\s*\{([^}]+)\}", STOCK_PALETTE_CSS)[1]
PRINT_INKS = dict(re.findall(r"--stock-([a-z]+):\s*(#[0-9a-fA-F]{6})\s*;", _light_rule))
# Printing from a dark screen uses the same ink on white as the exported files.
STOCK_PALETTE_CSS += f"\n@media print {{ :root {{ {_light_rule} }} }}\n"
