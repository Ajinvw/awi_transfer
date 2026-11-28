# PyInstaller spec (one-folder build). Run through build.ps1.
import os
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

root = os.path.abspath(os.path.join(SPECPATH, ".."))
# HEIC preview is included. Its binary wheel is GPLv2 (see THIRD_PARTY_NOTICES.md).
include_heif = os.environ.get("AWI_EXCLUDE_HEIF") != "1"

# build.ps1 generates the COM wrappers first so they can be frozen.
hidden = collect_submodules("comtypes.gen") + collect_submodules("awi_transfer")

analysis = Analysis(
    [os.path.join(root, "packaging", "launcher.py")],
    pathex=[os.path.join(root, "src")],
    datas=collect_data_files("awi_transfer_gui", includes=["resources/*.json", "resources/*.svg"])
    + [(os.path.join(root, name), ".") for name in ("LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.md", "PRIVACY.md", "TERMS_OF_USE.md", "DISCLAIMER.md")],
    # Qt Multimedia is imported lazily, so name it for the analyser.
    hiddenimports=hidden + ["PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets", "PySide6.QtSvg"]
    + (["pillow_heif", "_pillow_heif"] if include_heif else []),
    excludes=["tkinter", "pytest"] + ([] if include_heif else ["pillow_heif", "_pillow_heif"]),
)
# Qt modules the app does not use. Virtual Keyboard is offered by Qt only under GPL or commercial terms.
UNUSED_QT = ("virtualkeyboard", "qt6quick", "qt6qml", "qt6pdf", "qpdf.dll")
analysis.binaries = [
    entry for entry in analysis.binaries if not any(word in os.path.basename(entry[0]).lower() for word in UNUSED_QT)
]
pyz = PYZ(analysis.pure)

sys.path.insert(0, os.path.join(root, "packaging"))
from version_info import write_version_file  # noqa: E402

version_file = write_version_file(root, os.path.join(root, "build", "version_info.txt"))
executable = EXE(pyz, analysis.scripts, [], exclude_binaries=True, name="AWITransfer", console=False,
                 icon=os.path.join(root, "packaging", "awi.ico"),
                 version=version_file)
COLLECT(executable, analysis.binaries, analysis.datas, name="AWITransfer")
