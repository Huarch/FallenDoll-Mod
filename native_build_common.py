"""Native helper builds without game-file digests or installation side effects."""
from pathlib import Path
import argparse
import json
import os
import shutil
import subprocess

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / '_build'
MODULES = {
    'guard': ('fd_clothing_guard_v05.dll', 'fd_clothing_guard-fixture.dll',
              'FD_GUARD_TEST_BUILD', 'guard-build-manifest.json', '0.6.0-interface-v2'),
    'appearance': ('fd_appearance_local_v02.dll', 'fd_appearance_local-fixture.dll',
                   'FD_APPEARANCE_TEST_BUILD', 'appearance-build-manifest.json', '0.3.0-interface-v2'),
    'pose': ('fd_pose_unlock_v04.dll', 'fd_pose_unlock-fixture.dll',
             'FD_POSE_TEST_BUILD', 'build-manifest.json', '0.5.1-runtime-catalogue'),
}


def compiler_environment():
    """Use a Windows SDK and the installed clang-cl or Visual C compiler."""
    locator = Path(r'C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe')
    vs = Path(subprocess.check_output(
        [str(locator), '-latest', '-products', '*', '-requires',
         'Microsoft.VisualStudio.Component.VC.Tools.x86.x64', '-property', 'installationPath'],
        text=True).strip())
    setup = vs / 'VC/Auxiliary/Build/vcvars64.bat'
    if not setup.is_file():
        raise RuntimeError('A Windows x64 C++ toolchain and SDK are required')
    BUILD.mkdir(exist_ok=True)
    runner = BUILD / 'native-compiler-env.cmd'
    runner.write_text(f'@echo off\ncall "{setup}" >nul\nif errorlevel 1 exit /b 1\nset\n', encoding='utf-8')
    result = subprocess.run(['cmd.exe', '/d', '/c', str(runner)], capture_output=True,
                            text=True, check=True)
    env = dict(os.environ)
    path_key = next((k for k in env if k.lower() == 'path'), 'PATH')
    for line in result.stdout.splitlines():
        if '=' in line:
            key, value = line.split('=', 1)
            if key.lower() == 'path':
                env[path_key] = value
                env['Path'] = value
                env['PATH'] = value
            else:
                env[key] = value
    search_path = env.get('PATH') or env.get('Path') or ''
    compiler = shutil.which('clang-cl', path=search_path)
    if not compiler:
        candidate = Path(r'C:\Program Files\LLVM\bin\clang-cl.exe')
        compiler = str(candidate) if candidate.is_file() else shutil.which('cl', path=search_path)
    if not compiler:
        raise RuntimeError('clang-cl or Visual C is required')
    return compiler, env


def build_module(name):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture-only', action='store_true',
                        help='Build only the isolated fixture DLL; do not replace production payloads')
    parser.add_argument('--object-only', action='store_true',
                        help='Compile sources only; do not link DLLs or replace production payloads')
    args = parser.parse_args()
    production, fixture, define, manifest, version = MODULES[name]
    compiler, env = compiler_environment()
    vendor = ROOT / 'vendor/minhook'
    objects = []

    def run(command):
        result = subprocess.run(command, cwd=BUILD, env=env, capture_output=True,
                                text=True, encoding='utf-8', errors='replace')
        with (BUILD / f'{name}-compile.log').open('a', encoding='utf-8') as stream:
            stream.write(result.stdout + result.stderr)
        if result.returncode:
            print((result.stdout + result.stderr)[-6000:])
            raise SystemExit(result.returncode)

    (BUILD / f'{name}-compile.log').write_text('', encoding='utf-8')
    common = ['/nologo', '/O2', '/MD', '/TC', '/D_CRT_SECURE_NO_WARNINGS',
              '/D_WIN32_WINNT=0x0A00', f'/I{vendor}/include']
    for relative in ('src/hook.c', 'src/trampoline.c', 'src/hde/hde64.c'):
        obj = BUILD / f'{name}-{Path(relative).stem}.obj'
        run([compiler, *common, '/c', str(vendor / relative), f'/Fo{obj}'])
        objects.append(obj)
    obj = BUILD / f'{name}-minhook-buffer.obj'
    run([compiler, *common, f'/I{vendor}/src', '/c', str(ROOT/'native/minhook_buffer.c'), f'/Fo{obj}'])
    objects.append(obj)
    outputs = []
    for test in ((True,) if args.fixture_only else (False, True)):
        obj = BUILD / f'{name}{"-fixture" if test else ""}.obj'
        options = [f'/D{define}=1'] if test else []
        c11_flag = '/clang:-std=c11' if 'clang' in Path(compiler).stem.lower() else '/std:c11'
        run([compiler, *common, '/W4', '/WX', c11_flag, *options,
             '/c', str(ROOT / f'native/{name}.c'), f'/Fo{obj}'])
        if args.object_only:
            continue
        output = BUILD / fixture if test else ROOT / 'fd_clothing_guard/Scripts' / production
        run([compiler, '/nologo', '/LD', '/MD', str(obj), *map(str, objects),
             f'/Fe{output}', '/link', f'/IMPLIB:{BUILD}/{name}{"-fixture" if test else ""}.lib'])
        outputs.append({'fixture': test, 'path': str(output), 'bytes': output.stat().st_size})
    if not args.fixture_only and not args.object_only:
        report = {'version': version, 'abi': 'fd-local-native-v2', 'compiler': compiler,
                  'runtime_verified': False, 'outputs': outputs,
                  'compatibility': 'required_target_bytes_and_interface_layouts',
                  'fixture_in_package': False, 'cache_override_in_package': False}
        (ROOT / manifest).write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'module': name, 'compiled': True, 'linked': not args.object_only,
                      'production_written': not args.fixture_only and not args.object_only,
                      'outputs': outputs}, indent=2))
