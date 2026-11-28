"""Minimal SDK integration using the simulated device (no phone, no GUI).

Run from the project folder:  .venv\\Scripts\\python.exe examples\\basic_copy.py
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))  # not needed once installed

from awi_transfer import TransferManager, TransferOptions  # noqa: E402
from awi_transfer.adapters.fake import FakeAdapter, FakeDevice, FakeFile  # noqa: E402

tree = {"DCIM": {"Camera": {"hello.txt": FakeFile(data=b"hello"), "big.bin": FakeFile(size=5_000_000)}}}

with tempfile.TemporaryDirectory() as temp:
    adapter = FakeAdapter([FakeDevice("demo", {"internal": tree})])
    with TransferManager(data_dir=Path(temp) / "data", adapters=[adapter]) as manager:
        with manager.connect(manager.discover_devices()[0].id) as device:
            job = manager.create_job(
                source=device.resolve("android://internal/DCIM/Camera"),
                destination=Path(temp) / "backup",
                options=TransferOptions(collision_policy="skip"),
            )
            print("Plan:", job.plan())
            result = job.run()
            print(result.summary)
            print("Report:", result.report_path)
