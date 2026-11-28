"""Write a minimal CycloneDX SBOM of the packages installed in the build environment."""

import json
import sys
from importlib.metadata import distributions

components = sorted(
    (
        {
            "type": "library",
            "name": d.metadata["Name"],
            "version": d.version,
            "purl": f"pkg:pypi/{d.metadata['Name'].lower()}@{d.version}",
            "properties": [
                {
                    "name": "license",
                    "value": d.metadata.get("License-Expression") or d.metadata.get("License") or "see package",
                }
            ],
        }
        for d in distributions()
    ),
    key=lambda c: c["name"].lower(),
)
with open(sys.argv[1], "w", encoding="utf-8") as handle:
    json.dump(
        {"bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1, "components": components}, handle, indent=2
    )
