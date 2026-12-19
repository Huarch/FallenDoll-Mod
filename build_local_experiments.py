"""Compile the event-driven local experiment candidate; no installation or digests."""
from pathlib import Path
import os
import subprocess
import xml.etree.ElementTree as ET
from native_build_common import compiler_environment

ROOT=Path(__file__).resolve().parent
def find_sdk():
    candidates=[]
    if os.environ.get('UE4SS_SDK_ROOT'):
        candidates.append(Path(os.environ['UE4SS_SDK_ROOT']))
    candidates.extend([
        ROOT.parent.parent/'fallen-doll-playtest/.artifacts/ue4ss-fork-diagnostic',
        ROOT.parent.parent.parent/'tcode plugin FD/.deps/re-ue4ss-ue57-return-fix',
        ROOT.parent.parent.parent/'tcode plugin FD/.deps/re-ue4ss-ue57-1096-fd',
    ])
    for sdk in candidates:
        for bdir in ('b','build_vs18_Game__Shipping__Win64','build_cmake_Game__Shipping__Win64'):
            proj=sdk/bdir/'cppmods/KismetDebuggerMod/KismetDebuggerMod.vcxproj'
            if proj.is_file():
                return sdk,sdk/bdir,proj
    raise FileNotFoundError('UE4SS SDK not found; set UE4SS_SDK_ROOT')
SDK,BDIR,PROJ=find_sdk()
BUILD=ROOT/'_build'
BUILD.mkdir(exist_ok=True)
ns={'v':'http://schemas.microsoft.com/developer/msbuild/2003'}
project=ET.parse(PROJ)
group=next(g for g in project.findall('v:ItemDefinitionGroup',ns) if 'Game__Shipping__Win64' in g.get('Condition',''))
cc=group.find('v:ClCompile',ns)
include=[]
for item in cc.find('v:AdditionalIncludeDirectories',ns).text.split(';'):
    item=item.replace('X:\\',str(SDK)+'\\')
    if item and not item.startswith('%') and Path(item).is_dir():include.append(item)
for deps_root in (SDK/'build_diagnostic/_deps',BDIR/'_deps'):
    if deps_root.is_dir():
        for dep in deps_root.iterdir():
            if (dep/'include').is_dir():include.append(str(dep/'include'))
            if dep.is_dir():include.append(str(dep))
        include.extend(str(p) for p in (deps_root/'zydis-src/dependencies/zycore/include',deps_root/'zydis-build/zycore') if p.is_dir())
defines=[d for d in cc.find('v:PreprocessorDefinitions',ns).text.split(';') if d and not d.startswith('%') and not any(k in d for k in ('CMAKE_INTDIR','KismetDebuggerMod_EXPORTS'))]
compiler,env=compiler_environment()
output=ROOT/'fd_clothing_guard/Scripts/fd_local_experiments_v01.dll'
is_clang='clang' in Path(compiler).stem.lower()
clang_flags=['/clang:-Wno-enum-enum-conversion'] if is_clang else ['/Zc:preprocessor','/Zc:lambda','/external:W0','/wd4005','/wd4251','/wd4068','/wd4201','/wd4582','/wd4583']
inc_flag='/I' if is_clang else '/external:I'
command=[compiler,'/nologo','/std:c++latest','/permissive-','/Zc:__cplusplus','/utf-8','/EHsc','/O2','/MD','/W4',
         *clang_flags,'/D_CRT_SECURE_NO_WARNINGS',*[f'/D{d}' for d in defines],*[a for p in include for a in (inc_flag,p)],
         '/LD',str(ROOT/'native/local_experiments.cpp'),f'/Fo{BUILD}/local-experiments.obj',f'/Fe{output}',
         '/link',str(BDIR/'Game__Shipping__Win64/lib/UE4SS.lib'),str(BDIR/'Game__Shipping__Win64/lib/fmt.lib'),f'/IMPLIB:{BUILD}/local-experiments.lib']
result=subprocess.run(command,cwd=BUILD,env=env,capture_output=True,text=True,encoding='utf-8',errors='replace')
(BUILD/'local-experiments-compile.log').write_text(result.stdout+result.stderr,encoding='utf-8')
if result.returncode:
    print((result.stdout+result.stderr)[-6500:])
    raise SystemExit(result.returncode)
print('Local experiment module compiled; no installation or gameplay verification performed.')
