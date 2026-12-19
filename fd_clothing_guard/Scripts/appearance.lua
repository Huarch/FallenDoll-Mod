-- Native local result copies. No purchases, research, grants, or account writes.
local M={}
function M.open(directory,json,log,settings_discovery)
    local compatible,compatibility_error=dofile(directory..'compatibility.lua').check('appearance')
    if not compatible then log('APPEARANCE DISABLED: '..tostring(compatibility_error));return {tick=function() end,ready=function() return false end} end
    local identity,serial,last
    local function request(native)
        serial=(serial or 0)+1
        local nonce=tostring(os.time())..'-appearance-'..serial..'-'..tostring({}):gsub('[^%w]','')
            ..'-'..math.random(0,2147483647)..'-'..math.random(0,2147483647)
        local file,error=io.open(directory..'appearance-request.txt','wb')
        if not file then return nil,error end
        local wrote,write_error=file:write(nonce);file:close()
        if not wrote then return nil,write_error end
        local okay,problem=pcall(native)
        if not okay then return nil,problem end
        file=io.open(directory..'appearance-response.json','rb')
        if not file then return nil,'appearance native response missing' end
        local raw=file:read(16385);file:close()
        if #raw>16384 then return nil,'appearance native response oversized' end
        local decoded,status=pcall(json.decode,raw)
        if not decoded or type(status)~='table' or status.schema~=1 or status.nonce~=nonce
            or type(status.ready)~='boolean' or status.version~='0.3.0-interface-v2' or status.abi~='fd-local-native-v2' or type(status.pid)~='number'
            or status.pid<1 or status.pid%1~=0
            or type(status.process_created)~='string' or not status.process_created:match('^%d+$') then return nil,'appearance native response invalid or stale' end
        if status.retryable==true then
            if status.ready==true or status.abi~='fd-local-native-v2'
                or status.error~='appearance_hook_batch_rolled_back_retry_pending'
                or type(status.install_attempts)~='number' or status.install_attempts<1 or status.install_attempts>=8 or status.install_attempts%1~=0 then
                return nil,'appearance pending startup response invalid'
            end
        end
        if status.ready==true then
            if status.abi~='fd-local-native-v2' then return nil,'appearance interface mismatch' end
            for _,key in ipairs({'blocked_writes','local_reads','local_saves','capture_errors'}) do
                local n=status[key]
                if type(n)~='number' or n<0 or n%1~=0 then return nil,'appearance counter invalid' end
            end

        end
        local current=tostring(status.pid)..':'..status.process_created
        if identity and current~=identity then return nil,'appearance process identity changed' end
        identity=current
        return status
    end
    local function report(status,why)
        local message
        if status and status.retryable==true then message='APPEARANCE WAITING: clean startup retry attempt='..status.install_attempts..' phase='..tostring(status.install_phase)..' index='..tostring(status.install_index)..' status='..tostring(status.install_status)
        elseif not status or status.ready~=true then message='APPEARANCE DISABLED: '..tostring(why or (status and status.error))
        else message=string.format('APPEARANCE local isolation active: blocked_writes=%d reads=%d saves=%d errors=%d; real affinity unchanged',status.blocked_writes,status.local_reads,status.local_saves,status.capture_errors) end
        if message~=last then last=message;log(message) end
    end
    local initialize,why=package.loadlib(directory..'fd_appearance_local_v02.dll','luaopen_fd_appearance_local')
    if not initialize then report(nil,why);return {tick=function() end,ready=function() return false end} end
    local status,error=request(initialize);report(status,error)
    if not status or (status.ready~=true and status.retryable~=true) then return {tick=function() end,ready=function() return false end} end
    local probe,probe_error=package.loadlib(directory..'fd_appearance_local_v02.dll','fd_appearance_local_probe')
    if not probe then report(nil,probe_error);return {tick=function() end,ready=function() return false end} end
    local ready=status.ready==true
    local function verify()
        local current,problem=request(probe);report(current,problem)
        ready=current~=nil and current.ready==true
        return ready
    end
    local ui=dofile(directory..'customization.lua').open(log,directory,verify,settings_discovery)
    return {ready=function() return ready end,invalidate=ui.invalidate,tick=function(force)
        -- Avoid periodic disk/DLL handshakes once native appearance isolation is ready;
        -- customization.lua still calls verify() on demand before mutating any widget.
        if force or not ready then
            verify()
        end
        ui.tick(ready)
    end}
end
return M
