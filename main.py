"""Запуск настольной медицинской информационной системы CITOdesk."""

from citodesk.app import main

if __name__ == "__main__":
    import os, sys

    if "--demo" in sys.argv:
        from tools.demo_database import demo_name

        os.environ["MSSQL_DATABASE"] = demo_name()
    from citodesk.bootstrap import dispatch

    result = dispatch()
    raise SystemExit(main() if result is None else result)
