import importlib.util
from pathlib import Path
import tempfile
import unittest

if importlib.util.find_spec("netCDF4") is None:
    raise unittest.SkipTest("netCDF4 is needed for native fire-mask tests")

from netCDF4 import Dataset
import numpy as np

from stage_fire_mask import stage_file


class StageFireMaskTest(unittest.TestCase):
    def test_preserve_source_and_unselected_records(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, mask, output = (root / name for name in ("source.nc", "mask.nc", "out.nc"))
            with Dataset(source, "w") as dataset:
                dataset.createDimension("time", 2)
                dataset.createDimension("lat", 2)
                dataset.createDimension("lon", 2)
                dataset.createVariable("lat", "f4", ("lat",))[:] = [0, 1]
                dataset.createVariable("lon", "f4", ("lon",))[:] = [20, 21]
                dataset.createVariable("date", "i4", ("time",))[:] = [20190607, 20190608]
                dataset.createVariable("fire_CO", "f4", ("time", "lat", "lon"))[:] = 8
            with Dataset(mask, "w") as dataset:
                dataset.createDimension("lat", 2)
                dataset.createDimension("lon", 2)
                dataset.createVariable("lat", "f4", ("lat",))[:] = [0, 1]
                dataset.createVariable("lon", "f4", ("lon",))[:] = [20, 21]
                dataset.createVariable("FINN_FIRE_KEEP", "f4", ("lat", "lon"))[:] = [
                    [0, .5], [1, 1]]
            record = stage_file(source, output, mask, None, [20190607, 20190607], None)
            self.assertEqual(record["records"], 1)
            with Dataset(output) as dataset:
                np.testing.assert_array_equal(dataset["fire_CO"][0], [[0, 4], [8, 8]])
                np.testing.assert_array_equal(dataset["fire_CO"][1], np.full((2, 2), 8))
            with Dataset(source) as dataset:
                np.testing.assert_array_equal(dataset["fire_CO"][:], np.full((2, 2, 2), 8))
            with self.assertRaisesRegex(ValueError, "incomplete"):
                stage_file(source, output, mask, None, [20190607, 20190609], None)
