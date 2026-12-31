from pathlib import Path
import sys
import PySide6

src = Path(SPECPATH)
qt = Path(PySide6.__file__).parent
ffmpeg = [(str(dll), "PySide6") for pattern in ("avcodec-*.dll", "avformat-*.dll",
          "avutil-*.dll", "swresample-*.dll", "swscale-*.dll") for dll in qt.glob(pattern)]
analysis = Analysis([str(src / "framepick.py")], pathex=[str(src)], binaries=ffmpeg,
    datas=[(str(src / "assets"), "assets"), (str(src / "licenses"), "licenses")],
    hiddenimports=[], excludes=["tkinter","numpy","PyQt5","PyQt6","PySide6.QtWebEngineCore"],
    noarchive=False)
if sys.platform == "win32":
    # Qt's Windows wheels import the system ICU API. A same-named Anaconda
    # DLL on the builder's PATH exports different symbols and breaks startup.
    analysis.binaries = [entry for entry in analysis.binaries
                         if Path(entry[0]).name.lower() not in {"icuuc.dll", "icudt73.dll"}]
pyz = PYZ(analysis.pure)
exe = EXE(pyz, analysis.scripts, [], exclude_binaries=True, name="Framepick",
          console=False, icon=str(src / "assets" / "framepick.ico"), upx=False)
collect = COLLECT(exe, analysis.binaries, analysis.datas, strip=False, upx=False, name="Framepick")
