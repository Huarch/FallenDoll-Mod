# Build and verification

Requires Python 3 on Windows. Runtime Lua source is `package/fd_skip_startup/Scripts/main.lua`.

```powershell
python -m pip install -r requirements-dev.txt
python verify_lua.py
python package.py
```

The 17 Lua fixtures cover startup routes, the VR FName timer argument, bounded polling, and mismatch rejection. Fixtures do not replace actual game testing. Packaging uses an explicit file list and checks every ZIP entry. The ZIP is written to `dist/` and contains installers, documentation, manifest, and the Mod only.

The installer hashes pin the supported Playtest build and UE4SS runtime. Review these checks before supporting another game build.
