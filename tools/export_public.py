"""Generate the ready-to-share folder from this working folder.

    python tools/export_public.py

Reads release.config.json. Writes:

    <output>/repo/              source to push to GitHub (and nothing else)
    <output>/release/vX.Y.Z/    files to attach to a GitHub Release (never committed)
    <output>/website/           privacy draft, disclaimer and integration guide
    <output>/START-HERE.md and push-to-github.cmd

Only listed items are copied. Files this script wrote earlier and no longer produces are removed; the
repository's .git folder and anything else are never deleted. Never edit the output: edit here and run again.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from check_release import check  # noqa: E402
from release_notes import notes  # noqa: E402

TOP_FILES = (
    "README.md", "LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.md", "PRIVACY.md", "TERMS_OF_USE.md", "DISCLAIMER.md",
    "SECURITY.md", "CONTRIBUTING.md", "CODE_OF_CONDUCT.md", "CHANGELOG.md", "pyproject.toml", "requirements.txt",
    "requirements-build.txt", "requirements-lock.txt", ".gitignore", ".gitattributes", "run.cmd", "run.ps1",
)  # fmt: skip
FOLDERS = ("src", "tests", "examples", "docs", "packaging", "tools", ".github")
SKIP_PARTS = {"__pycache__", ".pytest_cache", ".ruff_cache"}
SKIP_FILES = {"packaging/awi.ico"}
TEXT_SUFFIXES = {".md", ".py", ".toml", ".json", ".yml", ".yaml", ".ps1", ".cmd", ".iss", ".spec", ".txt", ""}
PLACEHOLDER = "USERNAME/REPOSITORY"
MANIFEST = ".export-manifest.json"


def version() -> str:
    text = (ROOT / "src" / "awi_transfer" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'__version__ = "([^"]+)"', text).group(1)


def source_files() -> list[str]:
    names = [name for name in TOP_FILES if (ROOT / name).is_file()]
    missing = set(TOP_FILES) - set(names)
    if missing:
        raise SystemExit(f"missing expected files: {sorted(missing)}")
    for folder in FOLDERS:
        for path in sorted((ROOT / folder).rglob("*")):
            relative = path.relative_to(ROOT).as_posix()
            parts = set(path.relative_to(ROOT).parts)
            if not path.is_file() or parts & SKIP_PARTS or relative in SKIP_FILES:
                continue
            if any(p.endswith(".egg-info") for p in parts) or path.suffix == ".pyc":
                continue
            names.append(relative)
    return names


def write(target: Path, data: bytes, written: list[str], output: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    written.append(target.relative_to(output).as_posix())


def main() -> int:
    config = json.loads((ROOT / "release.config.json").read_text(encoding="utf-8"))
    repository = config["github_repository"].strip()
    if repository != PLACEHOLDER and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9._-]+", repository):
        raise SystemExit("github_repository must look like name/repository")
    output = (ROOT / config["output_folder"]).resolve()
    if output == ROOT or ROOT in output.parents or output in ROOT.parents:
        raise SystemExit("the output folder must be separate from the working folder")
    output.mkdir(parents=True, exist_ok=True)
    manifest_path = output / MANIFEST
    previous = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else []
    if not manifest_path.exists() and any(output.iterdir()):
        raise SystemExit(f"{output} already has files this script did not create; choose an empty folder")
    written: list[str] = []
    release_version = version()

    def filled(name: str, data: bytes) -> bytes:
        if repository == PLACEHOLDER or Path(name).suffix.lower() not in TEXT_SUFFIXES:
            return data
        if name.startswith("tools/") or name == "release.config.json":
            return data
        return data.replace(PLACEHOLDER.encode(), repository.encode())

    for name in source_files():
        write(output / "repo" / name, filled(name, (ROOT / name).read_bytes()), written, output)
    # The published copy keeps the placeholder configuration; the local output path stays private.
    public_config = {"github_repository": repository, "output_folder": "../AWI Transfer Git"}
    write(
        output / "repo" / "release.config.json", (json.dumps(public_config, indent=2) + "\n").encode(), written, output
    )

    # Release files: only those built for this exact version.
    release = output / "release" / f"v{release_version}"
    dist = ROOT / "dist"
    binaries = [
        dist / f"AWITransferSetup-{release_version}.exe",
        dist / f"AWITransfer-{release_version}-portable.zip",
    ]
    built = all(p.is_file() for p in binaries)
    sources = sorted((dist / "sources").glob("*")) if (dist / "sources").is_dir() else []
    attachments = [*(binaries if built else []), *(sources if built else [])]
    sums = []
    for path in attachments:
        write(release / path.name, path.read_bytes(), written, output)
    if built:
        for name, source in (("LICENSE.txt", "LICENSE"), ("THIRD_PARTY_NOTICES.md", "THIRD_PARTY_NOTICES.md")):
            write(release / name, filled(source, (ROOT / source).read_bytes()), written, output)
        for path in sorted(release.iterdir()):
            if (
                path.name not in ("SHA256SUMS.txt", "RELEASE_NOTES.md")
                and f"release/v{release_version}/{path.name}" in written
            ):
                sums.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}")
        write(release / "SHA256SUMS.txt", ("\n".join(sums) + "\n").encode("ascii"), written, output)
        write(release / "RELEASE_NOTES.md", notes(ROOT, release_version).encode(), written, output)
        if not sources:
            warning = (
                "# DO NOT PUBLISH THESE EXECUTABLES BY HAND YET\n\n"
                "The third-party source archives are missing. The GPL requires them to be offered with the app.\n"
                "Either let the GitHub Release workflow build the release, or run packaging\\fetch_sources.ps1\n"
                "-OutputFolder dist\\sources in the working folder and export again.\n"
            )
            write(release / "SOURCES-MISSING.md", warning.encode(), written, output)

    for name, source in (
        ("privacy-policy-DRAFT.md", "docs/website/privacy-policy.md"),
        ("integration.md", "docs/website/integration.md"),
        ("disclaimer.md", "DISCLAIMER.md"),
        ("app-privacy.md", "PRIVACY.md"),
        ("terms-of-use.md", "TERMS_OF_USE.md"),
    ):
        write(output / "website" / name, filled(source, (ROOT / source).read_bytes()), written, output)

    if (ROOT / "AUDIT-REPORT.md").is_file():
        write(output / "AUDIT-REPORT.md", (ROOT / "AUDIT-REPORT.md").read_bytes(), written, output)

    for name in ("START-HERE.md", "push-to-github.cmd"):
        data = (ROOT / "tools" / "templates" / name).read_text(encoding="utf-8")
        data = data.replace("{VERSION}", release_version).replace("{REPOSITORY}", repository)
        if name.endswith(".cmd"):
            data = data.replace("\r\n", "\n").replace("\n", "\r\n")
        write(output / name, data.encode(), written, output)

    removed = 0
    for stale in set(previous) - set(written):
        target = (output / stale).resolve()
        if output in target.parents and ".git" not in target.relative_to(output).parts and target.is_file():
            target.unlink()
            removed += 1
    manifest_path.write_text(json.dumps(sorted(written), indent=1), encoding="utf-8")

    problems = check(output / "repo", working_folder=False)
    print(f"exported {len(written)} files to {output} (removed {removed} outdated)")
    print(
        f"version {release_version}; executables {'included' if built else 'NOT BUILT for this version'}; "
        f"third-party sources {'included' if sources and built else 'not included'}"
    )
    if repository == PLACEHOLDER:
        print("NOT READY: set github_repository in release.config.json, then export again.")
    for problem in problems:
        print("PROBLEM:", problem)
    print(f"release check of repo/: {len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
