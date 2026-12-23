"""Служебные команды для готовой EXE-сборки: Python на чужом ПК не нужен."""

import json, sys
from pathlib import Path
from citodesk.config import PROJECT_ROOT


def dispatch():
    if not any(a.startswith("--setup-") for a in sys.argv):
        return None
    folder = PROJECT_ROOT / ".setup"
    folder.mkdir(exist_ok=True)
    target = folder / "setup-result.json"
    try:
        from tools.setup_database import probe, read_config, initialize

        if "--setup-probe" in sys.argv:
            result = probe(read_config(PROJECT_ROOT))
        elif "--setup-initialize" in sys.argv:
            initialize(use_localdb="--use-localdb" in sys.argv)
            result = {"status": "ready"}
        elif "--setup-localdb" in sys.argv:
            from tools.localdb_setup import ensure_instance

            ensure_instance(sys.argv[sys.argv.index("--setup-localdb") + 1])
            result = {"status": "ready"}
        elif "--setup-demo" in sys.argv:
            from tools.demo_database import seed

            result = seed()
        else:
            raise ValueError("Неизвестная команда настройки.")
        target.write_text(json.dumps(result, ensure_ascii=True), encoding="utf-8")
        return 0
    except Exception as error:
        from citodesk.errors import AppError

        message = (
            str(error)
            if isinstance(error, (AppError, ValueError, RuntimeError))
            else "Не удалось настроить SQL Server. Проверьте права доступа и журнал LocalDB."
        )
        target.write_text(
            json.dumps({"status": "error", "message": message}, ensure_ascii=True),
            encoding="utf-8",
        )
        return 1
