"""Small spherical-geometry helpers (miles, WGS84 degrees)."""

from math import asin, cos, radians, sin, sqrt

EARTH_RADIUS_MILES = 3958.8


def haversine_miles(lat1, lon1, lat2, lon2):
    p1, p2 = radians(lat1), radians(lat2)
    dlat, dlon = p2 - p1, radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(p1) * cos(p2) * sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * asin(min(1.0, sqrt(a)))


def sample_polyline(coords, spacing_miles=1.0):
    """Walk a [lon, lat] polyline and keep a vertex roughly every `spacing_miles`.

    Long straight segments (OSRM leaves rural interstates with vertices miles apart) are
    interpolated, so no stretch of road is more than ~`spacing_miles` from a sample.
    Returns [(lat, lon, mile_marker)], always including the first and last vertex.
    """
    if not coords:
        return []
    lon0, lat0 = coords[0]
    samples = [(lat0, lon0, 0.0)]
    travelled = since_last = 0.0
    prev_lat, prev_lon = lat0, lon0
    for lon, lat in coords[1:]:
        step = haversine_miles(prev_lat, prev_lon, lat, lon)
        if step > spacing_miles:
            pieces = int(step // spacing_miles)
            for k in range(1, pieces + 1):
                f = k * spacing_miles / step
                if f < 1:
                    samples.append((prev_lat + f * (lat - prev_lat), prev_lon + f * (lon - prev_lon),
                                    travelled + f * step))
            since_last = step - pieces * spacing_miles
        else:
            since_last += step
        travelled += step
        if since_last >= spacing_miles:
            samples.append((lat, lon, travelled))
            since_last = 0.0
        prev_lat, prev_lon = lat, lon
    if samples[-1][2] != travelled:
        samples.append((prev_lat, prev_lon, travelled))
    return samples
