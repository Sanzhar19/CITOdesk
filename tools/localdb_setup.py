"""Создание LocalDB с проверкой результата независимо от кода SqlLocalDB.exe."""

import argparse
import codecs
import ctypes
from dataclasses import replace
import os
from pathlib import Path
import re
import subprocess

import pyodbc

from citodesk.config import PROJECT_ROOT
from tools.setup_database import read_config, select_driver


def decode_output(data: bytes) -> str:
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        # SqlLocalDB использует ANSI-кодировку Windows, даже при chcp 65001.
        encoding = (
            f"cp{ctypes.windll.kernel32.GetACP()}" if os.name == "nt" else "cp1251"
        )
        return data.decode(encoding, errors="replace")


def native(executable: str, *arguments: str) -> str:
    process = subprocess.run(
        [executable, *arguments],
        capture_output=True,
        timeout=90,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    output = "\n".join(
        decode_output(data).strip() for data in (process.stdout, process.stderr) if data
    )
    if output and (not arguments or arguments[0] != "info"):
        print(output, flush=True)
    if process.returncode:
        raise RuntimeError(f"SqlLocalDB завершился с кодом {process.returncode}.")
    return output


def ensure_instance(executable: str, instance: str = "CITOdesk") -> None:
    # Команда info <имя> возвращает 0 даже для отсутствующего экземпляра.
    # Вместо её кода анализируем полный список имён без зависимости от языка.
    names = native(executable, "info").splitlines()
    if instance.casefold() not in {name.strip().casefold() for name in names}:
        native(executable, "create", instance)
        names = native(executable, "info").splitlines()
        if instance.casefold() not in {name.strip().casefold() for name in names}:
            raise RuntimeError(
                "LocalDB не создал экземпляр. Исходное сообщение находится выше."
            )
    native(executable, "start", instance)
    info = native(executable, "info", instance)
    pipe = re.search(
        re.escape(r"np:\\.\pipe\LOCALDB#") + r"\S+", info, flags=re.IGNORECASE
    )
    if pipe is None:
        # ODBC с (localdb) повторно запускает упавший процесс. После неудачного
        # start этого не делаем: не создаём вторую цепочку аварийных окон SQL.
        if info:
            print(info, flush=True)
        raise RuntimeError(
            "LocalDB не сообщил канал запущенного процесса. Повторный запуск не выполняется."
        )
    selected = select_driver(read_config(PROJECT_ROOT), pyodbc.drivers())
    if selected is None:
        raise RuntimeError("Для проверки LocalDB нужен ODBC Driver 17 или 18.")
    config = replace(
        selected,
        server=pipe.group(0),
        database="master",
        auth="windows",
        user="",
        password="",
        encrypt="no",
        trust_server_certificate="yes",
    )
    # Проверяется локальный именованный канал с Windows-аутентификацией.
    # LocalDB не поддерживает TLS на прямом named pipe; настройки внешнего
    # сервера и шифрования в .env этим не изменяются.
    try:
        connection = pyodbc.connect(
            config.connection_string(), timeout=15, autocommit=True
        )
        connection.close()
    except pyodbc.Error:
        raise RuntimeError(
            "Экземпляр LocalDB не принимает подключения. Проверьте исходное сообщение SqlLocalDB и журнал ниже."
        ) from None
    print("LocalDB: реальное подключение к master успешно.", flush=True)


def print_error_log(instance: str) -> None:
    log = (
        Path(os.environ.get("LOCALAPPDATA", ""))
        / "Microsoft/Microsoft SQL Server Local DB/Instances"
        / instance
        / "error.log"
    )
    if not log.is_file():
        return
    try:
        raw = log.read_bytes()
        text = decode_output(raw)
        folder = PROJECT_ROOT / ".setup"
        folder.mkdir(exist_ok=True)
        (folder / "localdb-error.log").write_bytes(raw)
        print("Подробный журнал сохранён: .setup/localdb-error.log")
        if "misaligned log IOs" in text:
            print(
                "В журнале есть ошибка выравнивания дискового ввода-вывода (misaligned log IOs)."
            )
            print(
                "Возможна несовместимость SQL Server с размером сектора SSD. Это нужно проверить:"
            )
            print(
                "откройте CMD от имени администратора в папке проекта и выполните install.cmd -CheckDisk."
            )
            print(
                "Проверка только читает параметры диска. Порядок действий: docs/INSTALLATION.md."
            )
        else:
            relevant = [
                line
                for line in text.splitlines()[-80:]
                if re.search(r"error:|failed|cannot|unable", line, re.IGNORECASE)
            ]
            print(
                "\n".join(relevant[-3:])
                or "Причина остановки указана в сохранённом журнале."
            )
    except OSError:
        print(f"Исходный журнал LocalDB: {log}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--executable", required=True)
    args = parser.parse_args()
    try:
        ensure_instance(args.executable)
        return 0
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as error:
        print(f"Не удалось запустить LocalDB: {error}", flush=True)
        print_error_log("CITOdesk")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
