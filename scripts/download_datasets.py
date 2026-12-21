"""Download the selected public Kaggle datasets into category folders."""
import json,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
manifest=json.loads((ROOT/"data"/"dataset_manifest.json").read_text(encoding="utf-8"))
failed=[]
for category,config in manifest.items():
    slug=config.get("kaggle")
    if not slug: print(f"SKIP {category}: no dataset configured"); continue
    target=ROOT/"data"/"raw"/category; target.mkdir(parents=True,exist_ok=True)
    print(f"Downloading {category}: {slug}")
    result=subprocess.run(["kaggle","datasets","download","-d",slug,"--unzip","-p",str(target)],check=False)
    if result.returncode: failed.append(category)
if failed:
    print("Download failed for:",", ".join(failed),"; configure Kaggle CLI credentials and retry.")
    sys.exit(1)
