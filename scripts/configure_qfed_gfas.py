"""Render QFED column inputs for the shared prepared-GFAS placement kernel."""

from collections import defaultdict
from decimal import Decimal, InvalidOperation
import re


OPTION = "QFED2_GFAS_PROFILE"
REFERENCE = "FINNV25_GFAS_REFERENCE"
PREFIX = "FINNV25_INJECT_"
NATIVE = re.compile(r"^\(\(\(\.not\.QFED2_GFAS_PROFILE\n(.*?)^\)\)\)\.not\.QFED2_GFAS_PROFILE$", re.M | re.S)
PROFILE = re.compile(r"^\(\(\(QFED2_GFAS_PROFILE\n.*?^\)\)\)QFED2_GFAS_PROFILE\n", re.M | re.S)
EXTENSION = re.compile(r"^165[ \t]+FINNv25_Inject[^\n]*\n(?:[ \t]+-->[^\n]*\n)*", re.M)
PRIMARY_EXPORTS = re.compile(r"^PrimaryExports%%[ \t]*\n(.*?)^%%[ \t]*$", re.M | re.S)


def source_columns(hemco):
    """Preserve native input and scale-factor chains while removing placement."""
    blocks = list(NATIVE.finditer(hemco))
    if len(blocks) != 1:
        raise ValueError(f"Expected one native QFED source block guarded by {OPTION}")
    groups = defaultdict(list)
    inherited = None
    include = True
    placements = {"xyL=1:PBL": "311", "xyL=PBL:5500m": "312"}
    try:
        fractions = [Decimal(re.findall(rf"^{idx}[ \t]+\S+[ \t]+(\S+)", hemco, re.M)[0])
                     for idx in placements.values()]
        if any(not x.is_finite() or x < 0 for x in fractions) or sum(fractions) != 1:
            raise ValueError("QFED placement fractions must be nonnegative and sum to one")
    except (IndexError, InvalidOperation) as exc:
        raise ValueError("Invalid native QFED placement factors") from exc

    for line in blocks[0][1].splitlines():
        row = line.split("#", 1)[0].split()
        if not row:
            continue
        if row == ["(((.not.QFED2_BRC_HARMONIZED_SENSITIVITY"]:
            include = False
            continue
        if row == ["))).not.QFED2_BRC_HARMONIZED_SENSITIVITY"]:
            include = True
            continue
        if row[0] in ("(((QFED2_BRC_HARMONIZED_SENSITIVITY", ")))QFED2_BRC_HARMONIZED_SENSITIVITY"):
            continue
        if not include:
            continue
        if len(row) != 12 or row[0] != "0":
            raise ValueError(f"Unexpected QFED source row {line!r}")
        species = row[8]
        if row[2] == "0":
            if row[6] != "xy" or row[9] != "-":
                raise ValueError(f"Unexpected zero QFED row {row[1]}")
            groups[species].append((row, None, []))
            continue
        if row[2] == "-":
            if inherited is None:
                raise ValueError(f"Missing input for inherited QFED row {row[1]}")
            row[2:8] = inherited
        else:
            inherited = row[2:8]
        split = placements.get(row[6])
        factors = row[9].split("/")
        if not row[2].startswith("$ROOT/QFED/") or row[3] != "biomass" or factors.count(split) != 1:
            raise ValueError(f"Unsupported native QFED row {row[1]}")
        groups[species].append((row, split, [factor for factor in factors if factor != split]))

    if "CO" not in groups:
        raise ValueError("QFED source block has no CO row")
    columns = []
    for species, group in groups.items():
        row, split, factors = group[0]
        if len(group) > 2:
            raise ValueError(f"Ambiguous QFED source rows for {species}")
        if len(group) == 2:
            other, other_split, other_factors = group[1]
            if split is None:
                if row[2:] != other[2:]:
                    raise ValueError(f"Different zero QFED rows for {species}")
            elif ({split, other_split} != set(placements.values()) or
                  row[2:6] != other[2:6] or row[7:9] != other[7:9] or
                  row[10:] != other[10:] or factors != other_factors):
                raise ValueError(f"Incompatible QFED placement pair for {species}")
        elif split is not None:
            factors = row[9].split("/")
        row[:2] = ["165", PREFIX + species]
        if split is not None:
            row[5:7] = ["RFY", "xy"]
            row[9] = "/".join(factors) or "-"
        columns.append(row)
    return columns


def render(hemco, extdata):
    columns = source_columns(hemco)
    species = "/".join(row[8] for row in columns)
    options = (
        f"165     FINNv25_Inject          : on   {species}\n"
        "    --> FINNv25_vertical_injection_fraction : 0.0\n"
        "    --> FINNv25_vertical_injection_levels   : 0\n"
        "    --> FINNV25_GFAS_PROFILE : true\n"
        "    --> FINNv25_profile_fallback : surface\n"
    )
    if EXTENSION.search(hemco):
        hemco, count = EXTENSION.subn(lambda _: options, hemco)
        if count != 1:
            raise ValueError("Expected one extension 165 declaration")
    else:
        marker = "### END SECTION EXTENSION SWITCHES ###"
        if hemco.count(marker) != 1:
            raise ValueError("Cannot find the end of HEMCO extension switches")
        hemco = hemco.replace(marker, options + marker)

    # Remove the existing FINN reference before inserting the one for QFED.
    # The FINN inventory itself is disabled by the case configuration.
    hemco = re.sub(rf"^165[ \t]+{REFERENCE}[ \t][^\n]*\n", "", hemco, flags=re.M)
    hemco = PROFILE.sub("", hemco)
    reference = (f"165 {REFERENCE} ./GFAS/$YYYY/$MM/GFAS-smoke-$YYYY$MM$DD.nc "
                 "cofire_3d 2003-2100/1-12/1-31/0 RFY xyz kg/m2/s * - 1 1")
    rows = "\n".join([" ".join(row) for row in columns] + [reference])
    hemco = NATIVE.sub(lambda m: m[0] + f"\n((({OPTION}\n{rows}\n))){OPTION}", hemco)

    if extdata is not None:
        exports = [
            f"{REFERENCE} kg/m2/s N Y F%y4-%m2-%d2T00:00:00 none none "
            "cofire_3d ./GFAS/%y4/%m2/GFAS-smoke-%y4%m2%d2.nc"
        ]
        for row in columns:
            if row[2] == "0":
                continue
            path = row[2].replace("$ROOT", "./HcoDir").replace("$YYYY", "%y4")
            path = path.replace("$MM", "%m2").replace("$DD", "%d2")
            exports.append(f"{row[1]} kg/m2/s N Y F%y4-%m2-%d2T12:00:00 none none biomass {path}")
        extdata = re.sub(rf"^(?:{PREFIX}\w+|{REFERENCE})[ \t][^\n]*\n", "", extdata, flags=re.M)
        section = list(PRIMARY_EXPORTS.finditer(extdata))
        if len(section) != 1:
            raise ValueError("Expected one GCHP ExtData PrimaryExports table")
        start = section[0].start(1)
        extdata = extdata[:start] + "\n".join(exports) + "\n" + extdata[start:]
    return hemco, extdata
