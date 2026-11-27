from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
STATE_DIR = DATA_DIR / "state"
LOG_DIR = DATA_DIR / "logs"
PBF_PATH = RAW_DIR / "turkey-latest.osm.pbf"
POI_PATH = PROCESSED_DIR / "poi.csv"
POI_GEOMETRY_PATH = PROCESSED_DIR / "poi_geometry.geojsonl.gz"
MANIFEST_PATH = DATA_DIR / "manifest.json"
SOURCE_REGISTRY_PATH = DATA_DIR / "source_registry.json"
PROGRESS_PATH = STATE_DIR / "progress.json"
JOB_PATH = STATE_DIR / "job.json"
