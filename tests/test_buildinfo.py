"""Tests for the read-only build inspector (``kalaga.buildinfo``).

Everything here is synthetic: headers are built in memory or in a temporary
folder, so no game file, executable dump or save is needed or produced.
"""

from __future__ import annotations

import contextlib
import io
import json
import struct
import tempfile
import unittest
from pathlib import Path

from kalaga import buildinfo, cli

GAME_CONFIG = """\ufeff<?xml version="1.0" encoding="utf-8"?>
<Game configVersion="1">
  <TitleId>7952987A</TitleId>
  <StoreId>9NL3WWNZLZZN</StoreId>
  <Identity Name="RockstarGamesInc.28872443D20A7" Version="1.0.2.1" />
  <ShellVisuals DefaultDisplayName="Grand Theft Auto VI" PublisherDisplayName="Rockstar Games" />
  <ExecutableList>
    <Executable Name="game_scarlett_master.exe" Id="GTAO" TargetDeviceFamily="Scarlett" />
  </ExecutableList>
</Game>
"""


def rpf9(size: int = 0x200, word_04: int = 0x100) -> bytes:
    header = bytearray(64)
    header[:4] = b"9FPR"
    struct.pack_into("<I", header, 4, word_04)
    struct.pack_into("<I", header, 8, 0x11223344)
    struct.pack_into("<I", header, 0x0C, 7)
    struct.pack_into("<I", header, 0x18, 9)
    struct.pack_into("<I", header, 0x1C, 11)
    header[0x2C:0x30] = b"\x01\x02\x03\x04"
    return bytes(header) + b"\0" * max(0, size - 64)


def pe_image(
    *,
    machine: int = 0x8664,
    dll: bool = False,
    entry: int = 0x1000,
    section_chars: int = 0x60000020,
    pe32plus: bool = True,
    imports: tuple[str, ...] = (),
    section_name: bytes = b".text\0\0\0",
) -> bytes:
    """A minimal, valid PE with one section and optional import names."""

    opt_size = 240 if pe32plus else 224
    e_lfanew = 0x80
    image = bytearray(0x400)
    image[0:2] = b"MZ"
    struct.pack_into("<I", image, 0x3C, e_lfanew)
    struct.pack_into("<4s", image, e_lfanew, b"PE\0\0")
    characteristics = 0x0022 | (0x2000 if dll else 0)
    struct.pack_into("<HHIIIHH", image, e_lfanew + 4, machine, 1, 0, 0, 0, opt_size, characteristics)
    opt = e_lfanew + 24
    struct.pack_into("<H", image, opt, 0x20B if pe32plus else 0x10B)
    struct.pack_into("<I", image, opt + 16, entry)
    if pe32plus:
        struct.pack_into("<Q", image, opt + 24, 0x140000000)
    else:
        struct.pack_into("<I", image, opt + 28, 0x400000)
    struct.pack_into("<I", image, opt + 32, 0x1000)  # SectionAlignment
    struct.pack_into("<I", image, opt + 36, 0x200)  # FileAlignment
    struct.pack_into("<I", image, opt + 56, 0x2000)  # SizeOfImage
    struct.pack_into("<I", image, opt + 60, 0x200)  # SizeOfHeaders
    struct.pack_into("<H", image, opt + 68, 3)  # Windows console
    count_offset, directory_offset = (108, 112) if pe32plus else (92, 96)
    struct.pack_into("<I", image, opt + count_offset, 16)
    table = e_lfanew + 24 + opt_size
    image[table : table + 8] = section_name
    struct.pack_into("<IIII", image, table + 8, 0x100, 0x1000, 0x200, 0x200)
    struct.pack_into("<I", image, table + 36, section_chars)
    if imports:
        struct.pack_into("<I", image, opt + directory_offset + 8, 0x1000)
        struct.pack_into("<I", image, opt + directory_offset + 12, 20 * (len(imports) + 1))
        for index, name in enumerate(imports):
            descriptor = 0x200 + index * 20
            name_rva = 0x1040 + index * 0x20
            struct.pack_into("<I", image, descriptor + 12, name_rva)
            struct.pack_into("<I", image, descriptor + 16, 0x1060)
            encoded = name.encode("latin-1") + b"\0"
            image[0x240 + index * 0x20 : 0x240 + index * 0x20 + len(encoded)] = encoded
    return bytes(image)


def make_build(root: Path, *, exe: bytes | None = None, rpf: bytes | None = None) -> Path:
    game = root / "GTA6.Xbox.v1.0.2.1"
    (game / "data" / "ttdb").mkdir(parents=True)
    (game / "pack").mkdir()
    (game / "MicrosoftGame.Config").write_text(GAME_CONFIG, encoding="utf-8")
    (game / "game_scarlett_master.exe").write_bytes(exe if exe is not None else pe_image())
    (game / "common.rpf").write_bytes(rpf if rpf is not None else rpf9())
    (game / "data" / "ttdb" / "x.ttpf").write_bytes(b"RDS5" + b"\0" * 12)
    return game


class TempCase(unittest.TestCase):
    def setUp(self) -> None:
        self._temp = tempfile.TemporaryDirectory()
        self.root = Path(self._temp.name)

    def tearDown(self) -> None:
        self._temp.cleanup()


class ClassificationTests(unittest.TestCase):
    def test_observed_prefixes(self) -> None:
        cases = {
            b"": "empty",
            b"9FPR" + b"\0" * 4: "rpf9",
            b"RDS5" + b"\0" * 4: "rds5",
            b"MZ" + b"\0" * 4: "pe-no-entry",
            b"regf" + b"\0" * 4: "registry-hive",
            b"mrm_pri2" + b"\0" * 4: "pri",
            b"\x89PNG\r\n\x1a\n" + b"\0" * 4: "png",
            b"KB2j" + b"\0" * 4: "bink",
            b"\xef\xbb\xbf<?xml version='1.0'?>": "xml",
            b"<Package>": "xml",
        }
        for prefix, expected in cases.items():
            self.assertEqual(buildinfo.classify_prefix(prefix, ""), expected, prefix)
        self.assertEqual(buildinfo.classify_prefix(b"nothing", "xvd"), "xvd")
        self.assertEqual(buildinfo.classify_prefix(b"nothing", "rpf"), "unknown")

    def test_system_dlls_and_api_sets(self) -> None:
        self.assertTrue(buildinfo.is_system_dll("KERNEL32.dll"))
        self.assertTrue(buildinfo.is_system_dll("api-ms-win-core-file-l1-1-0.dll"))
        self.assertTrue(buildinfo.is_system_dll("ext-ms-win-ntuser-window-l1-1-0.dll"))
        self.assertFalse(buildinfo.is_system_dll("bink2scarlett.dll"))


class PeTests(TempCase):
    def write(self, data: bytes, name: str = "a.exe") -> Path:
        path = self.root / name
        path.write_bytes(data)
        return path

    def test_pe32plus_shape(self) -> None:
        info = buildinfo.parse_pe(self.write(pe_image(imports=("kernel32.dll",))))
        self.assertEqual(info.machine, 0x8664)
        self.assertEqual(info.machine_name, "x64")
        self.assertFalse(info.is_dll)
        self.assertTrue(info.has_exec_section)
        self.assertTrue(info.entry_in_executable_section)
        self.assertEqual(info.entry_rva, 0x1000)
        self.assertEqual(info.subsystem_name, "windows-console")
        self.assertEqual(info.image_base, 0x140000000)
        self.assertEqual([section.name for section in info.sections], [".text"])
        self.assertEqual(info.imports, ["kernel32.dll"])

    def test_pe32_shape(self) -> None:
        info = buildinfo.parse_pe(self.write(pe_image(pe32plus=False)))
        self.assertEqual(info.optional_magic, 0x10B)
        self.assertEqual(info.image_base, 0x400000)
        self.assertTrue(info.entry_in_executable_section)

    def test_dll_and_entry_point(self) -> None:
        self.assertTrue(buildinfo.parse_pe(self.write(pe_image(dll=True), "d.dll")).is_dll)
        outside = buildinfo.parse_pe(self.write(pe_image(entry=0x2000), "b.exe"))
        self.assertFalse(outside.entry_in_executable_section)
        data = buildinfo.parse_pe(
            self.write(pe_image(section_chars=0x40000040, section_name=b".data\0\0\0"), "c.exe")
        )
        self.assertFalse(data.has_exec_section)
        self.assertFalse(data.entry_in_executable_section)

    def test_quick_classification(self) -> None:
        self.assertEqual(buildinfo.quick_pe_kind(self.write(pe_image(), "a.exe")), "pe-executable")
        self.assertEqual(buildinfo.quick_pe_kind(self.write(pe_image(dll=True), "d.dll")), "pe-dll")
        self.assertEqual(
            buildinfo.quick_pe_kind(self.write(pe_image(entry=0x2000), "b.exe")), "pe-no-entry"
        )

    def test_not_a_pe(self) -> None:
        for data in (b"MZ", b"MZ" + b"\0" * 62, b"MZ" + b"\0" * 58 + struct.pack("<I", 0xFFFF)):
            with self.assertRaises(buildinfo.InspectError):
                buildinfo.parse_pe(self.write(data, "bad.bin"))

    def test_missing_dependencies(self) -> None:
        imports = ["KERNEL32.dll", "bink2scarlett.dll", "api-ms-win-core-timezone-l1-1-0.dll"]
        self.assertEqual(
            buildinfo.missing_dependencies(imports, {"bink2scarlett.dll"}), []
        )
        self.assertEqual(
            buildinfo.missing_dependencies(imports, set()), ["bink2scarlett.dll"]
        )

    def test_console_modules_are_not_missing(self) -> None:
        imports = ["KERNEL32.dll", "xmem.dll", "d3d12_xs.dll", "GameInput.dll"]
        missing, console = buildinfo.classify_imports(imports, set())
        self.assertEqual(missing, [])
        self.assertEqual(console, ["xmem.dll", "d3d12_xs.dll", "GameInput.dll"])
        self.assertTrue(buildinfo.is_console_dll("XCRDAPI.DLL"))
        self.assertFalse(buildinfo.is_console_dll("bink2scarlett.dll"))


class Rpf9Tests(TempCase):
    def write(self, data: bytes) -> Path:
        path = self.root / "x.rpf"
        path.write_bytes(data)
        return path

    def test_candidate_region(self) -> None:
        header = buildinfo.read_rpf9(self.write(rpf9(size=0x200, word_04=0x100)), "x.rpf")
        self.assertEqual(header.catalog_region, (64, 0x100))
        self.assertEqual(header.status, "ENCRYPTED_OR_UNRESOLVED")
        self.assertEqual(header.variant_2c, "01 02 03 04")
        self.assertEqual(len(header.header_sha256), 64)

    def test_region_that_is_not_a_candidate(self) -> None:
        for word in (0, 64, 0x200, 0x201, 0x40 + 8):
            header = buildinfo.read_rpf9(self.write(rpf9(size=0x200, word_04=word)))
            self.assertIsNone(header.catalog_region, word)
            self.assertEqual(header.status, "INVALID_HEADER")

    def test_truncated_and_wrong_signature(self) -> None:
        self.assertEqual(buildinfo.read_rpf9(self.write(b"9FPR" + b"\0" * 8)).status, "TRUNCATED_FILE")
        self.assertEqual(buildinfo.read_rpf9(self.write(b"nope" + b"\0" * 60)).status, "UNSUPPORTED_FORMAT")


class InventoryTests(TempCase):
    def test_walk_is_sorted_and_classified(self) -> None:
        game = make_build(self.root)
        (game / "z.txt").write_text("hello", encoding="utf-8")
        (game / "empty.bin").write_bytes(b"")
        files, issues = buildinfo.inventory(game)
        rels = [entry.rel for entry in files]
        self.assertEqual(rels, sorted(rels, key=str.lower))
        kinds = {entry.rel: entry.kind for entry in files}
        self.assertEqual(kinds["game_scarlett_master.exe"], "pe-executable")
        self.assertEqual(kinds["common.rpf"], "rpf9")
        self.assertEqual(kinds["data/ttdb/x.ttpf"], "rds5")
        self.assertEqual(kinds["empty.bin"], "empty")
        self.assertEqual(kinds["MicrosoftGame.Config"], "xml")
        self.assertEqual(issues, [])

    def test_links_are_skipped_not_followed(self) -> None:
        game = make_build(self.root)
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "secret.txt").write_text("not part of the build", encoding="utf-8")
        link = game / "link"
        try:
            link.symlink_to(outside, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("this account cannot create symlinks")
        files, _ = buildinfo.inventory(game)
        by_name = {entry.rel: entry for entry in files}
        self.assertEqual(by_name["link"].catalog_state, "SKIPPED_LINK")
        self.assertNotIn("link/secret.txt", by_name)

    def test_inspect_reports_an_empty_folder(self) -> None:
        game = self.root / "empty"
        game.mkdir()
        report = buildinfo.inspect(game)
        codes = {issue.code for issue in report.issues}
        self.assertIn("no-archives", codes)
        self.assertIn("exe-missing", codes)
        self.assertFalse(report.ok)


class PreflightTests(TempCase):
    def test_ready_build(self) -> None:
        game = make_build(self.root, exe=pe_image(imports=("KERNEL32.dll",)))
        report = buildinfo.inspect(game)
        self.assertTrue(report.preflight.executable_found)
        self.assertTrue(report.preflight.launch_ready, report.preflight.blockers)
        self.assertEqual(report.preflight.pe.machine_name, "x64")
        self.assertEqual(report.archives[0].catalog_region, (64, 0x100))
        self.assertTrue(report.ok, [str(issue) for issue in report.issues])

    def test_missing_executable_is_a_blocker(self) -> None:
        game = make_build(self.root)
        (game / "game_scarlett_master.exe").unlink()
        report = buildinfo.inspect(game)
        self.assertFalse(report.preflight.executable_found)
        self.assertFalse(report.preflight.launch_ready)
        self.assertIn("exe-missing", {issue.code for issue in report.issues})

    def test_wrong_machine_and_dll_are_blockers(self) -> None:
        game = make_build(self.root, exe=pe_image(machine=0x014C))
        report = buildinfo.inspect(game)
        self.assertFalse(report.preflight.launch_ready)
        self.assertIn("not x64", " ".join(report.preflight.blockers))
        game2 = make_build(self.root / "second", exe=pe_image(dll=True))
        report2 = buildinfo.inspect(game2)
        self.assertFalse(report2.preflight.launch_ready)
        self.assertIn("DLL", " ".join(report2.preflight.blockers))

    def test_missing_import_is_a_blocker(self) -> None:
        game = make_build(self.root, exe=pe_image(imports=("bink2scarlett.dll",)))
        report = buildinfo.inspect(game)
        self.assertEqual(report.preflight.missing_dependencies, ["bink2scarlett.dll"])
        self.assertFalse(report.preflight.launch_ready)
        (game / "bink2scarlett.dll").write_bytes(pe_image(dll=True))
        report2 = buildinfo.inspect(game)
        self.assertEqual(report2.preflight.missing_dependencies, [])
        self.assertTrue(report2.preflight.launch_ready, report2.preflight.blockers)

    def test_console_imports_do_not_block(self) -> None:
        game = make_build(self.root, exe=pe_image(imports=("KERNEL32.dll", "xmem.dll")))
        report = buildinfo.inspect(game)
        self.assertEqual(report.preflight.missing_dependencies, [])
        self.assertEqual(report.preflight.platform_dependencies, ["xmem.dll"])
        self.assertTrue(report.preflight.launch_ready, report.preflight.blockers)

    def test_empty_executable_is_a_blocker(self) -> None:
        game = make_build(self.root, exe=b"")
        report = buildinfo.inspect(game)
        self.assertFalse(report.preflight.launch_ready)
        self.assertIn("zero bytes", " ".join(report.preflight.blockers))

    def test_bad_rpf_header_is_an_error(self) -> None:
        game = make_build(self.root, rpf=b"9FPR" + b"\0" * 8)
        report = buildinfo.inspect(game)
        self.assertFalse(report.ok)
        self.assertIn("bad-archive-header", {issue.code for issue in report.issues})


class DiffTests(TempCase):
    def test_added_removed_resized_and_incomplete(self) -> None:
        game = make_build(self.root)
        before = buildinfo.inspect(game).to_dict()
        (game / "new.rpf").write_bytes(rpf9(size=0x300))
        (game / "common.rpf").write_bytes(rpf9(size=0x400))
        (game / "data" / "ttdb" / "x.ttpf").unlink()
        after = buildinfo.inspect(game).to_dict()
        diff = buildinfo.diff_reports(before, after)
        self.assertEqual(diff["added"], ["new.rpf"])
        self.assertEqual(diff["removed"], ["data/ttdb/x.ttpf"])
        self.assertEqual(diff["grown"], [{"source_path": "common.rpf", "before": 0x200, "after": 0x400}])
        self.assertEqual(diff["shrunk"], [])
        self.assertTrue(diff["looks_incomplete"])
        self.assertFalse(diff["complete"])

    def test_unchanged_build_is_complete(self) -> None:
        game = make_build(self.root)
        report = buildinfo.inspect(game).to_dict()
        diff = buildinfo.diff_reports(report, report)
        self.assertEqual(diff["added"], [])
        self.assertEqual(diff["removed"], [])
        self.assertTrue(diff["complete"])

    def test_archive_header_change_is_named(self) -> None:
        game = make_build(self.root)
        before = buildinfo.inspect(game).to_dict()
        (game / "common.rpf").write_bytes(rpf9(size=0x400, word_04=0x200))
        after = buildinfo.inspect(game).to_dict()
        diff = buildinfo.diff_reports(before, after)
        self.assertEqual(diff["archive_header_changed"], ["common.rpf"])

    def test_same_size_content_change_is_named(self) -> None:
        game = make_build(self.root)
        before = buildinfo.inspect(game, hash_all=True).to_dict()
        after = buildinfo.inspect(game, hash_all=True).to_dict()
        changed = next(entry for entry in after["files"] if "source_sha256" in entry)
        changed["source_sha256"] = "0" * 64
        diff = buildinfo.diff_reports(before, after)
        self.assertEqual(
            [item["source_path"] for item in diff["hash_changed"]],
            [changed["source_path"]],
        )
        self.assertTrue(diff["complete"])

    def test_foreign_report_is_rejected(self) -> None:
        game = make_build(self.root)
        report = buildinfo.inspect(game).to_dict()
        with self.assertRaises(buildinfo.InspectError):
            buildinfo.diff_reports({"schema": "something-else", "files": []}, report)

    def test_malformed_archive_entry_is_rejected(self) -> None:
        game = make_build(self.root)
        report = buildinfo.inspect(game).to_dict()
        broken = dict(report)
        broken["rpf9"] = [{}]
        with self.assertRaises(buildinfo.InspectError):
            buildinfo.diff_reports(broken, report)


class WriteTests(TempCase):
    def test_write_failure_is_an_inspect_error(self) -> None:
        game = make_build(self.root)
        report = buildinfo.inspect(game)
        target = self.root / "reports" / "taken"
        target.mkdir(parents=True)
        with self.assertRaises(buildinfo.InspectError):
            buildinfo.write_report(report, target)

    def test_summary_names_the_preflight_and_types(self) -> None:
        game = make_build(self.root)
        text = buildinfo.inspect(game).summary()
        self.assertIn("preflight  :", text)
        self.assertIn("game_scarlett_master.exe", text)

    def test_refuses_to_write_inside_the_dump(self) -> None:
        game = make_build(self.root)
        report = buildinfo.inspect(game)
        with self.assertRaises(buildinfo.InspectError):
            buildinfo.write_report(report, game / "report.json")

    def test_writes_json_and_markdown_outside(self) -> None:
        game = make_build(self.root)
        report = buildinfo.inspect(game)
        out = self.root / "reports" / "build.json"
        buildinfo.write_report(report, out)
        payload = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(payload["schema"], buildinfo.SCHEMA)
        self.assertEqual(payload["file_count"], len(payload["files"]))
        self.assertEqual(payload["runtime_preflight"]["declared_executable"], "game_scarlett_master.exe")
        md = self.root / "reports" / "build.md"
        buildinfo.write_report(report, md, markdown=True)
        text = md.read_text(encoding="utf-8")
        self.assertIn("# Build inspection", text)
        self.assertIn("RPF9 headers", text)
        self.assertIn("game_scarlett_master.exe", text)


class PublicApiTests(unittest.TestCase):
    def test_exports_the_old_public_names(self) -> None:
        expected = {
            "SCHEMA",
            "TOOL",
            "RPF9_MAGIC",
            "RDS5_MAGIC",
            "PREFIX_BYTES",
            "HASH_CHUNK",
            "KIND_LABELS",
            "CATALOG_STATE",
            "InspectError",
            "sha256_file",
            "human_bytes",
            "IMAGE_FILE_DLL",
            "IMAGE_SCN_MEM_EXECUTE",
            "MACHINES",
            "SUBSYSTEMS",
            "CONSOLE_DLLS",
            "SYSTEM_DLLS",
            "PeSection",
            "PeInfo",
            "parse_pe",
            "quick_pe_kind",
            "is_system_dll",
            "is_console_dll",
            "classify_imports",
            "missing_dependencies",
            "Rpf9Header",
            "read_rpf9",
            "FileEntry",
            "Preflight",
            "classify_prefix",
            "inventory",
            "declared_executable",
            "preflight",
            "BuildReport",
            "write_report",
            "diff_reports",
            "inspect",
        }
        self.assertEqual(len(buildinfo.__all__), 37)
        self.assertEqual(set(buildinfo.__all__), expected)
        for name in expected:
            self.assertTrue(hasattr(buildinfo, name), name)


class CliTests(TempCase):
    def test_inspect_quiet_prints_nothing(self) -> None:
        game = make_build(self.root)
        out = self.root / "reports" / "quiet.json"
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = cli.main(["inspect", "--dir", str(game), "--out", str(out), "--quiet"])
        self.assertEqual(code, 0)
        self.assertEqual(buffer.getvalue(), "")

    def test_inspect_rejects_a_foreign_diff_report(self) -> None:
        game = make_build(self.root)
        foreign = self.root / "reports" / "foreign.json"
        foreign.parent.mkdir(parents=True)
        foreign.write_text('{"schema": "other"}', encoding="utf-8")
        code = cli.main(["inspect", "--dir", str(game), "--diff", str(foreign), "--quiet"])
        self.assertEqual(code, cli.EXIT_USAGE)

    def test_inspect_json_carries_the_diff(self) -> None:
        game = make_build(self.root)
        first = self.root / "reports" / "first.json"
        cli.main(["inspect", "--dir", str(game), "--out", str(first), "--quiet"])
        (game / "extra.rpf").write_bytes(rpf9())
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = cli.main(["inspect", "--dir", str(game), "--diff", str(first), "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(buffer.getvalue())
        self.assertEqual(payload["schema"], buildinfo.SCHEMA)
        self.assertEqual(payload["diff"]["schema"], "kalaga-build-inspection-diff/1")
        self.assertEqual(payload["diff"]["added"], ["extra.rpf"])

    def test_inspect_json_and_markdown(self) -> None:
        game = make_build(self.root)
        out = self.root / "reports" / "one.json"
        md = self.root / "reports" / "one.md"
        code = cli.main(
            ["inspect", "--dir", str(game), "--out", str(out), "--md", str(md), "--quiet"]
        )
        self.assertEqual(code, 0)
        self.assertTrue(out.is_file() and md.is_file())
        payload = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(payload["schema"], buildinfo.SCHEMA)

    def test_inspect_summary_and_diff(self) -> None:
        game = make_build(self.root)
        first = self.root / "reports" / "first.json"
        cli.main(["inspect", "--dir", str(game), "--out", str(first), "--quiet"])
        (game / "extra.rpf").write_bytes(rpf9())
        code = cli.main(["inspect", "--dir", str(game), "--diff", str(first)])
        self.assertEqual(code, 0)

    def test_inspect_refuses_a_report_inside_the_dump(self) -> None:
        game = make_build(self.root)
        code = cli.main(["inspect", "--dir", str(game), "--out", str(game / "r.json"), "--quiet"])
        self.assertEqual(code, cli.EXIT_USAGE)
        self.assertFalse((game / "r.json").exists())

    def test_bad_folder(self) -> None:
        code = cli.main(["inspect", "--dir", str(self.root / "nope"), "--quiet"])
        self.assertEqual(code, cli.EXIT_INVALID_GAME)


if __name__ == "__main__":
    unittest.main()
