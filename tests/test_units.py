from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from awi_transfer import DeviceKind, ErrorCode, TransferError, TransferOptions
from awi_transfer.adapters.fake import FakeFile
from awi_transfer.adapters.wpd.classify import classify_device
from awi_transfer.core import paths
from awi_transfer.storage import JobRepository


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("photo.jpg", "photo.jpg"),
        ("a<b>c:d.txt", "a_b_c_d.txt"),
        ("CON", "_CON"),
        ("com1.log", "_com1.log"),
        ("name.", "name_"),
        ("name ", "name_"),
        ("..", "__"),
        (".", "_"),
        ("a/b", "a_b"),
        (".nomedia", ".nomedia"),
    ],
)
def test_sanitize(source, expected):
    assert paths.sanitize_component(source) == expected


def test_long_names_are_truncated_deterministically():
    name = "😀" * 300 + ".jpeg"
    mapped = paths.sanitize_component(name)
    assert mapped == paths.sanitize_component(name)
    assert len(mapped.encode("utf-16-le")) // 2 <= paths.MAX_COMPONENT_UNITS and mapped.endswith(".jpeg")


def test_allocator_is_case_insensitive():
    allocator = paths.NameAllocator()
    assert [allocator.allocate(n) for n in ("a.txt", "A.TXT", "a.txt")] == ["a.txt", "A (2).TXT", "a (3).txt"]


@pytest.mark.parametrize("relative", ["../x", "a/../../x", "a//b", "c:/x", "a\\..\\b", ""])
def test_safe_join_rejects_traversal(tmp_path, relative):
    with pytest.raises(TransferError):
        paths.safe_join(tmp_path, relative)


@pytest.mark.skipif(sys.platform != "win32", reason="junctions are Windows-only")
def test_safe_join_rejects_junction_escape(tmp_path):
    outside, root = tmp_path / "outside", tmp_path / "root"
    outside.mkdir()
    root.mkdir()
    subprocess.run(["cmd", "/c", "mklink", "/J", str(root / "jump"), str(outside)], check=True, capture_output=True)
    with pytest.raises(TransferError) as caught:
        paths.safe_join(root, "jump/file.txt")
    assert caught.value.code is ErrorCode.DEST_PATH_INVALID


def test_deep_tree_beyond_max_path(make_rig):
    tree: dict = {"leaf.txt": FakeFile(data=b"deep")}
    for index in range(30):
        tree = {f"folder-with-a-long-name-{index:02}": tree}
    rig = make_rig(tree)
    job = rig.root_job()
    assert job.run().status == "COMPLETED"
    item = next(i for i in job.manifest if not i.is_directory)
    assert len(item.final_path) > 260
    assert os.path.getsize(paths.long_path(item.final_path)) == 4


def test_reports_reconcile_with_manifest(make_rig, tmp_path):
    rig = make_rig({"=cmd.txt": FakeFile(data=b"1"), "d": {"b": FakeFile(data=b"22")}})
    job = rig.manager.create_job(rig.session.list_children(rig.session.list_roots()[0]), rig.dest, None, rig.session)
    result = job.run()
    data = json.loads(Path(result.report_path).read_text(encoding="utf-8"))
    assert data["file_counts"]["VERIFIED"] == 2
    assert len([i for i in data["items"] if i["type"] == "file"]) == result.total_files
    csv_path = job.export_report(tmp_path / "r.csv")
    with open(csv_path, encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 3
    assert all(not value.startswith("=") for row in rows for value in row.values())


def test_state_persists_and_schema_versioned(rig):
    job = rig.job()
    job.plan()
    rig.manager.close()
    repo = JobRepository(rig.data / "jobs.sqlite3")
    assert repo.schema_version == 1
    assert len(list(repo.iter_items(job.job_id, batch=2))) == 5
    repo.close()
    rig.restart()


def test_settings_roundtrip(rig):
    rig.manager.repository.set_settings({"retry_count": 5})
    rig.restart()
    assert rig.manager.repository.get_settings() == {"retry_count": 5}


def test_options_validation():
    with pytest.raises(ValueError):
        TransferOptions(chunk_size=1)
    with pytest.raises(ValueError):
        TransferOptions(verify="quick")


def test_resolve_errors(rig):
    for uri in ("iphone://internal", "android://nope", "android://internal/Missing"):
        with pytest.raises(TransferError):
            rig.session.resolve(uri)


@pytest.mark.parametrize(
    ("pnp", "maker", "protocol", "expected"),
    [
        (r"\\?\usb#vid_05ac&pid_12a8#x", "Apple Inc.", "PTP", DeviceKind.IPHONE),
        (r"\\?\usb#vid_04e8&pid_6860#x", "Samsung", "MTP: 1.00", DeviceKind.ANDROID),
        (r"\\?\swd#wpdbusenum#_??_usbstor#x", "", "", DeviceKind.UNSUPPORTED),
        (r"\\?\usb#vid_04a9&pid_1234#x", "Canon", "PTP", DeviceKind.UNKNOWN),
    ],
)
def test_classification(pnp, maker, protocol, expected):
    assert classify_device(pnp, maker, protocol, "") is expected


def test_core_does_not_import_gui_or_windows_apis():
    code = (
        "import sys, awi_transfer, awi_transfer.adapters.fake;"
        "print([m for m in sys.modules if m.split('.')[0] in ('PySide6','comtypes','win32com')])"
    )
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).parents[1] / "src")}
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True, env=env)
    assert out.stdout.strip() == "[]"
