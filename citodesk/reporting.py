"""Экспорт выбранного периода. Результат формируется из сохранённых операций."""

import csv, io, html
from pathlib import Path

from citodesk.operations import INVOICE_STATUSES


def csv_bytes(report):
    output = io.StringIO(newline="")
    writer = csv.writer(output, delimiter=";")
    writer.writerow(["CITOdesk", str(report["start"]), str(report["end"])])
    writer.writerow(
        [
            "Выручка",
            str(report["total"]),
            "Страховка",
            str(report["insurance"]),
            "Наличные",
            str(report["cash"]),
        ]
    )
    writer.writerow(
        ["Чек", "Дата", "Пациент", "Врач", "Всего", "Страховка", "Наличные", "Статус"]
    )
    for row in report["invoices"]:
        row = dict(row, status=INVOICE_STATUSES.get(row["status"], row["status"]))
        values = [
            row[k]
            for k in (
                "id",
                "created_at",
                "patient_name",
                "doctor_name",
                "total",
                "insurance",
                "cash",
                "status",
            )
        ]
        # Spreadsheet formula injection protection applies to text cells only.
        writer.writerow(
            [
                "'" + v if isinstance(v, str) and v[:1] in "=+-@\t\r" else v
                for v in values
            ]
        )
    return output.getvalue().encode("utf-8-sig")


def html_text(report):
    esc = lambda x: html.escape(str(x))
    body = []
    for r in report["invoices"]:
        r = dict(r, status=INVOICE_STATUSES.get(r["status"], r["status"]))
        body.append(
            "<tr>"
            + "".join(
                "<td>" + esc(r[k]) + "</td>"
                for k in (
                    "id",
                    "created_at",
                    "patient_name",
                    "doctor_name",
                    "total",
                    "insurance",
                    "cash",
                    "status",
                )
            )
            + "</tr>"
        )
    return f"""<!doctype html><html lang="ru"><meta charset="utf-8"><title>Отчёт CITOdesk</title>
    <style>body{{font:11pt Arial;color:#202735}}table{{border-collapse:collapse;width:100%}}td,th{{border:1px solid #ccc;padding:5px}}th{{background:#f0f2f5}}</style>
    <h1>CITOdesk — отчёт центра</h1><p>Период: {esc(report["start"])} — {esc(report["end"])}</p>
    <p>Выручка: {esc(report["total"])} ₸; страховка: {esc(report["insurance"])} ₸; наличные: {esc(report["cash"])} ₸.</p>
    <p>Завершено приёмов: {report["completed"]}; отменено: {report["cancelled"]}. Возвращённые чеки исключены из выручки.</p>
    <table><tr><th>Чек</th><th>Дата</th><th>Пациент</th><th>Врач</th><th>Всего</th><th>Страховка</th><th>Наличные</th><th>Статус</th></tr>{"".join(body)}</table>
    <p>Сформировал: {esc(report["author"])}. Наличные — запись принятой оплаты, без подключения к банку.</p></html>"""


def export_report(report, path):
    target = Path(path)
    if target.suffix.lower() == ".csv":
        target.write_bytes(csv_bytes(report))
    elif target.suffix.lower() == ".html":
        target.write_text(html_text(report), encoding="utf-8")
    elif target.suffix.lower() == ".pdf":
        from PySide6.QtGui import QTextDocument, QPageSize
        from PySide6.QtPrintSupport import QPrinter

        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        printer.setOutputFileName(str(target))
        document = QTextDocument()
        document.setHtml(html_text(report))
        document.print_(printer)
        if not target.is_file() or target.stat().st_size < 100:
            raise OSError("PDF не был сохранён.")
    else:
        raise ValueError("Выберите формат CSV, HTML или PDF.")
