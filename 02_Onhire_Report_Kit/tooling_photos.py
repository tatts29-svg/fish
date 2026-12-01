"""Supplement the Dugald River staff catalogue with reviewed product references."""
import base64
import json
from collections import defaultdict
from pathlib import Path


PACK = Path(__file__).with_name("tooling_pictures")


def image_uri(path):
    return "data:image/webp;base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def apply(data):
    groups = data["utilisation"]["variants"]
    registry = json.loads((PACK / "manifest.json").read_text(encoding="utf-8"))
    asset_descriptions = {asset["i"]: asset["dk"] for asset in data.get("assets", ())}
    by_description = defaultdict(set)
    supplemental = {}
    for group in groups:
        key = group["history_key"]
        for asset in group["assets"]:
            description = asset_descriptions.get(asset["id"])
            if description:
                by_description[description].add(key)
        entry = registry.get(key)
        if not entry or group.get("picture_conflict") or group.get("pic") is not None:
            continue
        index = len(data["pics"])
        data["pics"].append(image_uri(PACK / entry["thumbnail"]))
        data.setdefault("detail_pics", {})[str(index)] = image_uri(PACK / entry["detail"])
        data.setdefault("tool_photo_sources", {})[str(index)] = {
            "reference": entry["reference"], "supplier": entry["supplier"], "note": entry["caption"]
        }
        group["pic"] = supplemental[key] = index
        group["picture_reference"] = entry["reference"]

    # The staff drawer can use this only when every asset with that displayed
    # description resolves to one variant. Public QR reports use the job-pack pic.
    for description, keys in by_description.items():
        if len(keys) == 1:
            index = supplemental.get(next(iter(keys)))
            tool = data.get("tools", {}).get(description)
            if index is not None and tool and tool.get("pic") is None:
                tool["staff_pic"] = index
