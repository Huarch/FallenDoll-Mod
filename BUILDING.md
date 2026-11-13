# Build and verification

Requires Python 3 on Windows. Runtime Lua source is `package/fd_skip_startup/Scripts/main.lua`.

```powershell
python -m pip install -r requirements-dev.txt
python verify_lua.py
python package.py
```

The 21 Lua fixtures cover startup routes, the VR FName timer argument, bounded polling, and mismatch rejection. Fixtures do not replace actual game testing. Packaging uses an explicit file list and checks every ZIP entry. The ZIP is written to `dist/` and contains installers, documentation, manifest, and the Mod only.

The installer hashes pin the supported Playtest build and UE4SS runtime. Review these checks before supporting another game build.

## 2026-11-12 interface update (v1.0.1)

The current build creates U_CW and U_VR_UI_Logo directly; the previous CW_C / VR_UI_Logo_C name filter rejected them. Match verified native class identity instead. The VR class exposes zero-parameter OnLogoAnimFinished. Its DeferredConstruct reads Anim_Logo.GetEndTime and passes the existing FName OnLogoAnimFinished to the native K2_SetTimer body. Retiming that same object/function timer retains the signed OnLogoAnimFinished -> OnPause -> FadeEvent2 continuation. The script does not call an AngelScript completion function directly.

Read-only evidence: MotionBridge-GameMod/outputs/playtest-update-20261112/vr-update-reflection-26660.json, skip-startup-methods-26660.json and skip-vr-deferred-26660.txt. The timer literal was read from the current process, not derived from an old heap pointer. The VR command-line branch leaves the observer active after a CW prelude and closes it after the VR logo; ordinary Desktop startup closes after its logo. No additional recurring discovery was added. This evidence and the fixtures do not establish headset playback success.
