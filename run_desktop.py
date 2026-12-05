#!/usr/bin/env python3
"""Frozen-safe entry point; register the app before importing Qt or opening projects."""
if __name__ == '__main__':
    from multiprocessing import freeze_support
    freeze_support()
    import sys
    running=None
    if sys.platform=='win32' and '--smoke-test' not in sys.argv:
        from desktop.windows_lifecycle import register_running
        try:running=register_running(probe='--smoke-test' in sys.argv)
        except (RuntimeError,OSError) as error:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None,str(error),'答题卡生成器',0x40)
            raise SystemExit(1)
    session = None
    try:
        from pathlib import Path
        from desktop.storage_layout import select_layout, TempSession
        smoke = sys.argv[sys.argv.index('--smoke-test') + 1] if '--smoke-test' in sys.argv else None
        storage = select_layout(sys.executable, frozen=getattr(sys, 'frozen', False),
                                smoke=smoke, development_root=Path(__file__).resolve().parent)
        session = TempSession(storage.cache)
        from desktop.app import main
        raise SystemExit(main(running=running, storage=storage))
    except (OSError, ValueError) as error:
        if sys.platform == 'win32':
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, '无法写入软件目录，请检查磁盘和目录权限。不会改用 C 盘保存数据。\n' + str(error), '答题卡生成器', 0x10)
        raise SystemExit(1)
    finally:
        if session: session.close()
        if running:running.close()
