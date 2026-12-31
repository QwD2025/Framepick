import ctypes
from ctypes import wintypes


def select_in_explorer(path):
    shell = ctypes.windll.shell32
    ole = ctypes.windll.ole32
    shell.ILCreateFromPathW.argtypes = [wintypes.LPCWSTR]
    shell.ILCreateFromPathW.restype = ctypes.c_void_p
    shell.SHOpenFolderAndSelectItems.argtypes = [ctypes.c_void_p, wintypes.UINT,
                                                 ctypes.c_void_p, wintypes.DWORD]
    shell.SHOpenFolderAndSelectItems.restype = ctypes.c_long
    ole.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    initialized = ole.CoInitialize(None)
    pidl = None
    try:
        pidl = shell.ILCreateFromPathW(str(path))
        if not pidl or shell.SHOpenFolderAndSelectItems(pidl,0,None,0) < 0:
            raise OSError("无法在资源管理器中选中此文件")
    finally:
        if pidl:
            ole.CoTaskMemFree(pidl)
        if initialized in (0,1):
            ole.CoUninitialize()

