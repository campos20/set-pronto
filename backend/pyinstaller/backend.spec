# PyInstaller spec for the Set Pronto sidecar (onedir). Build with:  pnpm build:backend
# Must be built natively on each OS/arch (PyInstaller does not cross-compile).
# ruff: noqa
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

datas = collect_data_files("set_pronto", includes=["**/*.sql", "**/*.yaml", "**/*.json"])
hiddenimports = collect_submodules("set_pronto") + collect_submodules("uvicorn")
binaries = []

# audio-separator imports its architectures by name and reads bundled JSON/YAML at run time.
# torchvision (pulled in by onnx2torch) must ship whole, native ops library included, or importing
# it fails with "operator torchvision::nms does not exist".
for package in ("audio_separator", "torchvision"):
    d, b, h = collect_all(package)
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    ["entry.py"],
    pathex=[".."],
    datas=datas,
    binaries=binaries,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "torch.utils.tensorboard"],
    # torch registers operators by inspecting Python source, so keep .py files next to the bytecode.
    module_collection_mode={"torchvision": "pyz+py"},
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="set-pronto-backend",
    # Console app: stdin/stdout pipes are the control channel with Electron (spawned with windowsHide).
    console=True,
    upx=False,
    codesign_identity=None,
)
coll = COLLECT(exe, a.binaries, a.datas, name="set-pronto-backend", upx=False)
