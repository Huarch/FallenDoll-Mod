"""Execute the real startup gate and Desktop entry without game access."""
from pathlib import Path
from lupa import LuaRuntime

root=Path(__file__).resolve().parent
scripts=root/'fd_firstperson_stabilizer/Scripts'
source=(scripts/'launch_mode.lua').read_text(encoding='utf-8')
for command,hmd,expected in [('',False,False),('',True,True),('-VR',False,True),
    ('-vr -nohmd',True,False),('-novr',True,False),('-vrmode=off',False,False),('',None,False)]:
    lua=LuaRuntime(unpack_returned_tuples=True)
    lua.globals().command=command
    lua.globals().hmd=hmd
    lua.execute('''
    function StaticFindObject(path)
      if path:find('KismetSystemLibrary') then
        return {IsValid=function()return true end,GetCommandLine=function()return command end}
      end
      if hmd~=nil and path:find('XRBase') then
        return {IsValid=function()return true end,IsHeadMountedDisplayEnabled=function()return hmd end}
      end
    end
    ''')
    gate=lua.execute(source)
    active,reason=gate.detect()
    assert active is expected,(command,hmd,active,reason)
    if not expected:
        lua.globals().gate=gate
        lua.execute('''
        function dofile(path)
          if path:match('config.lua$') then return {enabled=true} end
          if path:match('launch_mode.lua$') then return gate end
          error('Desktop must not initialize VR modules: '..path)
        end
        function FindAllOf()error('Desktop discovery forbidden')end
        function LoopInGameThreadWithDelay()error('Desktop loop forbidden')end
        function LoopInGameThreadAfterFrames()error('Desktop frame loop forbidden')end
        function RegisterKeyBind()error('Desktop keybind forbidden')end
        print=function()end
        ''')
        lua.execute((scripts/'main.lua').read_text(encoding='utf-8'),name='@fixture/main.lua')
print('Passed 7 actual Lua startup cases; Desktop entry arms no VR modules, discovery, loops or keys. Game/headset verification pending.')
