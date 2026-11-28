#!/usr/bin/env python3
"""Enable or remove a horizontal emissions mask in a GEOS-Chem FINN/GFAS run."""

import argparse
import os
from pathlib import Path
import re
import stat
import tempfile

from netCDF4 import Dataset, num2date
import numpy as np
import yaml


PRESET = (Path(__file__).resolve().parents[1] /
          "docs/experiments/fire_masks/siberia-2x25.nc")
FACTOR = "FINN_FIRE_REGION_KEEP"
VARIABLE = "FINN_FIRE_KEEP"


def validate_mask(case, mask):
    grid = yaml.safe_load((case / "geoschem_config.yml").read_text())["grid"]
    if (grid["nested_grid_simulation"]["activate"] or
            grid["latitude"]["range"] != [-90., 90.] or
            grid["longitude"]["range"] != [-180., 180.]):
        raise ValueError("This helper requires a global GEOS-Chem grid")
    dlat, dlon = map(float, grid["resolution"].split("x"))
    lat = np.arange(-90. + dlat / 2, 90., dlat)
    if grid["latitude"]["half_size_polar_boxes"]:
        lat = np.r_[[-90. + dlat / 4], np.arange(-90. + dlat, 90., dlat),
                    [90. - dlat / 4]]
    lon = np.arange(-180., 180., dlon)
    if not grid["longitude"]["center_at_180"]:
        lon += dlon / 2
    with Dataset(mask) as ds:
        if not (np.array_equal(ds["lat"][:], lat) and np.array_equal(ds["lon"][:], lon)):
            raise ValueError("Mask coordinates must match the run grid")
        field = ds[VARIABLE]
        if field.dimensions != ("time", "lat", "lon") or field.shape[0] != 1:
            raise ValueError(f"{VARIABLE} must have one time slice and dimensions time, lat, lon")
        time = ds["time"]
        date = num2date(time[0], time.units, getattr(time, "calendar", "standard"))
        if date.strftime("%Y%m%d%H%M%S") != "20190101000000":
            raise ValueError("Static mask time must be 2019-01-01 00:00:00")
        values = field[:]
        if (np.ma.getmaskarray(values).any() or not np.isfinite(values).all() or
                np.any((values < 0) | (values > 1))):
            raise ValueError(f"{VARIABLE} must contain finite weights between zero and one")


def configure(text, mask):
    lines = text.splitlines(keepends=True)
    existing = [i for i, line in enumerate(lines)
                if re.match(rf"^\s*\d+\s+{FACTOR}\s", line)]
    if len(existing) > 1:
        raise ValueError(f"Multiple {FACTOR} scale factors")
    if mask is None and not existing:
        return text, 0
    if mask is not None:
        for pattern in (r"^\s*-->\s*FINNv25\s*:\s*true\b",
                        r"^\s*165\s+FINNv25_Inject\s*:\s*on\b",
                        r"^\s*-->\s*FINNV25_GFAS_PROFILE\s*:\s*true\b"):
            if not re.search(pattern, text, re.M | re.I):
                raise ValueError("Configure the FINNv2.5 extension 165 with GFAS profiles first")

    scales = next(i for i, line in enumerate(lines) if "BEGIN SECTION SCALE FACTORS" in line)
    end = next(i for i, line in enumerate(lines[scales:], scales)
               if "END SECTION SCALE FACTORS" in line)
    used = {int(match[1]) for line in lines[scales:]
            if (match := re.match(r"^\s*(\d+)\s+", line))}
    if existing and not scales < existing[0] < end:
        raise ValueError(f"{FACTOR} must be in the Scale Factors section")
    factor_id = str(int(lines[existing[0]].split()[0]) if existing else max(used, default=0) + 1)

    count = 0
    for i, line in enumerate(lines[:scales]):
        if not re.match(r"^\s*165\s+FINNV25_INJECT_\S+\s", line):
            continue
        row, _, _ = line.partition("#")
        fields = list(re.finditer(r"\S+", row))
        if len(fields) != 12:
            raise ValueError(f"Unexpected FINN emissions row at line {i + 1}")
        scale = fields[9]
        ids = [] if scale[0] == "-" else scale[0].split("/")
        if existing:
            ids = [item for item in ids if item != factor_id]
        if mask is not None:
            ids.append(factor_id)
        updated = line[:scale.start()] + ("/".join(ids) or "-") + line[scale.end():]
        if len(updated.split("#", 1)[0].rstrip()) > 255:
            raise ValueError(f"FINN row at line {i + 1} exceeds HEMCO's 255-character limit")
        lines[i] = updated
        count += 1
    if not count:
        raise ValueError("No extension-165 FINNV25_INJECT rows found")

    if mask is None:
        del lines[existing[0]]
    else:
        if not re.fullmatch(r"[a-zA-Z0-9_./+-]+", str(mask)):
            raise ValueError("The mask path must use HEMCO-safe path characters")
        row = f"{factor_id} {FACTOR} {mask} {VARIABLE} 2019/1/1/0 C xy 1 1\n"
        if len(row.rstrip()) > 255:
            raise ValueError("Mask scale-factor row exceeds HEMCO's 255-character limit")
        if existing:
            lines[existing[0]] = row
        else:
            lines.insert(end, row)
    return "".join(lines), count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path, help="Already configured FINN/GFAS case")
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--mask", type=Path, default=PRESET,
                         help="Custom same-grid NetCDF multiplier (default: Siberia 2x2.5)")
    options.add_argument("--remove", action="store_true", help="Remove the regional multiplier")
    args = parser.parse_args()
    config = args.run_dir / "HEMCO_Config.rc"
    try:
        if config.is_symlink():
            raise ValueError("Use a run-local copy of HEMCO_Config.rc")
        mask = None if args.remove else args.mask.resolve(strict=True)
        if mask is not None:
            validate_mask(args.run_dir, mask)
        text = config.read_text()
        updated, count = configure(text, mask)
        if updated != text:
            with tempfile.NamedTemporaryFile(mode="w", dir=config.parent, delete=False) as handle:
                temp = Path(handle.name)
                handle.write(updated)
            try:
                temp.chmod(stat.S_IMODE(config.stat().st_mode))
                os.replace(temp, config)
            finally:
                temp.unlink(missing_ok=True)
            print(f"Updated {count} FINN emissions rows in {config}")
        else:
            print(f"Already configured as requested: {config}")
    except (OSError, ValueError, KeyError, StopIteration, yaml.YAMLError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
