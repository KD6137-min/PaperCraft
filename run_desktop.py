#!/usr/bin/env python3
"""Frozen-safe entry point; register the app before importing Qt or opening projects."""
if __name__ == '__main__':
    from multiprocessing import freeze_support
    freeze_support()
    import sys
    running=None
    if sys.platform=='win32':
        from desktop.windows_lifecycle import register_running
        try:running=register_running(probe='--smoke-test' in sys.argv)
        except (RuntimeError,OSError) as error:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None,str(error),'答题卡生成器',0x40)
            raise SystemExit(1)
    try:
        from desktop.app import main
        raise SystemExit(main(running=running))
    finally:
        if running:running.close()
