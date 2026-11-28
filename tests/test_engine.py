from __future__ import annotations

import hashlib
import threading
import tracemalloc

import pytest

from awi_transfer import CollisionPolicy, ErrorCode, ItemState, JobState, TransferError
from awi_transfer.adapters.fake import FakeFile, SimulatedCrash
from awi_transfer.core import runner as runner_module
from conftest import blob


def parts(rig):
    return list(rig.dest.rglob("*.awipart"))


def test_nested_copy_preserves_tree_and_hashes(rig):
    job = rig.job()
    summary = job.plan()
    assert (summary.files, summary.folders, summary.known_bytes) == (2, 3, 800_000)
    result = job.run()
    assert result.status is JobState.COMPLETED
    assert rig.files() == {"DCIM/Camera/a.jpg": blob("a", 100_000), "DCIM/Camera/b.mp4": blob("b", 700_000)}
    assert (rig.dest / "DCIM" / "Empty").is_dir()
    item = rig.items(job)["DCIM/Camera/a.jpg"]
    assert item.sha256 == hashlib.sha256(blob("a", 100_000)).hexdigest()
    assert (rig.dest / "DCIM/Camera/a.jpg").stat().st_mtime == pytest.approx(1_700_000_000, abs=2)
    assert not parts(rig)


def test_zero_byte_and_unicode(rig):
    result = rig.root_job().run()
    assert result.status is JobState.COMPLETED
    assert rig.files()["Internal/zero.dat"] == b""
    assert rig.files()["Internal/Ünï 📷.txt"] == b"unicode"


def test_many_small_files(make_rig):
    tree = {f"d{i}": {"sub": {f"f{j}.txt": FakeFile(data=f"{i}-{j}".encode()) for j in range(100)}} for i in range(20)}
    rig = make_rig(tree)
    result = rig.root_job().run()
    detail = [(i.relative_path, i.error_code, i.error_message, i.retries) for i in result.failures[:5]]
    events = [e["message"] for e in rig.manager.repository.events(result.job_id, 100000) if e["level"] != "info"][:5]
    assert result.status is JobState.COMPLETED and result.counts["VERIFIED"] == 2000, (result.summary, detail, events)
    assert len(rig.files()) == 2000


def test_transient_error_is_retried(rig):
    rig.adapter.inject("DCIM/Camera/b.mp4", "transient", after_bytes=200_000, times=2)
    job = rig.job()
    result = job.run()
    assert result.status is JobState.COMPLETED
    assert rig.items(job)["DCIM/Camera/b.mp4"].retries == 2
    assert rig.files()["DCIM/Camera/b.mp4"] == blob("b", 700_000)


def test_permanent_error_reported_and_others_continue(rig):
    rig.adapter.inject("DCIM/Camera/a.jpg", "denied", times=-1)
    job = rig.job()
    result = job.run()
    assert result.status is JobState.COMPLETED_WITH_ERRORS
    assert result.counts["VERIFIED"] == 1 and result.counts["FAILED"] == 1
    assert result.failures[0].error_code == ErrorCode.SOURCE_ACCESS_DENIED
    assert "DCIM/Camera/a.jpg" not in rig.files() and not parts(rig)
    rig.adapter.faults.clear()
    assert job.retry_failed() == 1
    assert job.run().status is JobState.COMPLETED


def test_short_read_never_committed(rig):
    rig.adapter.inject("DCIM/Camera/b.mp4", "short", after_bytes=1000, times=-1)
    result = rig.job(retry_count=1).run()
    assert result.failures[0].error_code == ErrorCode.VERIFY_SIZE_MISMATCH
    assert "DCIM/Camera/b.mp4" not in rig.files() and not parts(rig)


def test_corrupt_destination_blocks_commit(rig, monkeypatch):
    monkeypatch.setattr(runner_module, "sha256_file", lambda *a, **k: "0" * 64)
    result = rig.job(retry_count=1).run()
    assert result.counts["FAILED"] == 2 and result.counts["VERIFIED"] == 0
    assert rig.files() == {}


def test_disconnect_then_resume_without_recopy(rig):
    rig.adapter.inject("DCIM/Camera/b.mp4", "disconnect", after_bytes=300_000)
    job = rig.job()
    result = job.run()
    assert result.status is JobState.INTERRUPTED
    assert "DCIM/Camera/b.mp4" not in rig.files() and not parts(rig)
    rig.restart()
    job = rig.manager.load_job(job.job_id, rig.session)
    assert job.run().status is JobState.COMPLETED
    assert rig.adapter.read_log.count("DCIM/Camera/a.jpg") == 1


def test_disconnect_during_enumeration(rig):
    rig.adapter.inject("enum:DCIM/Camera", "disconnect")
    job = rig.job()
    assert job.run().status is JobState.INTERRUPTED
    assert not job.record.planned
    rig.restart()
    assert rig.manager.load_job(job.job_id, rig.session).run().status is JobState.COMPLETED


def test_unlistable_folder_is_reported_and_can_be_retried(rig):
    rig.adapter.inject("enum:DCIM/Camera", "denied", times=1)
    job = rig.job()
    assert job.run().status is JobState.COMPLETED_WITH_ERRORS
    assert job.retry_failed() == 1
    assert job.run().status is JobState.COMPLETED
    assert len(rig.files()) == 2


@pytest.mark.parametrize("fraction", [0.01, 0.5, 0.99])
def test_forced_crash_leaves_no_false_verified(rig, fraction):
    rig.adapter.inject("DCIM/Camera/b.mp4", "crash", after_bytes=int(700_000 * fraction))
    job = rig.job()
    with pytest.raises(SimulatedCrash):
        job.run()
    assert parts(rig), "a killed process leaves its partial file behind"
    assert not (rig.dest / "DCIM/Camera/b.mp4").exists()
    rig.restart()
    assert rig.manager.recover_interrupted_jobs() == [job.job_id]
    job = rig.manager.load_job(job.job_id, rig.session)
    assert job.state is JobState.INTERRUPTED and not parts(rig)
    assert rig.items(job)["DCIM/Camera/b.mp4"].state is ItemState.INTERRUPTED
    assert job.run().status is JobState.COMPLETED
    assert rig.adapter.read_log.count("DCIM/Camera/a.jpg") == 1


def test_crash_between_rename_and_journal(rig, monkeypatch):
    original = runner_module.TransferRunner._commit

    def commit_then_die(self, *args):
        original(self, *args)
        raise SimulatedCrash()

    monkeypatch.setattr(runner_module.TransferRunner, "_commit", commit_then_die)
    job = rig.job()
    with pytest.raises(SimulatedCrash):
        job.run()
    monkeypatch.undo()
    rig.restart()
    rig.manager.recover_interrupted_jobs()
    job = rig.manager.load_job(job.job_id, rig.session)
    assert job.result().counts["VERIFIED"] == 1
    assert job.run().status is JobState.COMPLETED
    assert len(rig.adapter.read_log) == 2


def test_disk_full_stops_job_and_keeps_verified(rig, monkeypatch):
    real_fsync = runner_module.os.fsync
    calls = []

    def fsync(fd):
        calls.append(fd)
        if len(calls) == 2:
            raise OSError(28, "No space left on device")
        real_fsync(fd)

    monkeypatch.setattr(runner_module.os, "fsync", fsync)
    job = rig.job()
    result = job.run()
    assert result.status is JobState.PAUSED
    assert result.counts["VERIFIED"] == 1 and result.counts["INTERRUPTED"] == 1
    assert len(rig.files()) == 1 and not parts(rig)
    assert job.run().status is JobState.COMPLETED


def test_insufficient_space_blocks_start(rig, monkeypatch):
    monkeypatch.setattr("awi_transfer.manager.free_space", lambda _: 10)
    job = rig.job()
    with pytest.raises(TransferError) as caught:
        job.run()
    assert caught.value.code is ErrorCode.INSUFFICIENT_SPACE
    assert rig.files() == {}


@pytest.mark.parametrize(
    ("policy", "expected"),
    [
        (CollisionPolicy.ASK, {"a.jpg": b"mine"}),
        (CollisionPolicy.SKIP, {"a.jpg": b"mine"}),
        (CollisionPolicy.OVERWRITE, {"a.jpg": blob("a", 100_000)}),
        (CollisionPolicy.RENAME, {"a.jpg": b"mine", "a (2).jpg": blob("a", 100_000)}),
    ],
)
def test_collision_policies(rig, policy, expected):
    folder = rig.dest / "Camera"
    folder.mkdir(parents=True)
    (folder / "a.jpg").write_bytes(b"mine")
    job = rig.job("android://internal/DCIM/Camera", collision_policy=policy)
    assert job.plan().existing_conflicts == 1
    assert job.run().status is JobState.COMPLETED
    actual = {p.name: p.read_bytes() for p in folder.iterdir() if p.name != "b.mp4"}
    assert actual == expected


def test_ask_uses_resolver(rig):
    (rig.dest / "Camera").mkdir(parents=True)
    (rig.dest / "Camera" / "a.jpg").write_bytes(b"mine")
    job = rig.job("android://internal/DCIM/Camera")
    asked = []
    job.collision_resolver = lambda item, path: asked.append(path) or CollisionPolicy.OVERWRITE
    job.run()
    assert len(asked) == 1 and (rig.dest / "Camera" / "a.jpg").read_bytes() == blob("a", 100_000)


def test_file_appearing_during_copy_is_not_overwritten(rig, monkeypatch):
    original = runner_module.TransferRunner._commit
    done = []

    def racing(self, part, final, overwrite):
        if not done:
            done.append(final)
            with open(final, "wb") as handle:
                handle.write(b"someone else")
        original(self, part, final, overwrite)

    monkeypatch.setattr(runner_module.TransferRunner, "_commit", racing)
    result = rig.job("android://internal/DCIM/Camera").run()
    assert result.counts["SKIPPED"] == 1
    with open(done[0], "rb") as handle:
        assert handle.read() == b"someone else"


def test_modified_destination_is_detected(rig):
    job = rig.job()
    job.run()
    (rig.dest / "DCIM/Camera/a.jpg").write_bytes(b"x" * 100_000)
    (rig.dest / "DCIM/Camera/b.mp4").unlink()
    statuses = {r.relative_path: r.status for r in job.compare_destination()}
    assert statuses == {"DCIM/Camera/a.jpg": "hash_mismatch", "DCIM/Camera/b.mp4": "missing"}
    assert job.result().counts["VERIFIED"] == 2, "comparison must not modify the journal"
    result = job.run()
    assert result.status is JobState.COMPLETED_WITH_ERRORS and result.counts["NEEDS_RECHECK"] == 2


def test_source_change_is_flagged_then_accepted(rig):
    job = rig.job()
    job.plan()
    rig.adapter.devices["phone"].roots["internal"]["DCIM"]["Camera"]["a.jpg"] = FakeFile(data=b"new version")
    result = job.run()
    assert result.failures[0].error_code == ErrorCode.SOURCE_CHANGED
    job.retry_failed()
    assert job.run().status is JobState.COMPLETED
    assert rig.files()["DCIM/Camera/a.jpg"] == b"new version"


def test_unavailable_original_is_not_success(make_rig):
    rig = make_rig({"cloud.heic": FakeFile(data=b"x", available=False, unavailable_reason="cloud only")})
    result = rig.root_job().run()
    assert result.status is JobState.COMPLETED_WITH_ERRORS and result.counts["UNAVAILABLE"] == 1


def test_unknown_size_is_not_fabricated(make_rig):
    rig = make_rig({"u.bin": FakeFile(data=b"12345", reported_size=None)})
    job = rig.root_job()
    summary = job.plan()
    assert summary.unknown_size_files == 1 and summary.is_estimate
    assert job.run().status is JobState.COMPLETED


def test_different_device_is_refused(rig):
    job = rig.job()
    job.plan()
    rig.adapter.devices["phone"].identity = "SERIAL-OTHER"
    rig.restart()
    job = rig.manager.load_job(job.job_id, rig.session)
    with pytest.raises(TransferError) as caught:
        job.run()
    assert caught.value.code is ErrorCode.DEVICE_IDENTITY_MISMATCH
    assert job.run(confirm_identity=True).status is JobState.COMPLETED


def test_cancel_removes_partial_and_is_resumable(rig):
    rig.adapter.chunk_limit = 4096
    job = rig.job()
    job.on_progress(lambda p: job.cancel() if p.current_file.endswith("b.mp4") else None)
    result = job.run()
    assert result.status is JobState.CANCELLED
    assert list(rig.files()) == ["DCIM/Camera/a.jpg"] and not parts(rig)
    rig.restart()
    assert rig.manager.load_job(job.job_id, rig.session).run().status is JobState.COMPLETED


def test_pause_and_resume_at_boundary(rig):
    job = rig.job()
    paused = threading.Event()
    job.events.subscribe(lambda e: paused.set() if e.data.get("state") == "PAUSED" else None)
    job.pause()
    # run() resets the token, so request the pause from the first running event.
    job.events.subscribe(lambda e: job.pause() if e.data.get("state") == "RUNNING" and not paused.is_set() else None)
    results = []
    worker = threading.Thread(target=lambda: results.append(job.run()))
    worker.start()
    assert paused.wait(5)
    assert rig.files() == {}
    job.resume()
    worker.join(10)
    assert results[0].status is JobState.COMPLETED


def test_same_job_cannot_run_twice(rig):
    job = rig.job()
    errors = []

    def second(_):
        if not errors:
            try:
                rig.manager.load_job(job.job_id, rig.session).run()
            except TransferError as exc:
                errors.append(exc.code)

    job.on_progress(second)
    job.run()
    assert errors == [ErrorCode.JOB_BUSY]


def test_two_jobs_same_destination_no_silent_overwrite(rig):
    first, second = rig.job(), rig.job()
    threads = [threading.Thread(target=j.run) for j in (first, second)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert rig.files() == {"DCIM/Camera/a.jpg": blob("a", 100_000), "DCIM/Camera/b.mp4": blob("b", 700_000)}
    verified = first.result().counts["VERIFIED"] + second.result().counts["VERIFIED"]
    assert verified == 2 and not parts(rig)


def test_high_assurance_rereads_source(rig):
    assert rig.job(verify="high").run().status is JobState.COMPLETED
    assert rig.adapter.read_log.count("DCIM/Camera/a.jpg") == 2


def test_large_file_memory_is_bounded(make_rig):
    rig = make_rig({"big.bin": FakeFile(size=128 * 1024 * 1024)})
    job = rig.root_job(chunk_size=1024 * 1024)
    tracemalloc.start()
    result = job.run()
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert result.status is JobState.COMPLETED
    assert peak < 20 * 1024 * 1024


def test_overlapping_selection_is_copied_once(rig):
    picks = [rig.session.resolve("android://internal/DCIM"), rig.session.resolve("android://internal/DCIM/Camera")]
    job = rig.manager.create_job(picks, rig.dest, rig.options(), rig.session)
    assert job.plan().files == 2
    job.run()
    assert sorted(rig.files()) == ["DCIM/Camera/a.jpg", "DCIM/Camera/b.mp4"]


def test_duplicate_and_hostile_names(make_rig):
    names = [
        "a.txt",
        "A.TXT",
        "a.txt\x001",
        "CON",
        "nul.txt",
        "..",
        "x:stream",
        "dot.",
        "sp ",
        "..\\..\\evil",
        "q?.txt",
    ]
    rig = make_rig({n: FakeFile(data=n.encode()) for n in names})
    result = rig.root_job().run()
    assert result.status is JobState.COMPLETED
    written = rig.files()
    assert len(written) == len(names)
    assert all(path.startswith("Internal/") and path.count("/") == 1 for path in written)
    assert sorted(written.values()) == sorted(n.encode() for n in names)


@pytest.mark.parametrize(("blocked_attempts", "verified"), [(3, 2), (1000, 0)])
def test_briefly_locked_file_is_committed(rig, monkeypatch, blocked_attempts, verified):
    """A scanner holding the new file must not fail it; a lasting denial still must."""
    monkeypatch.setattr(runner_module, "COMMIT_RETRY_DELAYS", (0, 0, 0, 0, 0))
    real = runner_module.os.rename
    attempts: dict[str, int] = {}

    def rename(source, target):
        attempts[source] = attempts.get(source, 0) + 1
        if attempts[source] <= blocked_attempts:
            raise PermissionError(13, "Access is denied")
        real(source, target)

    monkeypatch.setattr(runner_module.os, "rename", rename)
    result = rig.job("android://internal/DCIM/Camera").run()
    assert result.counts["VERIFIED"] == verified
    assert len(rig.files()) == verified and not parts(rig)
