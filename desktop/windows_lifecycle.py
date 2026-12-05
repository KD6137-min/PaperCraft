"""Named-mutex handshake shared by all app instances and the installer."""
import os
import ctypes
from ctypes import wintypes
from desktop.release_config import INSTALL_GATE, RUNNING_MUTEX, UPDATING_MUTEX


def kernel():
    dll=ctypes.WinDLL('kernel32',use_last_error=True)
    dll.CreateMutexW.argtypes=[ctypes.c_void_p,wintypes.BOOL,wintypes.LPCWSTR];dll.CreateMutexW.restype=wintypes.HANDLE
    dll.OpenMutexW.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.LPCWSTR];dll.OpenMutexW.restype=wintypes.HANDLE
    dll.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD];dll.WaitForSingleObject.restype=wintypes.DWORD
    dll.ReleaseMutex.argtypes=[wintypes.HANDLE];dll.CloseHandle.argtypes=[wintypes.HANDLE]
    return dll


class Mutex:
    def __init__(self,name,*,own=False):
        self.dll=kernel();self.handle=self.dll.CreateMutexW(None,False,name);self.owned=False
        if not self.handle:raise ctypes.WinError(ctypes.get_last_error())
        if own:
            self.owned=self.dll.WaitForSingleObject(self.handle,0) in (0,0x80)
            if not self.owned:self.close();raise RuntimeError('正在安装更新，请稍后重试')
    def close(self):
        if self.handle:
            if self.owned:self.dll.ReleaseMutex(self.handle)
            self.dll.CloseHandle(self.handle);self.handle=None
    def __enter__(self):return self
    def __exit__(self,*args):self.close()


def exists(name):
    dll=kernel();handle=dll.OpenMutexW(0x100000,False,name)
    if handle:dll.CloseHandle(handle);return True
    error=ctypes.get_last_error()
    if error not in (0,2):raise ctypes.WinError(error)
    return False


def register_running(*,probe=False):
    with Mutex(INSTALL_GATE,own=True):
        if not probe and exists(UPDATING_MUTEX):raise RuntimeError('答题卡正在更新，请稍后重新打开')
        return Mutex(RUNNING_MUTEX)


def register_update():
    with Mutex(INSTALL_GATE,own=True):
        if exists(RUNNING_MUTEX):raise RuntimeError('其他答题卡窗口仍在运行，本次暂不安装更新')
        if exists(UPDATING_MUTEX):raise RuntimeError('另一个更新程序正在运行')
        return Mutex(UPDATING_MUTEX)


def wait_process(pid,timeout=180000):
    dll=kernel()
    dll.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD];dll.OpenProcess.restype=wintypes.HANDLE
    handle=dll.OpenProcess(0x100000,False,pid)
    if not handle:
        if ctypes.get_last_error()==87:return
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if dll.WaitForSingleObject(handle,timeout)!=0:raise TimeoutError('答题卡尚未退出，暂不安装更新')
    finally:dll.CloseHandle(handle)


def descendant_pids(parent):
    class Entry(ctypes.Structure):
        _fields_=[('dwSize',wintypes.DWORD),('cntUsage',wintypes.DWORD),('th32ProcessID',wintypes.DWORD),
          ('th32DefaultHeapID',ctypes.c_size_t),('th32ModuleID',wintypes.DWORD),('cntThreads',wintypes.DWORD),
          ('th32ParentProcessID',wintypes.DWORD),('pcPriClassBase',wintypes.LONG),('dwFlags',wintypes.DWORD),('szExeFile',wintypes.WCHAR*260)]
    dll=kernel();dll.CreateToolhelp32Snapshot.argtypes=[wintypes.DWORD,wintypes.DWORD];dll.CreateToolhelp32Snapshot.restype=wintypes.HANDLE
    dll.Process32FirstW.argtypes=[wintypes.HANDLE,ctypes.POINTER(Entry)];dll.Process32NextW.argtypes=dll.Process32FirstW.argtypes
    snapshot=dll.CreateToolhelp32Snapshot(2,0)
    if snapshot==ctypes.c_void_p(-1).value:raise ctypes.WinError(ctypes.get_last_error())
    pairs=[];entry=Entry();entry.dwSize=ctypes.sizeof(entry)
    try:
        valid=dll.Process32FirstW(snapshot,ctypes.byref(entry))
        while valid:
            pairs.append((entry.th32ProcessID,entry.th32ParentProcessID));valid=dll.Process32NextW(snapshot,ctypes.byref(entry))
    finally:dll.CloseHandle(snapshot)
    found={parent};excluded={os.getpid()}
    parents=dict(pairs);ancestor=parents.get(os.getpid())
    while ancestor and ancestor!=parent and ancestor not in excluded:
        excluded.add(ancestor);ancestor=parents.get(ancestor)
    # Exclude the updater's own child tree; waiting on ourselves would never finish.
    for _ in range(16):
        excluded|={pid for pid,ppid in pairs if ppid in excluded}
        added={pid for pid,ppid in pairs if ppid in found and pid not in excluded}
        if added<=found:break
        found|=added
    return sorted(found-excluded)
