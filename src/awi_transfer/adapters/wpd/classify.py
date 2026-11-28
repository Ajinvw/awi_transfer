"""Pure device classification (testable without Windows)."""

from __future__ import annotations

import re

from ...models import DeviceKind
from . import constants as c

_ANDROID_MAKERS = (
    "google", "samsung", "xiaomi", "redmi", "oneplus", "motorola", "sony", "huawei", "honor", "oppo", "vivo",
    "realme", "nokia", "hmd", "asus", "lenovo", "zte", "lg electronics", "htc", "nothing", "android",
)  # fmt: skip


def classify_device(pnp_id: str, manufacturer: str, protocol: str, name: str) -> DeviceKind:
    lowered = pnp_id.lower()
    if "usbstor" in lowered or "wpdbusenum" in lowered:
        return DeviceKind.UNSUPPORTED
    match = re.search(r"vid_([0-9a-f]{4})", lowered)
    vendor = match.group(1).upper() if match else ""
    text = f"{manufacturer} {name}".lower()
    if vendor == c.VID_APPLE or "apple" in text or "iphone" in text or "ipad" in text:
        return DeviceKind.IPHONE
    is_mtp = protocol.upper().startswith("MTP")
    if "android" in text or (vendor in c.ANDROID_VENDOR_IDS and (is_mtp or not protocol)):
        return DeviceKind.ANDROID
    if is_mtp and any(maker in text for maker in _ANDROID_MAKERS):
        return DeviceKind.ANDROID
    return DeviceKind.UNKNOWN
