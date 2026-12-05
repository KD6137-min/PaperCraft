"""Independent helper: installer migration or signed-update lifecycle."""
if __name__ == '__main__':
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == '--migration':
        from desktop.legacy_migration import main
        raise SystemExit(main(sys.argv[2:]))
    from desktop.update_runner import main
    raise SystemExit(main())
