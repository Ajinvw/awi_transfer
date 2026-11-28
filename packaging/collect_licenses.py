"""Copy the licence files of bundled packages into the build. This does not replace a licence review."""

import shutil
import sys
import sysconfig
from importlib.metadata import distribution
from pathlib import Path

BUNDLED = (
    "PySide6", "PySide6_Essentials", "PySide6_Addons", "shiboken6", "comtypes", "pillow", "pillow_heif",
    "pyinstaller",
)  # fmt: skip

target = Path(sys.argv[1])
target.mkdir(parents=True, exist_ok=True)
for name in BUNDLED:
    package = distribution(name)
    found = 0
    for entry in package.files or []:
        if any(word in entry.name.upper() for word in ("LICENSE", "LICENCE", "COPYING", "NOTICE")):
            source = Path(entry.locate())
            if source.is_file() and source.suffix not in (".py", ".pyc"):
                shutil.copyfile(source, target / f"{name}-{found}-{source.name}")
                found += 1
    if not found:
        declared = package.metadata.get("License-Expression") or package.metadata.get("License") or "unknown"
        (target / f"{name}-NO-LICENSE-FILE.txt").write_text(
            f"{name} {package.version}: no licence file in the wheel. Declared licence: {declared}\n", encoding="utf-8"
        )
    print(f"{name}: {found} licence file(s)")

# Full GNU licence texts kept in the repository.
for text in sorted(Path(__file__).with_name("licenses").glob("*.txt")):
    shutil.copyfile(text, target / text.name)

python_license = Path(sysconfig.get_paths()["stdlib"]).parent / "LICENSE.txt"
if not python_license.is_file():
    python_license = Path(sys.base_prefix) / "LICENSE.txt"
if python_license.is_file():
    shutil.copyfile(python_license, target / "Python-LICENSE.txt")
