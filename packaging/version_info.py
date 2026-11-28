"""Windows version resource, taken from awi_transfer.__version__."""

import os
import re


def app_version(root: str) -> str:
    with open(os.path.join(root, "src", "awi_transfer", "__init__.py"), encoding="utf-8") as handle:
        return re.search(r'__version__ = "([^"]+)"', handle.read()).group(1)


def write_version_file(root: str, path: str) -> str:
    version = app_version(root)
    numbers = tuple(int(n) for n in version.split("-")[0].split(".")) + (0,)
    strings = {
        "CompanyName": "AWI Transfer",
        "FileDescription": "AWI Transfer",
        "FileVersion": version,
        "InternalName": "AWITransfer",
        "LegalCopyright": "Copyright (C) 2026 AWI Transfer. GPL-3.0-only.",
        "OriginalFilename": "AWITransfer.exe",
        "ProductName": "AWI Transfer",
        "ProductVersion": version,
    }
    table = ", ".join(f"StringStruct({k!r}, {v!r})" for k, v in strings.items())
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(
            f"VSVersionInfo(ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}),\n"
            f"  kids=[StringFileInfo([StringTable('040904B0', [{table}])]),\n"
            "        VarFileInfo([VarStruct('Translation', [1033, 1200])])])\n"
        )
    return path
