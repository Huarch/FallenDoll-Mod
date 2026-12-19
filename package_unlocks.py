"""Allowlisted distribution: no account files, caches, PAKs or private fixtures."""
from pathlib import Path
import hashlib,json,struct,zipfile
ROOT=Path(__file__).resolve().parent
PAYLOAD=('Scripts/main.lua','Scripts/compatibility.lua','Scripts/catalogue.lua','Scripts/component_presets.lua','Scripts/lobby_materials.lua','Scripts/local_experiments.lua','Scripts/fd_local_experiments_v01.dll','Scripts/notifications.lua','Scripts/json.lua','Scripts/wardrobe.lua','Scripts/dance.lua','Scripts/events.lua','Scripts/owned.lua','Scripts/controller.lua','Scripts/storage.lua','Scripts/overlay.lua','Scripts/arrays.lua','Scripts/object_cache.lua','Scripts/fd_clothing_guard_v05.dll','Scripts/poses.lua','Scripts/fd_pose_unlock_v04.dll','Scripts/appearance.lua','Scripts/customization.lua','Scripts/fd_appearance_local_v02.dll','LICENSE-MinHook.txt','LICENSE-json.txt')
manifest=json.loads((ROOT/'package-manifest.json').read_text(encoding='utf-8'))
PAYLOAD+=('Scripts/presets.lua','Scripts/tattoos.lua','Scripts/auto_mode.lua','Scripts/suit_state.lua','Scripts/outfit_state.lua','Scripts/room_sync.lua')
manifest['payload']={name.replace('/','\\'):hashlib.sha256((ROOT/'fd_clothing_guard'/name).read_bytes()).hexdigest() for name in PAYLOAD}
def check_manifest_dll(manifest_name,payload_key):
    m=json.loads((ROOT/manifest_name).read_text(encoding='utf-8'))
    if 'dll_sha256' in m:
        assert manifest['payload'][payload_key]==m['dll_sha256']
check_manifest_dll('guard-build-manifest.json','Scripts\\fd_clothing_guard_v05.dll')
check_manifest_dll('build-manifest.json','Scripts\\fd_pose_unlock_v04.dll')
check_manifest_dll('appearance-build-manifest.json','Scripts\\fd_appearance_local_v02.dll')
(ROOT/'package-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
def inspect_dll(path,expected,allow_ue4ss=False):
    data=path.read_bytes();pe=struct.unpack_from('<I',data,0x3c)[0];optional=pe+24
    assert struct.unpack_from('<H',data,pe+4)[0]==0x8664
    count=struct.unpack_from('<H',data,pe+6)[0];size=struct.unpack_from('<H',data,pe+20)[0]
    sections=[struct.unpack_from('<IIII',data,optional+size+i*40+8) for i in range(count)]
    def raw(rva):
        for _,start,size,offset in sections:
            if start<=rva<start+size:return offset+rva-start
        raise ValueError(hex(rva))
    def string(p):return data[p:data.index(b'\0',p)].decode('ascii')
    export=raw(struct.unpack_from('<I',data,optional+112)[0]);number=struct.unpack_from('<I',data,export+24)[0];names=raw(struct.unpack_from('<I',data,export+32)[0])
    exports=[string(raw(struct.unpack_from('<I',data,names+i*4)[0])) for i in range(number)]
    assert sorted(exports)==sorted(expected),exports
    imports=[];descriptor=raw(struct.unpack_from('<I',data,optional+120)[0])
    while any(data[descriptor:descriptor+20]):
        imports.append(string(raw(struct.unpack_from('<I',data,descriptor+12)[0])));descriptor+=20
    allowed={'KERNEL32.DLL','BCRYPT.DLL','VCRUNTIME140.DLL','VCRUNTIME140_1.DLL','MSVCP140.DLL'}
    if allow_ue4ss:allowed.add('UE4SS.DLL')
    assert all(name.upper() in allowed or name.lower().startswith('api-ms-win-crt-') or name.lower()=='ucrtbase.dll' for name in imports),imports
    return {'exports':exports,'imports':imports}
dlls={name:inspect_dll(ROOT/'fd_clothing_guard/Scripts'/name,exports,allow_ue4ss) for name,exports,allow_ue4ss in (
    ('fd_clothing_guard_v05.dll',['fd_clothing_guard_probe','luaopen_fd_clothing_guard','fd_clothing_guard_attach_local_stats_reader'],False),
    ('fd_pose_unlock_v04.dll',['fd_pose_unlock_probe','luaopen_fd_pose_unlock','fd_pose_playback_source','fd_pose_playback_females'],False),
    ('fd_appearance_local_v02.dll',['fd_appearance_local_probe','luaopen_fd_appearance_local'],False),
    ('fd_local_experiments_v01.dll',['luaopen_fd_local_experiments'],True))}
files=['README.md','REPOSITORY.md','requirements-dev.txt','docs/TECHNICAL_NOTES.md','Install-ClothingGuard.ps1','Uninstall-ClothingGuard.ps1','package-manifest.json','build-manifest.json','guard-build-manifest.json','startup-verification.json','verify_startup.py','offline-verification.json','verify_native.py','verify_startup_lua.py','startup-lua-verification.json','vendor-manifest.json','pose-catalogue.json','pose-verification.json','pose-interface-verification.json','local-verification.json','build.py','native_build_common.py','build_pose.py','build_local_experiments.py','package_unlocks.py','verify_pose.py','verify_pose_interface.py','verify_local.py','lua-interface-fixture.lua','generate_pose_catalogue.py','build_appearance.py','verify_appearance.py','verify_customization.py','appearance-build-manifest.json','appearance-verification.json','customization-verification.json']
files+=['verify_dance.py','verify_performance.py','performance-verification.json']
files+=['verify_tattoos.py','tattoo-verification.json']
files+=['verify_customization_names.py','customization-name-verification.json','regression/customization-v086.lua']
files+=['verify_notifications.py','notification-verification.json','verify_unlock_startup.py','unlock-startup-verification.json']
files+=['verify_presets.py','preset-verification.json','regression/wardrobe-v088.lua']
files+=['fd_clothing_guard/'+name for name in PAYLOAD]
files+=[p.relative_to(ROOT).as_posix() for p in sorted((ROOT/'native').iterdir()) if p.suffix in ('.c','.h','.cpp')]
files+=[p.relative_to(ROOT).as_posix() for p in sorted((ROOT/'vendor/minhook').rglob('*')) if p.is_file()]
archive=ROOT/'dist'/('FDLocalUnlocks-Playtest-v'+manifest['version']+'.zip')
archive.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
    for name in files:z.write(ROOT/name,name)
with zipfile.ZipFile(archive) as z:
    assert z.testzip() is None and len(z.namelist())==len(set(z.namelist()))
    assert len([n for n in z.namelist() if n.endswith('.dll')])==4
    assert not any(n.endswith(('.pak','.Cache','.usmap','.key.local')) or '_build/' in n or 'outfits.json' in n or 'appearance-local.bin' in n or 'fixture.dll' in n for n in z.namelist())
    for name,expected in manifest['payload'].items():assert hashlib.sha256(z.read('fd_clothing_guard/'+name.replace('\\','/'))).hexdigest()==expected
result={'passed':True,'archive':archive.name,'sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),'payload_count':len(PAYLOAD),'dlls':dlls,'private_files_excluded':True,'runtime_verified':False}
(ROOT/'package-verification.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
print(json.dumps(result,indent=2))
