-- Native local result copies. No purchases, research, grants, or account writes.
local M={}
function M.open(directory,json,log,discovery)
    local compatible,compatibility_error=dofile(directory..'compatibility.lua').check('pose')
    if not compatible then log('POSE DISABLED: '..tostring(compatibility_error));return {tick=function() end,ready=function() return false end} end
    local catalogue=dofile(directory..'catalogue.lua').open(discovery or dofile(directory..'object_cache.lua').open(false,10),log)
    local identity,serial,last,catalogue_sent
    local function request(native)
        serial=(serial or 0)+1
        local nonce=tostring(os.time())..'-pose-'..serial..'-'..tostring({}):gsub('[^%w]','')
            ..'-'..math.random(0,2147483647)..'-'..math.random(0,2147483647)
        local file,error=io.open(directory..'pose-request.txt','wb')
        if not file then return nil,error end
        local wrote,write_error=file:write(nonce);file:close()
        if not wrote then return nil,write_error end
        local payload=catalogue.payload()
        if payload and not catalogue_sent then
            local stream,why=io.open(directory..'pose-catalogue.bin','wb')
            if not stream then return nil,'experiment catalogue write failed: '..tostring(why) end
            local bytes='FDPCAT01'..string.pack('<I4',#nonce)..nonce..payload
            local written,write_error=stream:write(bytes)
            local closed,close_error=stream:close()
            if not written or not closed then return nil,'experiment catalogue write incomplete: '..tostring(write_error or close_error) end
        elseif not payload then
            os.remove(directory..'pose-catalogue.bin')
        end
        local okay,problem=pcall(native)
        if not okay then return nil,problem end
        file=io.open(directory..'pose-response.json','rb')
        if not file then return nil,'pose native response missing' end
        local raw=file:read(16385);file:close()
        if #raw>16384 then return nil,'pose native response oversized' end
        local decoded,status=pcall(json.decode,raw)
        if not decoded or type(status)~='table' or status.schema~=1 or status.nonce~=nonce
            or type(status.ready)~='boolean' or status.version~='0.5.1-runtime-catalogue' or status.abi~='fd-local-native-v2' or type(status.pid)~='number'
            or status.pid<1 or status.pid%1~=0
            or type(status.process_created)~='string' or not status.process_created:match('^%d+$') then return nil,'pose native response invalid or stale' end
        if status.retryable==true then
            if status.ready==true or status.abi~='fd-local-native-v2'
                or status.error~='pose_hook_batch_rolled_back_retry_pending'
                or type(status.install_attempts)~='number' or status.install_attempts<1 or status.install_attempts>=8 or status.install_attempts%1~=0 then
                return nil,'pose pending startup response invalid'
            end
        end
        if status.ready==true then
            if status.abi~='fd-local-native-v2'
                or type(status.role_catalogue_count)~='number' or status.role_catalogue_count<10 or status.role_catalogue_count>64 or status.role_catalogue_count%1~=0
                or status.catalogue_source~='runtime-data-table'
                or type(status.catalogue_ready)~='boolean' or type(status.catalogue_cards)~='number'
                or status.catalogue_cards%1~=0 or status.catalogue_cards<0 or status.catalogue_cards>100000
                or (status.catalogue_ready and status.catalogue_cards<1)
                or (not status.catalogue_ready and status.catalogue_cards~=0) then return nil,'pose interface mismatch' end
            for _,key in ipairs({'owned_reads','client_reads','blocked_research','blocked_virtual_read','role_reads','role_unlock_checks','blocked_premium_rewards','blocked_role_requests','local_role_reads','local_role_notifications','role_set_entries','role_set_forwarded','role_set_unresolved'}) do
                local n=status[key]
                if type(n)~='number' or n<0 or n%1~=0 then return nil,'pose counter invalid' end
            end
            if type(status.local_control_role_id)~='number' or status.local_control_role_id%1~=0 then return nil,'local control role invalid' end
        end
        local current=tostring(status.pid)..':'..status.process_created
        if identity and current~=identity then return nil,'pose process identity changed' end
        identity=current
        return status
    end
    local function report(status,why)
        local message
        if status and status.retryable==true then message='POSE/ROLE WAITING: clean startup retry attempt='..status.install_attempts..' phase='..tostring(status.install_phase)..' index='..tostring(status.install_index)..' status='..tostring(status.install_status)
        elseif not status or status.ready~=true then message='POSE/ROLE DISABLED: '..tostring(why or (status and status.error))
        elseif not status.catalogue_ready then message='POSE/ROLE interfaces active; waiting for runtime experiment catalogue'
        else message=string.format('POSE/ROLE candidate active: cards=%d roles=%d; reads owned=%d client=%d roles=%d unlock_checks=%d; isolated research=%d read=%d premium_rewards=%d role_requests=%d; local_control_role=%d reads=%d notifications=%d; setter entries=%d forwarded=%d unresolved=%d',
            status.catalogue_cards,status.role_catalogue_count,status.owned_reads,status.client_reads,status.role_reads,status.role_unlock_checks,status.blocked_research,status.blocked_virtual_read,status.blocked_premium_rewards,status.blocked_role_requests,status.local_control_role_id,status.local_role_reads,status.local_role_notifications,status.role_set_entries,status.role_set_forwarded,status.role_set_unresolved) end
        if message~=last then last=message;log(message) end
    end
    local initialize,why=package.loadlib(directory..'fd_pose_unlock_v04.dll','luaopen_fd_pose_unlock')
    if not initialize then report(nil,why);return {tick=function() end,ready=function() return false end} end
    local status,error=request(initialize);report(status,error)
    if not status or (status.ready~=true and status.retryable~=true) then return {tick=function() end,ready=function() return false end} end
    local probe,probe_error=package.loadlib(directory..'fd_pose_unlock_v04.dll','fd_pose_unlock_probe')
    if not probe then report(nil,probe_error);return {tick=function() end,ready=function() return false end} end
    local ready=status.ready==true and status.catalogue_ready==true
    if ready then catalogue_sent=true end
    return {
        ready=function() return ready end,
        tick=function(force)
            -- Once native pose/role hooks and the 636-card runtime catalogue are active,
            -- skip periodic disk/DLL handshakes in steady state to avoid GameThread spikes.
            if ready and not force then return end
            local current,problem=request(probe)
            ready=current~=nil and current.ready==true and current.catalogue_ready==true
            if ready then catalogue_sent=true end
            report(current,problem)
        end,
    }
end
return M
