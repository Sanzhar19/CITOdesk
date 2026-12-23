"""python tools/build_release.py. Сборка в одну папку: быстрый запуск без распаковки EXE."""

from pathlib import Path
import subprocess, sys

ROOT = Path(__file__).resolve().parent.parent
work = ROOT / "tmp/build"
dist = ROOT / "tmp/dist"
work.mkdir(parents=True, exist_ok=True)
spec = work / "CITOdesk.spec"
spec.write_text(
    f"""
root={str(ROOT)!r}
a=Analysis([root+'/main.py'],pathex=[root],binaries=[],
 datas=[(root+'/citodesk/ui/theme.qss','citodesk/ui'),(root+'/citodesk/ui/assets','citodesk/ui/assets')],
 hiddenimports=['tools.setup_database','tools.localdb_setup'],
 excludes=['PySide6.QtWebEngineCore','PySide6.QtWebEngineWidgets','PySide6.QtWebEngineQuick','PySide6.QtQml','PySide6.QtQuick','PySide6.QtPdf','tkinter','numpy','pypdf','tests'])
pyz=PYZ(a.pure)
exe=EXE(pyz,a.scripts,[],exclude_binaries=True,name='CITOdesk',console=False,contents_directory='_runtime')
collection=COLLECT(exe,a.binaries,a.datas,name='CITOdesk')
""",
    encoding="utf-8",
)
subprocess.run(
    [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--distpath",
        str(dist),
        "--workpath",
        str(work),
        str(spec),
    ],
    cwd=ROOT,
    check=True,
)
import shutil

shutil.copy2(dist / 'CITOdesk/CITOdesk.exe', ROOT / 'CITOdesk.exe')
shutil.copytree(dist / 'CITOdesk/_runtime', ROOT / '_runtime', dirs_exist_ok=True)
print(ROOT / 'CITOdesk.exe')
