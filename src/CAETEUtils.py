import re

def gridcell_id_to_latlon(gridcell_id: str = "gridcell189-236"):
    # # Check valid gridcell id
    # gridcell_id

    # parse gridcell id into Y X
    m = re.fullmatch(r"gridcell(\d+)-(\d+)", gridcell_id)
    if not m:
        raise ValueError(f"Invalid gridcell name: {gridcell_id!r}")
    y, x = int(m.group(1)), int(m.group(2))

    # Convert (y, x) grid indices to (lat, lon) in WGS84."""
    RES = 0.5
    lon = -179.75 + x * RES
    lat = 89.75 - y * RES
    return lat, lon



# TODO ? reverse_coord - Given Y and X indices in the array (360,720//0.5° lon-lat returns the corresponding geographic (WGS84) coordinates (decimal degrees)"""
