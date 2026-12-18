import csv
from pathlib import Path
from typing import Any

from poi_acquisition.metadata import DatasetMetadata, read_metadata
from poi_normalization.adapters import BasePOIAdapter
from poi_normalization.canonicalization import clean_coordinates, clean_text
from poi_normalization.models import NormalizedRecord, POIAttributes


def _mock_solve_address(province: str | None, district: str | None) -> tuple[str | None, str | None]:
    # Use shared logic from package...
    return province, district
    
#TODO: Address normalization should use shared utility functions
class MockHotelsAdapter(BasePOIAdapter):
    def __init__(self, metadata: DatasetMetadata | None = None):
        super().__init__("mock_hotels", metadata)
    
    def normalize_row(self, hotel: dict[str, Any]) -> NormalizedRecord[POIAttributes] | None:
        hotel_id = clean_text(hotel.get('hotel_id'))
        #TODO: Decide how to handle missing hotel id: Skip, Raise or Generate
        if hotel_id is None:
            return None
        
        name = clean_text(hotel.get('hotel_name'))
        province = clean_text(hotel.get('province'))
        district = clean_text(hotel.get('district'))
        star_rating = clean_text(hotel.get('star_rating'))

        latitude, longitude = clean_coordinates(hotel.get("latitude"), hotel.get("longitude"))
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
