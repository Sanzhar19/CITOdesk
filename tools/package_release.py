"""Упаковать актуальную папку без кэшей, окружений и временных сборок."""

from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from datetime import date
import hashlib, json, platform, sys

ROOT = Path(__file__).resolve().parent.parent
if (ROOT / '_runtime' / '_runtime').exists():
    raise SystemExit('В _runtime есть повторная копия библиотек. Используйте build_release.py для копирования содержимого без вложенного _runtime.')
if not (ROOT / "CITOdesk.exe").is_file():
    raise SystemExit("Сначала соберите и скопируйте CITOdesk.exe с _runtime.")
excluded = {"СДАЧА", "Старые_версии", "tmp", ".setup", ".ruff_cache", ".venv", "__pycache__", ".git"}
manifest = {
    "application": "CITOdesk 1.0",
    "date": date.today().isoformat(),
    "platform": "Windows x64",
    "python": platform.python_version(),
    "database": "Microsoft SQL Server",
    "exe_sha256": hashlib.sha256((ROOT / "CITOdesk.exe").read_bytes()).hexdigest(),
    "source_sha256": {
        str(p.relative_to(ROOT)).replace("\\", "/"): hashlib.sha256(
            p.read_bytes()
        ).hexdigest()
        for parent in ("citodesk", "tools")
        for p in sorted((ROOT / parent).rglob("*.py"))
    },
    "private_configuration_included": False,
}
(ROOT / "build_manifest.json").write_text(
    json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
)
archive = ROOT.parent / (ROOT.name + ".zip")
count = 0
with ZipFile(archive, "w", ZIP_DEFLATED, compresslevel=9) as z:
    for p in sorted(ROOT.rglob("*")):
        relative = p.relative_to(ROOT)
        if (
            p.is_file()
            and not any(part in excluded for part in relative.parts)
            and p.suffix not in (".pyc", ".pyo", ".zip", ".mp4")
            and p.name != ".env"  # пароль почты и ключ ИИ остаются на компьютере
            and not p.name.startswith("~$")
        ):
            z.write(p, Path(ROOT.name) / relative)
            count += 1
with ZipFile(archive) as z:
    assert z.testzip() is None
print(
    json.dumps(
        {
            "archive": str(archive),
            "files": count,
            "megabytes": round(archive.stat().st_size / 1048576, 2),
        },
        ensure_ascii=True,
    )
)
