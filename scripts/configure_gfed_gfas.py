#!/usr/bin/env python3
"""Enable prepared GFAS vertical weights in an existing GFED-only run."""

import argparse
import os
from pathlib import Path
import re
import tempfile


OPTION = "GFED_GFAS_PROFILE"
REFERENCE = "GFED_GFAS_REFERENCE"


def configure(hemco, extdata):
    for name in ("FINN", "FINNv25", "QFED2", "BB4MIPS", "GFED4_CLIMATOLOGY"):
        if re.search(rf"^\s*-->\s*{name}\s*:\s*true\b", hemco, re.M | re.I):
            raise ValueError(f"Disable {name} before configuring the GFED-only case")
    for number, name in ((112, "GFAS"), (165, "FINNv25_Inject")):
        if re.search(rf"^\s*{number}\s+{name}\s*:\s*on\b", hemco, re.M | re.I):
            raise ValueError(f"Disable extension {name}; GFAS supplies shape only")
    extension = r"^(\s*111\s+GFED\s*:\s*on\b[^\r\n]*)"
    if len(re.findall(extension, hemco, re.M | re.I)) != 1:
        raise ValueError("Enable one GFED extension 111 before applying this helper")
    for key in ("GFED_vertical_injection_fraction", "GFED_vertical_injection_levels"):
        for value in re.findall(rf"^\s*-->\s*{key}\s*:\s*([^\s#]+)", hemco, re.M):
            if float(value) != 0:
                raise ValueError(f"Set {key} to zero before applying the GFAS profile")
    option = f"    --> {OPTION} : true"
    row = (f"111 {REFERENCE} ./GFAS/$YYYY/$MM/GFAS-smoke-$YYYY$MM$DD.nc "
           "cofire_3d 2003-2100/1-12/1-31/0 RFY xyz kg/m2/s * - 1 1")
    has_option = re.findall(rf"^\s*-->\s*{OPTION}\s*:\s*(\w+)", hemco, re.M)
    has_row = re.findall(rf"^\s*111\s+{REFERENCE}\s[^\r\n]+", hemco, re.M)
    if has_option or has_row:
        if has_option != ["true"] or [entry.strip() for entry in has_row] != [row]:
            raise ValueError("Existing GFED profile setup differs from this helper")
    else:
        hemco = re.sub(extension, lambda m: m[1] + "\n" + option, hemco, flags=re.M | re.I)
        marker = re.compile(r"^111\s+GFED_TEMP\s", re.M)
        if len(marker.findall(hemco)) != 1:
            raise ValueError("Could not identify the GFED emissions block")
        hemco = marker.sub(lambda m: row + "\n" + m[0], hemco)
    if extdata is not None:
        mapping = (f"{REFERENCE} kg/m2/s N Y F%y4-%m2-%d2T00:00:00 none none "
                   "cofire_3d ./GFAS/%y4/%m2/GFAS-smoke-%y4%m2%d2.nc")
        section = re.search(r"^PrimaryExports%%[ \t]*\n(.*?)^%%[ \t]*$", extdata, re.M | re.S)
        if section is None:
            raise ValueError("Cannot locate the GCHP ExtData PrimaryExports table")
        rows = list(re.finditer(rf"^[ \t]*{REFERENCE}\s[^\r\n]+", extdata, re.M))
        if rows:
            if (len(rows) != 1 or rows[0][0].strip() != mapping
                    or not section.start(1) <= rows[0].start() < section.end(1)):
                raise ValueError("Existing ExtData GFED profile mapping differs or is outside PrimaryExports")
        else:
            end = section.end(1)
            extdata = extdata[:end] + mapping + "\n" + extdata[end:]
    return hemco, extdata


def update_file(path, original, content):
    if original == content:
        return
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        handle.write(content)
    try:
        temp.chmod(path.stat().st_mode & 0o777)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    args = parser.parse_args()
    hemco = args.run_dir / "HEMCO_Config.rc"
    extdata = args.run_dir / "ExtData.rc"
    try:
        if hemco.is_symlink() or extdata.is_symlink():
            raise ValueError("Use run-local configuration files")
        if (args.run_dir / "CAP.rc").exists() and not extdata.is_file():
            raise ValueError("GCHP cases require a run-local ExtData.rc")
        if not (args.run_dir / "GFAS").is_dir():
            raise ValueError("Link the prepared GFAS profile root as GFAS in the run directory")
        old_hemco = hemco.read_text()
        old_extdata = extdata.read_text() if extdata.exists() else None
        new_hemco, new_extdata = configure(old_hemco, old_extdata)
        if old_extdata is not None:
            update_file(extdata, old_extdata, new_extdata)
        update_file(hemco, old_hemco, new_hemco)
    except (ValueError, OSError) as exc:
        parser.exit(1, f"{exc}\n")
    print("GFED column amounts with prepared GFAS shape configured")


if __name__ == "__main__":
    main()
