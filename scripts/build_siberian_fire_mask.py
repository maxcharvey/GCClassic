#!/usr/bin/env python3
"""Build and audit the 2 x 2.5 degree Siberian FINN fire shutoff preset."""

import argparse
import hashlib
import json
from pathlib import Path

from matplotlib.path import Path as Polygon
from netCDF4 import Dataset
import numpy as np


def russian_cells(countries, lat, lon):
    feature, = (feature for feature in countries["features"]
                if feature["properties"]["ADM0_A3"] == "RUS")
    geometry = feature["geometry"]
    assert geometry["type"] == "MultiPolygon"
    x, y = np.meshgrid(lon, lat)
    points = np.column_stack((x.ravel(), y.ravel()))
    inside = np.zeros(len(points), dtype=bool)
    for outer, *holes in geometry["coordinates"]:
        vertices = np.asarray(outer)
        low, high = vertices.min(axis=0), vertices.max(axis=0)
        indices = np.flatnonzero(((points >= low) & (points <= high)).all(axis=1))
        local = points[indices]
        within = Polygon(outer).contains_points(local)
        for hole in holes:
            within &= ~Polygon(hole).contains_points(local)
        inside[indices] |= within
    return inside.reshape(x.shape)


def coverage(source, countries, keep, model_lat, model_lon):
    with Dataset(source) as ds:
        selection = np.flatnonzero(ds["lat"][:] >= 39)
        lat = np.asarray(ds["lat"][selection], dtype=float)
        lon = np.asarray(ds["lon"][:], dtype=float)
        date = ds["date"][:]
        days = np.flatnonzero((date >= 20190601) & (date < 20191001))
        if len(days) != 122:
            raise ValueError(f"{source} does not contain 122 JJAS days")
        field, = (var for var in ds.variables.values()
                  if var.dimensions == ("time", "lat", "lon"))
        seasonal = np.zeros((len(lat), len(lon)))
        for day in days:
            values = field[day, selection, :]
            if np.ma.getmaskarray(values).any() or not np.isfinite(values).all():
                raise ValueError(f"Missing or nonfinite data in {source} at {date[day]}")
            seasonal += values

    # Weight the native flux by spherical cell area and the fraction of its
    # footprint overlapping each masked model cell. Wrap the dateline.
    south, north = np.deg2rad(np.clip([lat - .05, lat + .05], -90, 90))
    area = (np.sin(north) - np.sin(south))[:, None]
    russian = russian_cells(countries, lat, lon)
    lat_edges = np.r_[[-90.0], (model_lat[:-1] + model_lat[1:]) / 2, [90.0]]
    # The half-size polar cells have edges at +/-89 degrees.
    lat_edges[1], lat_edges[-2] = -89, 89
    removed = np.zeros_like(seasonal)
    for dlat in (-.05, .05):
        j = np.searchsorted(lat_edges, lat + dlat, side="right") - 1
        j = np.clip(j, 0, len(model_lat) - 1)
        edge = lat_edges[j + (dlat < 0)]
        overlap = (np.sin(np.minimum(north, np.deg2rad(edge))) -
                   np.sin(south)) if dlat < 0 else (
                       np.sin(north) - np.sin(np.maximum(south, np.deg2rad(edge))))
        for dlon in (-.05, .05):
            relative = lon - model_lon[0]
            index = np.floor((relative + dlon + 1.25) / 2.5)
            boundary = index * 2.5 + (1.25 if dlon < 0 else -1.25)
            width = (np.minimum(relative + .05, boundary) - (relative - .05)
                     if dlon < 0 else relative + .05 - np.maximum(relative - .05, boundary))
            removed += overlap[:, None] * (width / .1)[None, :] * (
                1 - keep[j[:, None], index.astype(int)[None, :] % len(model_lon)])
        # A native cell spanning only one model latitude must be counted once.
        if dlat < 0:
            j_south = j
            single_lon = (np.floor((lon - model_lon[0] - .05 + 1.25) / 2.5) ==
                          np.floor((lon - model_lon[0] + .05 + 1.25) / 2.5))
        else:
            removed[j == j_south, :] /= 2
    removed[:, single_lon] /= 2
    weighted = seasonal * area
    weighted_removed = seasonal * removed
    return {
        "source": str(source),
        "percent_russian_flux_removed": float(
            100 * weighted_removed[russian].sum() / weighted[russian].sum()),
        "percent_removed_flux_outside_russia": float(
            100 * weighted_removed[~russian].sum() / weighted_removed.sum()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("countries", type=Path)
    parser.add_argument("grid_reference", type=Path, help="2x2.5 global restart or diagnostics")
    parser.add_argument("output", type=Path)
    parser.add_argument("finn_sources", nargs="+", type=Path, help="2019 daily native FINN files")
    args = parser.parse_args()
    polygon_bytes = args.countries.read_bytes()
    countries = json.loads(polygon_bytes)
    with Dataset(args.grid_reference) as ds:
        lat = np.asarray(ds["lat"][:], dtype=float)
        lon = np.asarray(ds["lon"][:], dtype=float)
    np.testing.assert_array_equal(lat, np.r_[[-89.5], np.arange(-88., 90., 2.), [89.5]])
    np.testing.assert_array_equal(lon, np.arange(-180., 180., 2.5))
    keep = (~(russian_cells(countries, lat, lon) & ((lon % 360) >= 60))).astype(np.int8)
    audit = {
        "boundary_sha256": hashlib.sha256(polygon_bytes).hexdigest(),
        "grid": "global 2.0x2.5, centered at 180, half-size polar cells",
        "rule": "Russian cell centers from 60 E eastward across the dateline",
        "zero_cells": int((keep == 0).sum()),
        "JJAS_2019": [coverage(source, countries, keep, lat, lon)
                      for source in args.finn_sources],
    }
    if any(result["percent_russian_flux_removed"] <= 50 for result in audit["JJAS_2019"]):
        raise ValueError(f"Preset misses the Russian majority threshold: {audit}")
    with Dataset(args.output, "w", format="NETCDF3_CLASSIC", clobber=False) as ds:
        ds.title = "FINNv2.5 Siberian fire keep multiplier"
        ds.boundary_sha256 = audit["boundary_sha256"]
        ds.rule = audit["rule"]
        for name, coords, units in (("lat", lat, "degrees_north"), ("lon", lon, "degrees_east")):
            ds.createDimension(name, len(coords))
            var = ds.createVariable(name, "f8", (name,))
            var.units = units
            var[:] = coords
        ds.createDimension("time", 1)
        time = ds.createVariable("time", "f8", ("time",))
        time.units = "days since 2019-01-01 00:00:00"
        time.calendar = "standard"
        time[:] = 0
        factor = ds.createVariable("FINN_FIRE_KEEP", "f4", ("time", "lat", "lon"))
        factor.units = "1"
        factor[0] = keep
    print(json.dumps(audit, indent=2))


if __name__ == "__main__":
    main()
