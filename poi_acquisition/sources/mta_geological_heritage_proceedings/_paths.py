from pathlib import Path

PROJECT_ROOT = Path(__file__).parents[3]
assert PROJECT_ROOT.is_dir() and PROJECT_ROOT.name == "graduation_project_data"

DATA_DIR = PROJECT_ROOT / "data" / "sources" / "mta_geological_heritage_proceedings"
DATA_DIR.mkdir(parents=True, exist_ok=True)
