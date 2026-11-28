from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from awi_transfer import TransferManager, TransferOptions
from awi_transfer.adapters.fake import FakeAdapter, FakeDevice, FakeFile


def blob(seed: str, size: int) -> bytes:
    block = hashlib.sha256(seed.encode()).digest()
    return (block * (size // len(block) + 1))[:size]


def sample_tree() -> dict:
    return {
        "DCIM": {
            "Camera": {"a.jpg": FakeFile(data=blob("a", 100_000)), "b.mp4": FakeFile(data=blob("b", 700_000))},
            "Empty": {},
        },
        "zero.dat": FakeFile(data=b""),
        "Ünï 📷.txt": FakeFile(data=b"unicode"),
    }


class Rig:
    def __init__(self, tmp: Path, tree: dict) -> None:
        self.data = tmp / "appdata"
        self.dest = tmp / "out"
        self.adapter = FakeAdapter([FakeDevice("phone", {"internal": tree}, identity="SERIAL-1")])
        self.manager = TransferManager(self.data, adapters=[self.adapter])
        self.session = self.manager.connect("phone")

    def options(self, **kwargs) -> TransferOptions:
        return TransferOptions(**{"retry_backoff": 0.0, "chunk_size": 64 * 1024, **kwargs})

    def job(self, uri: str = "android://internal/DCIM", **kwargs):
        return self.manager.create_job(self.session.resolve(uri), self.dest, self.options(**kwargs), self.session)

    def root_job(self, **kwargs):
        return self.manager.create_job(self.session.list_roots()[0], self.dest, self.options(**kwargs), self.session)

    def restart(self) -> None:
        """Simulate an application restart with the device plugged in again."""
        self.manager.close()
        self.adapter.set_connected("phone", True)
        self.manager = TransferManager(self.data, adapters=[self.adapter])
        self.session = self.manager.connect("phone")

    def files(self) -> dict[str, bytes]:
        return {p.relative_to(self.dest).as_posix(): p.read_bytes() for p in self.dest.rglob("*") if p.is_file()}

    def items(self, job) -> dict:
        return {i.relative_path: i for i in job.manifest}


@pytest.fixture
def make_rig(tmp_path):
    rigs: list[Rig] = []

    def factory(tree: dict | None = None) -> Rig:
        rig = Rig(tmp_path, sample_tree() if tree is None else tree)
        rigs.append(rig)
        return rig

    yield factory
    for rig in rigs:
        rig.manager.close()


@pytest.fixture
def rig(make_rig):
    return make_rig()
