"""YapTracker.exe's Windows version resource, and a check on the built exe (#738).

Defender's machine learning flagged the PyInstaller exe as malware. An exe that says who made it
and which version it is, isn't packed with UPX and has no writable+executable section looks less
like packed malware. `yaptracker.spec` builds the version resource from
src/yaptracker/_version.py: CI stamps the build's version there first, a local build gets the
committed one. After the build CI runs:

    python packaging/exe_meta.py dist/YapTracker/YapTracker.exe <version> <numeric version>

Not a package (no __init__.py): a `packaging` package here would hide PyPI's `packaging`.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

STRINGS = {
    "CompanyName": "6uhrmittag",
    "FileDescription": "YapTracker - Overwatch chat tracker",
    "InternalName": "YapTracker",
    "LegalCopyright": "Copyright (c) 2026 6uhrmittag",
    "OriginalFilename": "YapTracker.exe",
    "ProductName": "YapTracker",
}

_WRITE, _EXECUTE = 0x80000000, 0x20000000  # IMAGE_SCN_MEM_WRITE, IMAGE_SCN_MEM_EXECUTE


def app_version() -> str:
    """The version in src/yaptracker/_version.py."""
    text = (ROOT / "src" / "yaptracker" / "_version.py").read_text(encoding="utf-8")
    found = re.search(r"""__version__\s*=\s*["']([^"']+)["']""", text)
    if not found:
        raise ValueError("no __version__ in src/yaptracker/_version.py")
    return found.group(1)


def numeric_version(version: str) -> tuple[int, int, int, int]:
    """Four numbers, as ci.yml gives Inno: 1.4.0-pre.900+pr12 -> 1.4.0.900, 1.4.0 -> 1.4.0.0."""
    found = re.match(r"(\d+)\.(\d+)\.(\d+)", version)
    major, minor, patch = (int(n) for n in found.groups()) if found else (0, 0, 0)
    pre = re.search(r"-pre\.(\d+)", version)
    return major, minor, patch, int(pre.group(1)) if pre else 0


def strings(version: str) -> dict[str, str]:
    """The version resource's texts: the file version as numbers, the product version as is."""
    numbers = ".".join(map(str, numeric_version(version)))
    return {**STRINGS, "FileVersion": numbers, "ProductVersion": version}


def version_info(version: str):
    """The version resource for PyInstaller's EXE(version=...)."""
    from PyInstaller.utils.win32 import versioninfo as vi

    numbers = numeric_version(version)
    table = [vi.StringStruct(key, value) for key, value in strings(version).items()]
    return vi.VSVersionInfo(
        ffi=vi.FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[
            vi.StringFileInfo([vi.StringTable("040904B0", table)]),  # US English, Unicode
            vi.VarFileInfo([vi.VarStruct("Translation", [0x0409, 1200])]),
        ],
    )


def problems(exe: Path, version: str, numeric: str) -> list[str]:
    """What makes the exe look like packed malware, or not like this build. Empty: all good."""
    import pefile

    pe = pefile.PE(str(exe))
    try:
        found = []
        for section in pe.sections:
            name = section.Name.rstrip(b"\0").decode(errors="replace")
            if name.upper().startswith("UPX"):
                found.append(f"section {name}: packed with UPX")
            if section.Characteristics & _WRITE and section.Characteristics & _EXECUTE:
                found.append(f"section {name} is writable and executable")
        if not getattr(pe, "VS_FIXEDFILEINFO", None):
            return [*found, "no version resource"]
        fixed = pe.VS_FIXEDFILEINFO[0]
        for what, ms, ls in (
            ("file", fixed.FileVersionMS, fixed.FileVersionLS),
            ("product", fixed.ProductVersionMS, fixed.ProductVersionLS),
        ):
            got = f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}"
            if got != numeric:
                found.append(f"{what} version is {got}, not {numeric}")
        texts = {}
        for info in getattr(pe, "FileInfo", []):
            for entry in info:
                for table in getattr(entry, "StringTable", []):
                    texts.update({k.decode(): v.decode() for k, v in table.entries.items()})
        expected = {**strings(version), "FileVersion": numeric}
        for key, value in expected.items():
            if texts.get(key) != value:
                found.append(f"{key} is {texts.get(key)!r}, not {value!r}")
        return found
    finally:
        pe.close()


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    exe, version, numeric = Path(argv[0]), argv[1], argv[2]
    found = problems(exe, version, numeric)
    for problem in found:
        print(f"::error::{exe.name}: {problem}")
    if not found:
        print(f"{exe.name}: version resource {numeric} ({version}), no UPX, no writable code")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
