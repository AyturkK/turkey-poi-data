import csv
from pathlib import Path
from typing import Any

from poi_acquisition.metadata import DatasetMetadata, read_metadata
from poi_normalization.adapters import BasePOIAdapter
from poi_normalization.models import NormalizedRecord, POIAttributes


def _clean_text(text: str | None) -> str | None:
    if text is None:
        return None
    cleaned_text = str(text).strip()
    return cleaned_text if cleaned_text else None

def _clean_coordinates(latitude: str | None, longitude: str | None) -> tuple[float, float] | tuple[None, None]:
    try:
        lat = float(latitude)
        lon = float(longitude)
        if lat < -90 or lat > 90 or lon < -180 or lon > 180:
            return None, None
        return lat, lon
    except (TypeError, ValueError):
        return None, None

def _mock_solve_address(province: str | None, district: str | None) -> tuple[str | None, str | None]:
    # Use shared logic from package...
    return province, district
    
#TODO: Address normalization should use shared utility functions
class MockHotelsAdapter(BasePOIAdapter):
    def __init__(self, metadata: DatasetMetadata | None = None):
        super().__init__("mock_hotels", metadata)
    
    def normalize_row(self, hotel: dict[str, Any]) -> NormalizedRecord[POIAttributes] | None:
        hotel_id = _clean_text(hotel.get('hotel_id'))
        #TODO: Decide how to handle missing hotel id: Skip, Raise or Generate
        if hotel_id is None:
            return None
        
        name = _clean_text(hotel.get('hotel_name'))
        province = _clean_text(hotel.get('province'))
        district = _clean_text(hotel.get('district'))
        star_rating = _clean_text(hotel.get('star_rating'))
        latitude = _clean_text(hotel.get('latitude'))
        longitude = _clean_text(hotel.get('longitude'))

        latitude, longitude = _clean_coordinates(latitude, longitude)
        province, district = _mock_solve_address(province, district)

        attributes = POIAttributes(
            name=name,
            province=province,
            district=district,
            latitude=latitude,
            longitude=longitude,
            source_attributes={"star_rating": star_rating},
        )
        
        record = self.make_record(
            source_record_id=hotel_id,
            data=attributes,
            raw_row=hotel,
        )   

        return record


class MockHotelsReader:
    def __init__(self, project_root: Path):
        self.data_dir = project_root / "data" / "sources" / "mock_hotels"
        self.file_path = self.data_dir / "generated" / "downloads" / "mock_hotels.csv"
        self.meta_path = self.data_dir / "generated" / "downloads" / "mock_hotels.meta.json"

    def read_hotels(self):
        hotels = []
        
        with open(self.file_path, newline="", encoding="utf-8-sig") as csvfile:
            reader = csv.DictReader(csvfile)
            hotels.extend(reader)
        
        return hotels

class MockHotelsRunner:
    def __init__(self, project_root: Path):
        downloads_dir = project_root / "data" / "sources" / "mock_hotels" / "generated" / "downloads"
        self.metadata_path = downloads_dir / "mock_hotels.meta.json"
        
        self.reader = MockHotelsReader(project_root)
        metadata = read_metadata(self.metadata_path)
        if not metadata:
            raise ValueError(f"Metadata file is empty or invalid: {self.metadata_path}")
        self.adapter = MockHotelsAdapter(metadata=metadata)

    def run(self) -> list[NormalizedRecord[POIAttributes]]:
        hotels = self.reader.read_hotels()
        normalized_hotels = self.adapter.normalize(hotels)
        return normalized_hotels
