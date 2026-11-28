"""The Windows "Select Folder" dialog, including phones under This PC.

Qt's folder dialog only returns drive paths. A phone folder has none, so this uses
IFileOpenDialog without FOS_FORCEFILESYSTEM and reads the name File Explorer shows.
Must be called on the UI (single-threaded apartment) thread.
"""

from __future__ import annotations

import ctypes
import sys
from typing import Any

import comtypes

_CLSID_FILE_OPEN_DIALOG = "{DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7}"
_IID_FILE_OPEN_DIALOG = "{D57C7288-D4AD-4768-BE02-9D969532D960}"
_FOS_NOCHANGEDIR = 0x8
_FOS_PICKFOLDERS = 0x20
_FOS_PATHMUSTEXIST = 0x800
_SIGDN_FILESYSPATH = 0x80058000
_SIGDN_DESKTOPABSOLUTEEDITING = 0x8004C000
_CANCELLED = 0x800704C7
_CSIDL_DRIVES = 0x11  # "This PC"

# vtable slots
_RELEASE, _SHOW, _SET_OPTIONS, _GET_OPTIONS, _SET_FOLDER, _SET_TITLE, _GET_RESULT = 2, 3, 9, 10, 12, 17, 20
_ITEM_GET_DISPLAY_NAME = 5


def _method(pointer: ctypes.c_void_p, slot: int, *argument_types: Any) -> Any:
    table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    prototype = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argument_types)
    function = prototype(table[slot])
    return lambda *arguments: function(pointer, *arguments)


def _check(result: int) -> None:
    if result < 0:
        raise OSError(f"folder dialog failed: 0x{result & 0xFFFFFFFF:08X}")


def _create_dialog() -> ctypes.c_void_p:
    try:
        comtypes.CoInitialize()
    except OSError:
        pass
    pointer = ctypes.c_void_p()
    clsid, iid = comtypes.GUID(_CLSID_FILE_OPEN_DIALOG), comtypes.GUID(_IID_FILE_OPEN_DIALOG)
    ole32 = ctypes.windll.ole32
    _check(ole32.CoCreateInstance(ctypes.byref(clsid), None, 1, ctypes.byref(iid), ctypes.byref(pointer)))
    return pointer


def _start_in_this_pc(dialog: ctypes.c_void_p) -> None:
    """Open at This PC so that phones and drives are immediately visible."""
    shell32 = ctypes.windll.shell32
    id_list, item = ctypes.c_void_p(), ctypes.c_void_p()
    if shell32.SHGetSpecialFolderLocation(None, _CSIDL_DRIVES, ctypes.byref(id_list)) < 0:
        return
    try:
        iid = comtypes.GUID("{43826D1E-E718-42EE-BC55-A1E261C37BFE}")  # IShellItem
        if shell32.SHCreateItemFromIDList(id_list, ctypes.byref(iid), ctypes.byref(item)) >= 0:
            _method(dialog, _SET_FOLDER, ctypes.c_void_p)(item)
            _method(item, _RELEASE)()
    finally:
        ctypes.windll.ole32.CoTaskMemFree(id_list)


def _display_name(item: ctypes.c_void_p, form: int) -> str | None:
    text = ctypes.c_void_p()
    get = _method(item, _ITEM_GET_DISPLAY_NAME, ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p))
    if get(form, ctypes.byref(text)) < 0 or not text.value:
        return None
    try:
        return ctypes.wstring_at(text.value)
    finally:
        ctypes.windll.ole32.CoTaskMemFree(text)


def prepare_dialog(title: str) -> ctypes.c_void_p:
    """Create and configure the dialog without showing it (separate so that it can be tested)."""
    dialog = _create_dialog()
    options = ctypes.c_uint32()
    _check(_method(dialog, _GET_OPTIONS, ctypes.POINTER(ctypes.c_uint32))(ctypes.byref(options)))
    wanted = options.value | _FOS_PICKFOLDERS | _FOS_NOCHANGEDIR | _FOS_PATHMUSTEXIST
    _check(_method(dialog, _SET_OPTIONS, ctypes.c_uint32)(wanted))
    _check(_method(dialog, _SET_TITLE, ctypes.c_wchar_p)(title))
    _start_in_this_pc(dialog)
    return dialog


def release(pointer: ctypes.c_void_p) -> None:
    _method(pointer, _RELEASE)()


def pick_folder(owner_window: int, title: str) -> str | None:
    """A drive path, or a "This PC\\Device\\Folder" string. None if cancelled."""
    if sys.platform != "win32":
        return None
    dialog = prepare_dialog(title)
    try:
        result = _method(dialog, _SHOW, ctypes.c_void_p)(owner_window)
        if result & 0xFFFFFFFF == _CANCELLED:
            return None
        _check(result)
        item = ctypes.c_void_p()
        _check(_method(dialog, _GET_RESULT, ctypes.POINTER(ctypes.c_void_p))(ctypes.byref(item)))
        try:
            return _display_name(item, _SIGDN_FILESYSPATH) or _display_name(item, _SIGDN_DESKTOPABSOLUTEEDITING)
        finally:
            release(item)
    finally:
        release(dialog)
