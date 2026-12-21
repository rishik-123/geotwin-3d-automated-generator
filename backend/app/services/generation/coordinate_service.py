"""Coordinate normalization and local metric spatial alignment for 3D generation."""

from typing import Tuple

from pydantic import BaseModel
from pyproj import CRS, Transformer
from shapely.geometry.base import BaseGeometry
from shapely.ops import transform

from app.services.providers.aoi import select_utm_crs


class LocalCoordinateFrame(BaseModel):
    """Defines the shared local metric coordinate frame (Y-up, meters) for a 3D scene."""

    source_crs: str = "EPSG:4326"
    projected_crs: str
    origin_lon: float
    origin_lat: float
    origin_easting_m: float
    origin_northing_m: float
    min_x_m: float
    max_x_m: float
    min_z_m: float
    max_z_m: float
    width_m: float
    depth_m: float


class CoordinateService:
    """Transforms EPSG:4326 geometries into a shared local metric Y-up 3D coordinate system."""

    def __init__(self, aoi_bbox: list[float], projected_crs: str | None = None) -> None:
        if len(aoi_bbox) != 4:
            raise ValueError("aoi_bbox must contain [minLon, minLat, maxLon, maxLat].")
        min_lon, min_lat, max_lon, max_lat = aoi_bbox
        if not (-180.0 <= min_lon < max_lon <= 180.0) or not (-90.0 <= min_lat < max_lat <= 90.0):
            raise ValueError(f"Invalid EPSG:4326 bounding box: {aoi_bbox}")

        origin_lon = (min_lon + max_lon) / 2.0
        origin_lat = (min_lat + max_lat) / 2.0
        utm_crs = projected_crs or select_utm_crs(origin_lon, origin_lat)

        self._transformer = Transformer.from_crs(
            CRS.from_epsg(4326),
            CRS.from_string(utm_crs),
            always_xy=True,
        )
        origin_easting, origin_northing = self._transformer.transform(origin_lon, origin_lat)
        min_e, min_n = self._transformer.transform(min_lon, min_lat)
        max_e, max_n = self._transformer.transform(max_lon, max_lat)

        min_x = round(min_e - origin_easting, 4)
        max_x = round(max_e - origin_easting, 4)
        min_z = round(-(max_n - origin_northing), 4)
        max_z = round(-(min_n - origin_northing), 4)

        self.frame = LocalCoordinateFrame(
            source_crs="EPSG:4326",
            projected_crs=utm_crs,
            origin_lon=round(origin_lon, 6),
            origin_lat=round(origin_lat, 6),
            origin_easting_m=round(origin_easting, 3),
            origin_northing_m=round(origin_northing, 3),
            min_x_m=min_x,
            max_x_m=max_x,
            min_z_m=min_z,
            max_z_m=max_z,
            width_m=round(max_x - min_x, 3),
            depth_m=round(max_z - min_z, 3),
        )

    def lonlat_to_local_xz(self, lon: float, lat: float) -> Tuple[float, float]:
        """Convert (lon, lat) in EPSG:4326 to local metric (x, z) in meters."""
        easting, northing = self._transformer.transform(lon, lat)
        x = easting - self.frame.origin_easting_m
        z = -(northing - self.frame.origin_northing_m)
        return x, z

    def to_local_2d(self, geom: BaseGeometry) -> BaseGeometry:
        """Transform a Shapely geometry from EPSG:4326 into local metric 2D coordinates."""
        def _fn(xs, ys, zs=None):
            es, ns = self._transformer.transform(xs, ys)
            if isinstance(es, (list, tuple)):
                lx = [e - self.frame.origin_easting_m for e in es]
                ly = [n - self.frame.origin_northing_m for n in ns]
                return (lx, ly) if zs is None else (lx, ly, zs)
            lx = es - self.frame.origin_easting_m
            ly = ns - self.frame.origin_northing_m
            return (lx, ly) if zs is None else (lx, ly, zs)

        return transform(_fn, geom)
