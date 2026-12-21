"""Read the Windows clipboard on demand. No polling at import time."""


def _clipboard_sequence():
    import ctypes
    return ctypes.windll.user32.GetClipboardSequenceNumber() & 0xFFFFFFFF


def get_clipboard_text():
    import ctypes
    from ctypes import wintypes
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    user32.GetClipboardData.restype = wintypes.HANDLE
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = wintypes.LPVOID
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    if not user32.OpenClipboard(None):
        return None  # Busy. Leave the sequence unconsumed so the monitor can retry.
    try:
        if not user32.IsClipboardFormatAvailable(13):
            return ""
        h = user32.GetClipboardData(13)  # CF_UNICODETEXT
        if not h:
            return None
        p = kernel32.GlobalLock(h)
        if not p:
            return None
        try:
            return ctypes.wstring_at(p)
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()
