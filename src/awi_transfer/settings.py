"""User preferences, persisted in the job database."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from .core.paths import sanitize_component
from .models import CollisionPolicy, TransferOptions, VerifyMode
from .storage import JobRepository

DEFAULT_TEMPLATE = "AWI Transfer/{device}/{date}_{time}/{root}"


@dataclass
class AppSettings:
    default_destination: str = ""
    folder_template: str = DEFAULT_TEMPLATE
    collision_policy: str = CollisionPolicy.ASK.value
    verify_mode: str = VerifyMode.STANDARD.value
    retry_count: int = 3
    chunk_size_kib: int = 1024
    preserve_timestamps: bool = True
    continue_on_error: bool = True
    warn_free_space: bool = True
    appearance: str = "dark"  # dark | light
    animations: bool = True
    log_retention_days: int = 14
    redact_diagnostics: bool = True
    auto_preview_mib: int = 25
    video_preview_mib: int = 300
    #: Set once the user has saved the transfer settings; Start transfer requires it.
    transfer_settings_confirmed: bool = False

    @classmethod
    def load(cls, repo: JobRepository) -> AppSettings:
        defaults = cls()
        values = {
            k: v
            for k, v in repo.get_settings().items()
            if k in cls.__dataclass_fields__ and type(v) is type(getattr(defaults, k))
        }
        return cls(**values)

    def save(self, repo: JobRepository) -> None:
        repo.set_settings(asdict(self))

    def transfer_options(self) -> TransferOptions:
        return TransferOptions(
            verify=self.verify_mode,
            retry_count=max(0, self.retry_count),
            chunk_size=min(16384, max(4, self.chunk_size_kib)) * 1024,
            collision_policy=self.collision_policy,
            preserve_timestamps=self.preserve_timestamps,
            continue_on_error=self.continue_on_error,
        )


def apply_folder_template(base: Path, template: str, *, device: str, root: str, when: datetime | None = None) -> Path:
    """Expand {device} {date} {time} {root}. Each resulting component is sanitised."""
    when = when or datetime.now()
    values = {
        "{device}": device,
        "{date}": when.strftime("%Y-%m-%d"),
        "{time}": when.strftime("%H%M"),
        "{root}": root,
    }
    result = Path(base)
    for segment in template.replace("\\", "/").split("/"):
        for placeholder, value in values.items():
            segment = segment.replace(placeholder, value.replace("/", "_").replace("\\", "_"))
        if segment.strip() and segment not in (".", ".."):
            result /= sanitize_component(segment.strip())
    return result
