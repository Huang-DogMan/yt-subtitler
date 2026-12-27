"""Whether the Microsoft Visual C++ runtime is new enough for faster-whisper.

With an older one, loading the model ends the whole program without any error message (seen with
14.36). Programs built with newer tools need at least 14.40.
"""
import ctypes
import os
from typing import Optional, Tuple

MINIMUM = (14, 40)
OUTDATED = ("Microsoft Visual C++ is missing or too old. Search for Visual C++ Redistributable, "
            "install the x64 version from Microsoft's website, restart Windows and try again")


def installed_version() -> Optional[Tuple[int, int]]:
    """The version of the msvcp140.dll that this program gets, or None if there is none.

    Raises OSError if the version cannot be read.
    """
    try:
        library = ctypes.WinDLL("msvcp140.dll")
    except OSError:
        return None
    path = ctypes.create_unicode_buffer(32768)
    get_path = ctypes.WinDLL("kernel32", use_last_error=True).GetModuleFileNameW
    get_path.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint32]
    if not get_path(library._handle, path, len(path)):
        raise ctypes.WinError(ctypes.get_last_error())

    api = ctypes.WinDLL("version", use_last_error=True)
    size = api.GetFileVersionInfoSizeW(path, None)
    data = ctypes.create_string_buffer(size)
    info, length = ctypes.c_void_p(), ctypes.c_uint()
    if not (size and api.GetFileVersionInfoW(path, 0, size, data)
            and api.VerQueryValueW(data, "\\", ctypes.byref(info), ctypes.byref(length))):
        raise ctypes.WinError(ctypes.get_last_error())
    # VS_FIXEDFILEINFO: the third number holds the major and minor version
    version = ctypes.cast(info, ctypes.POINTER(ctypes.c_uint32))[2]
    return version >> 16, version & 0xFFFF


def is_outdated() -> bool:
    """False when the version cannot be read, so that a failed check never blocks anyone."""
    if os.name != "nt":
        return False
    try:
        version = installed_version()
    except OSError:
        return False
    return version is None or version < MINIMUM
