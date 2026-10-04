-- Follow current native H hide settings; never restore an old visibility snapshot.
local M={}
local function nonempty(v)return type(v)=='string' and #v>0 end
function M.open(config,log)
    config=config or {};log=log or function()end
    local options=config.pov_visibility
    local valid_options=options==nil or (type(options)=='table'
        and (options.enabled==nil or type(options.enabled)=='boolean'))
    local enabled=valid_options and (options==nil or options.enabled~=false)
    local identity,reason,active=nil,nil,false
    local function report(message)
        if reason~=message then reason=message;log('POV VISIBILITY: '..message)end
    end
    local function clear()identity=nil;active=false end
    return {
        tick=function(ctx)
            local result={changed=false,applied=0}
            if not enabled then clear();report(valid_options and 'disabled' or 'invalid configuration');return result end
            if not ctx or ctx.visibility_ready~=true or not nonempty(ctx.visibility_key)
                or type(ctx.visibility_sample)~='function' or type(ctx.visibility_apply)~='function' then
                clear();report(ctx and ctx.visibility_reason or 'waiting for owned native H participants');return result
            end
            if identity~=ctx.visibility_key then clear();identity=ctx.visibility_key end
            local okay,problem=pcall(function()
                local entries=ctx.visibility_sample()
                assert(type(entries)=='table','visibility sample is unavailable')
                local count,seen=0,{}
                for index,entry in pairs(entries)do
                    assert(type(index)=='number' and index%1==0 and index>=1 and index<=32,'invalid participant array')
                    assert(type(entry)=='table' and nonempty(entry.key) and not seen[entry.key]
                        and type(entry.hidden)=='boolean' and type(entry.actual_hidden)=='boolean',
                        'invalid or ambiguous participant visibility')
                    count=count+1;seen[entry.key]=true
                end
                assert(count>=1 and count<=32,'native H participant list is empty or too large')
                for index=1,count do assert(entries[index]~=nil,'participant array is not dense')end
                for index=1,count do
                    local entry=entries[index]
                    if entry.actual_hidden~=entry.hidden then
                        -- A callback may write before throwing. Tell main to reobserve.
                        result.changed=true
                        assert(ctx.visibility_apply(entry,entry.hidden)==true,'native visibility apply was rejected')
                        result.applied=result.applied+1
                    end
                end
                active=true;report('following native whole-actor hide setting; component display modes retained')
            end)
            if not okay then active=false;result.error=tostring(problem);report(result.error)end
            return result
        end,
        reset=function()clear();reason=nil end,
        discard=function()clear();reason=nil end,
        readiness=function()return {active=active,key=identity,reason=reason,enabled=enabled}end,
    }
end
return M
