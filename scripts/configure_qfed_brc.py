#!/usr/bin/env python3
"""Select native QFED2 and its BrC proxy sources in a fullchem run directory."""

import argparse
from pathlib import Path
import re

from prepare_qfed_smoke import replace_setting


QFED_SPECIES = ("FOCPI", "FOCPO", "FSOAP", "DBRCPOA", "NPBRCPOA", "PBRCPOA")


def configure(run_dir: Path) -> None:
    hemco_path = run_dir / "HEMCO_Config.rc"
    yaml_path = run_dir / "geoschem_config.yml"
    hemco = hemco_path.read_text()
    yaml = yaml_path.read_text()

    sources = {f"QFED_{species}_BRC_HS_{layer}"
               for species in QFED_SPECIES for layer in ("PBL", "FT")}
    mappings = re.findall(r"^0[ \t]+(QFED_\w+_BRC_HS_\w+)[ \t]", hemco, re.M)
    if len(mappings) != len(sources) or set(mappings) != sources:
        raise ValueError("HEMCO_Config.rc needs the complete QFED BrC source mapping")
    if (run_dir / "GCHP.rc").exists():
        extdata = (run_dir / "ExtData.rc").read_text()
        for source in sorted(sources):
            if len(re.findall(rf"^{source}[ \t]", extdata, re.M)) != 1:
                raise ValueError(f"ExtData.rc must export {source} exactly once")

    for name in ("QFED2", "QFED2_BRC_HARMONIZED_SENSITIVITY"):
        hemco = replace_setting(hemco, name, True)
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

    hemco_path.write_text(hemco)
    yaml_path.write_text(yaml)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    args = parser.parse_args()
    try:
        configure(args.run_dir)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
