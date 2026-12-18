from typing import Any


def clean_coordinates(latitude: Any, longitude: Any) -> tuple[float, float] | tuple[None, None]:
    """ Parse and validate WGS84 coordinates.
        
        Enforces both latitude and longitude to be present and valid.
    """
    
    if isinstance(latitude, bool) or isinstance(longitude, bool):
        return None, None

    try:
        latitude = float(latitude)
        longitude = float(longitude)
    except (TypeError, ValueError):
        return None, None

    if not (-90 <= latitude <= 90) or not (-180 <= longitude <= 180):
        return None, None

    return latitude, longitude
