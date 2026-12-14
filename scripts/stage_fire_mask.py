#!/usr/bin/env python3
"""Stage masked native fire-emission files for either Classic or GCHP."""

import argparse
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

import numpy as np
from netCDF4 import Dataset


def grid(dataset):
    return np.asarray(dataset["lat"][:]), np.asarray(dataset["lon"][:])


def weights_for(source, mask_path, boundary):
    lat, lon = grid(source)
    if boundary is not None:
        from build_siberian_fire_mask import russian_cells

        normal_lon = (lon + 180) % 360 - 180
        weights = np.ones((len(lat), len(lon)))
        rows = (lat >= 39) & (lat <= 83)
        blocked = russian_cells(boundary, lat[rows], normal_lon) & ((normal_lon % 360) >= 60)
        weights[rows] -= blocked
    else:
        with Dataset(mask_path) as mask:
            if not all(np.array_equal(a, b) for a, b in zip((lat, lon), grid(mask))):
                raise ValueError("Mask and inventory latitude/longitude coordinates must match")
            field = mask["FINN_FIRE_KEEP"]
            if field.dimensions == ("lat", "lon"):
                weights = field[:]
            elif field.dimensions == ("time", "lat", "lon") and field.shape[0] == 1:
                weights = field[0]
            else:
                raise ValueError("FINN_FIRE_KEEP must be a single latitude/longitude slice")
    if (np.ma.getmaskarray(weights).any() or not np.isfinite(weights).all()
            or np.any((weights < 0) | (weights > 1))):
        raise ValueError("Mask must contain finite keep fractions between zero and one")
    return np.asarray(weights)


def stage_file(source, destination, mask_path, boundary, dates, variables):
    shutil.copyfile(source, destination)
    with Dataset(destination, "r+") as dataset:
        weights = weights_for(dataset, mask_path, boundary)
        indices = np.flatnonzero(np.any(weights != 1, axis=1))
        if not len(indices):
            raise ValueError(f"No grid cells selected in {source}")
        rows = slice(indices[0], indices[-1] + 1)
        factors = weights[rows]
        changed = factors != 1
        names = variables or [v.name for v in dataset.variables.values()
                              if v.name.startswith("fire_")
                              and v.dimensions == ("time", "lat", "lon")]
        if not names:
            raise ValueError(f"No FINN emission variable in {source}; use --variable")
        days = np.arange(len(dataset.dimensions["time"]))
        if dates:
            day_values = dataset["date"][:]
            days = days[(dates[0] <= day_values) & (day_values <= dates[1])]
            first, last = (datetime.strptime(str(date), "%Y%m%d") for date in dates)
            expected = [int((first + timedelta(days=i)).strftime("%Y%m%d"))
                        for i in range((last - first).days + 1)]
            if not np.array_equal(day_values[days], expected):
                raise ValueError(f"Requested daily window is incomplete in {source}")
        for name in names:
            field = dataset[name]
            if (field.dimensions != ("time", "lat", "lon") or field.dtype.kind != "f"
                    or "scale_factor" in field.ncattrs() or "add_offset" in field.ncattrs()):
                raise ValueError(f"{source}: {name} must be an unpacked floating time/lat/lon field")
            for day in days:
                original = field[day, rows, :]
                selected = original[changed]
                valid = ~np.ma.getmaskarray(selected)
                if not np.isfinite(selected.data[valid]).all():
                    raise ValueError(f"{source}: nonfinite values in {name} at index {day}")
                original[changed] = selected * factors[changed]
                field[day, rows, :] = original
    return {"source": str(source), "variables": names, "records": int(len(days)),
            "masked_cells": int(np.count_nonzero(weights != 1))}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="New directory for the staged files")
    parser.add_argument("sources", type=Path, nargs="+", help="Native inventory files")
    masks = parser.add_mutually_exclusive_group(required=True)
    masks.add_argument("--mask", type=Path, help="Native-grid FINN_FIRE_KEEP NetCDF file")
    masks.add_argument("--siberia-boundary", type=Path, help="Natural Earth Admin 0 GeoJSON")
    parser.add_argument("--dates", nargs=2, type=int, metavar=("FIRST_YYYYMMDD", "LAST_YYYYMMDD"),
                        help="Inclusive window for files with an integer date coordinate")
    parser.add_argument("--variable", action="append", help="Emission variable, repeat as needed")
    args = parser.parse_args()
    paths = [path.resolve(strict=True) for path in args.sources]
    destination = args.destination.absolute()
    if destination.exists() or destination.is_symlink():
        parser.error("Destination must be a new directory")
    if len({path.name for path in paths}) != len(paths):
        parser.error("Source basenames must be unique")
    if args.dates and args.dates[0] > args.dates[1]:
        parser.error("Date window is reversed")
    mask_source = args.mask or args.siberia_boundary
    with mask_source.open("rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    boundary = json.loads(mask_source.read_text()) if args.siberia_boundary else None
    # Stage in the same filesystem and publish only after all requested files pass.
    with tempfile.TemporaryDirectory(prefix=".fire-mask-", dir=destination.parent) as tmp:
        stage = Path(tmp) / "staged"
        stage.mkdir()
        records = [stage_file(path, stage / path.name, args.mask, boundary,
                              args.dates, args.variable) for path in paths]
        (stage / "fire-mask.json").write_text(json.dumps({
            "mask": str(mask_source.resolve()), "mask_sha256": digest,
            "date_window": args.dates, "files": records,
        }, indent=2) + "\n")
        stage.rename(destination)
    print(f"Staged {len(records)} files in {destination}")


if __name__ == "__main__":
    main()
