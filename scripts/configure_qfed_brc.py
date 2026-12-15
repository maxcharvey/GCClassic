#!/usr/bin/env python3
"""Select QFED2 and its BrC proxy sources in a fullchem run directory."""

import argparse
from pathlib import Path
import re

from configure_gfed_gfas import update_file
from configure_qfed_gfas import OPTION, render
from prepare_qfed_smoke import replace_setting


QFED_SPECIES = ("FOCPI", "FOCPO", "FSOAP", "DBRCPOA", "NPBRCPOA", "PBRCPOA")


def configure(run_dir: Path, gfas_profile: bool = False) -> None:
    hemco_path = run_dir / "HEMCO_Config.rc"
    yaml_path = run_dir / "geoschem_config.yml"
    gchp = (run_dir / "GCHP.rc").exists() or (run_dir / "CAP.rc").exists()
    extdata_path = run_dir / "ExtData.rc"
    paths = (hemco_path, yaml_path, extdata_path) if gchp else (hemco_path, yaml_path)
    if any(path.is_symlink() for path in paths):
        raise ValueError("Use run-local configuration files")
    original = hemco_path.read_text()
    original_yaml = yaml_path.read_text()
    hemco, yaml = original, original_yaml
    extdata = extdata_path.read_text() if gchp else None
    if gfas_profile and not (run_dir / "GFAS").is_dir():
        raise ValueError("Link the prepared GFAS profile root as GFAS in the run directory")

    sources = {f"QFED_{species}_BRC_HS_{layer}"
               for species in QFED_SPECIES for layer in ("PBL", "FT")}
    mappings = re.findall(r"^0[ \t]+(QFED_\w+_BRC_HS_\w+)[ \t]", hemco, re.M)
    if len(mappings) != len(sources) or set(mappings) != sources:
        raise ValueError("HEMCO_Config.rc needs the complete QFED BrC source mapping")
    if extdata is not None:
        for source in sorted(sources):
            if len(re.findall(rf"^{source}[ \t]", extdata, re.M)) != 1:
                raise ValueError(f"ExtData.rc must export {source} exactly once")

    for name in ("QFED2", "QFED2_BRC_HARMONIZED_SENSITIVITY"):
        hemco = replace_setting(hemco, name, True)
    if gfas_profile or re.search(rf"^[ \t]*-->[ \t]*{OPTION}[ \t]*:", hemco, re.M):
        hemco = replace_setting(hemco, OPTION, gfas_profile)
    for name in ("GFED4_CLIMATOLOGY", "FINNv25", "BB4MIPS"):
        hemco = replace_setting(hemco, name, False)
    for name in ("FINNV25_BRC_HARMONIZED_SENSITIVITY", "GFAS_BRC_HARMONIZED_SENSITIVITY"):
        if re.search(rf"^[ \t]*-->[ \t]*{name}[ \t]*:", hemco, re.M):
            hemco = replace_setting(hemco, name, False)

    for number, name in ((111, "GFED"), (112, "GFAS"), (165, "FINNv25_Inject")):
        pattern = rf"^([ \t]*{number}[ \t]+{name}[ \t]*:[ \t]*)\S+"
        hemco, count = re.subn(pattern, r"\g<1>off", hemco, flags=re.M)
        if count != 1 and (number != 165 or count != 0):
            raise ValueError(f"Expected one {name} extension switch, found {count}")

    yaml, count = re.subn(r"^([ \t]*brown_carbon:[ \t]*)(?:true|false)\b",
                          r"\g<1>true", yaml, flags=re.M | re.I)
    if count != 1:
        raise ValueError("Expected exactly one brown_carbon switch")

    if gfas_profile:
        hemco, exports = render(hemco, extdata)
        if extdata is not None:
            update_file(extdata_path, extdata, exports)
    update_file(hemco_path, original, hemco)
    update_file(yaml_path, original_yaml, yaml)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--gfas-profile", action="store_true",
                        help="Use prepared GFAS vertical weights and surface fallback")
    args = parser.parse_args()
    try:
        configure(args.run_dir, args.gfas_profile)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
