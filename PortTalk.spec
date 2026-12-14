from pathlib import Path

root = Path(SPECPATH)
icon_path = root / "build" / "porttalk.ico"
icon_str = str(icon_path) if icon_path.is_file() else None

a_server = Analysis(
    [str(root / "porttalk_server.py")],
    pathex=[str(root)],
    binaries=[],
    datas=[
        (str(root / "web"), "web"),
        (str(root / "tools" / "cloudflared.exe"), "tools"),
    ],
    hiddenimports=["server", "web_bridge", "auth_store", "crypto_utils", "qr_utils"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz_server = PYZ(a_server.pure)

exe_server = EXE(
    pyz_server,
    a_server.scripts,
    [],
    exclude_binaries=True,
    name="PortTalk-Server",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    icon=icon_str,
)

a_web = Analysis(
    [str(root / "porttalk_web.py")],
    pathex=[str(root)],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz_web = PYZ(a_web.pure)

exe_web = EXE(
    pyz_web,
    a_web.scripts,
    [],
    exclude_binaries=True,
    name="PortTalk-Web",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=icon_str,
)

coll = COLLECT(
    exe_server,
    a_server.binaries,
    a_server.datas,
    exe_web,
    a_web.binaries,
    a_web.datas,
    strip=False,
    upx=False,
    name="PortTalk-Portable",
)
