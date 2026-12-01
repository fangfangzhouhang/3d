from pathlib import Path, PureWindowsPath
import unittest
from xml.etree import ElementTree


PROJECT = Path(__file__).resolve().parents[1]
FIRMWARE = PROJECT / "firmware"
F103 = FIRMWARE / "STM32F103C8T6"
F407 = FIRMWARE / "STM32F407ZGT6"


class FirmwareRepositoryLayoutTests(unittest.TestCase):
    def test_platforms_and_shared_artifacts_have_separate_locations(self):
        for folder in ("pump", "motion", "common"):
            self.assertTrue((F103 / folder).is_dir(), folder)
            self.assertFalse((FIRMWARE / folder).exists(), folder)
        for path in (
            F103 / "common/compat/stage1/common/main.c",
            F407 / "MicroCleaningVision_F407_Stage332A.ioc",
            FIRMWARE / "commissioning/Gate0-8_实物联调进度记录.md",
        ):
            self.assertTrue(path.is_file(), path)
        for name in ("gate5_scope_nozzle_offset.json", "mm_per_px.json", "path_placeholders.json"):
            self.assertTrue((FIRMWARE / "system_config/calibration" / name).is_file(), name)
            self.assertFalse((FIRMWARE / name).exists(), name)

    def test_one_versioned_f407_host_contract(self):
        contracts = list(FIRMWARE.rglob("Host_Integration_Contract*.md"))
        self.assertEqual(
            [FIRMWARE / "protocol/F407/Host_Integration_Contract_v1.0.0-rc2.md"], contracts
        )

    def test_keil_relative_references_survive_platform_relocation(self):
        projects = list(F103.glob("common/keil/*.uvprojx")) + list(F407.glob("MDK-ARM/*.uvprojx"))
        self.assertEqual(3, len(projects))
        for project in projects:
            root = ElementTree.parse(project)
            for entry in root.iter("FilePath"):
                if not entry.text:
                    continue
                name = PureWindowsPath(entry.text.strip())
                if project.parent.name == "keil" and "STM32F1xx_DFP" in name.parts:
                    self.assertIn("\\ARM\\PACK\\Keil\\", str(name), project)
                    continue
                self.assertFalse(name.is_absolute(), name)
                path = project.parent.joinpath(*name.parts)
                self.assertTrue(path.is_file(), path)


if __name__ == "__main__":
    unittest.main()
