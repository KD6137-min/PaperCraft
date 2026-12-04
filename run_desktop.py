#!/usr/bin/env python3
"""Frozen-safe entry point: workers must not create another GUI window."""
if __name__ == '__main__':
    from multiprocessing import freeze_support
    freeze_support()
    from desktop.app import main
    raise SystemExit(main())
