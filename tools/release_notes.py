"""Print release notes for one version, using its CHANGELOG.md section."""

import re
import sys
from pathlib import Path


def notes(root: Path, version: str) -> str:
    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    match = re.search(rf"^## \[{re.escape(version)}\] - (\S+)\n(.*?)(?=^## \[|\Z)", changelog, re.M | re.S)
    if not match:
        raise SystemExit(f"CHANGELOG.md has no section for {version}")
    date, body = match.group(1), match.group(2).strip()
    return f"""# AWI Transfer {version}

Release date: {date}

## Downloads

| File | What it is |
| --- | --- |
| `AWITransferSetup-{version}.exe` | Windows installer (recommended) |
| `AWITransfer-{version}-portable.zip` | Portable app; unzip and run |
| `SHA256SUMS.txt` | Checksums of the attached files |
| `SOURCE.md` and `*-source.*` | Third-party source information and archives |

GitHub's "Source code" archives contain AWI Transfer's source, not the app. Windows 10/11 64-bit. Not code-signed:
Windows may warn you.

## Licence

GPL-3.0-only (`LICENSE.txt`). Third-party components keep their own licences (`THIRD_PARTY_NOTICES.md`).
No warranty.

{body}
"""


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(notes(Path(__file__).resolve().parents[1], sys.argv[1]))
