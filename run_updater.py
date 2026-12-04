"""Small independent updater executable: no Qt and no rendering engine."""
if __name__=='__main__':
    from desktop.update_runner import main
    raise SystemExit(main())
