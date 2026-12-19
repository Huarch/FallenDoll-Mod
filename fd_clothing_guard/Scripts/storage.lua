-- Data-only JSON persistence adapter. No saved file is executed as Lua.
-- Separates current-outfit commits from independent preset-slot commits and
-- does not force reentrant overlay publication inside storage writes.
local M={}
function M.open(path,json,log)
    local state={schema=1,roles={}}
    local writable=true
    local recovering=false
    local listener
    local function load(filename)
        local file=io.open(filename,'rb')
        if not file then return nil end
        local data=file:read(2*1024*1024+1); file:close()
        if #data>2*1024*1024 then return nil,'too large' end
        local ok,value=pcall(json.decode,data)
        if not ok or type(value)~='table' or value.schema~=1 or type(value.roles)~='table' then
            return nil,'invalid schema or JSON'
        end
        return value
    end
    local value,err=load(path)
    if value then state=value
    else
        local backup,backup_error=load(path..'.bak')
        if backup then state=backup;recovering=err~=nil;log('recovered local outfits from backup')
        elseif err or backup_error then
            writable=false;log('local save/backup invalid; kept untouched: '..tostring(err or backup_error))
        end
    end
    local function commit(notify)
        if not writable then return false end
        local ok,data=pcall(json.encode,state)
        if not ok then log('JSON encode failed: '..tostring(data)); return false end
        if #data>2*1024*1024 then log('local save exceeds 2 MiB; prior save kept');return false end
        local file,why=io.open(path..'.tmp','wb')
        if not file then log('local save open failed: '..tostring(why)); return false end
        local wrote,reason=file:write(data); local flushed=file:flush(); local closed=file:close()
        if not wrote or not flushed or not closed then
            log('local save write/flush/close failed: '..tostring(reason)); return false
        end
        local old=io.open(path,'rb')
        local previous_path
        if old then
            old:close()
            previous_path=path..(recovering and '.invalid' or '.bak')
            if recovering then
                local collision=io.open(previous_path,'rb')
                if collision then collision:close();log('invalid-save archive exists; prior files kept');return false end
            else os.remove(previous_path) end
            local moved,problem=os.rename(path,previous_path)
            if not moved then log('local backup failed: '..tostring(problem)); return false end
        end
        local moved,problem=os.rename(path..'.tmp',path)
        if not moved then
            if previous_path then os.rename(previous_path,path) end
            log('local save replace failed: '..tostring(problem)); return false
        end
        recovering=false
        if notify~=false and listener then listener() end
        return true
    end
    local function role(key)
        if type(state.roles[key])~='table' then state.roles[key]={slots={}} end
        if type(state.roles[key].slots)~='table' then state.roles[key].slots={} end
        return state.roles[key]
    end
    local function clone(value)
        return json.decode(json.encode(value))
    end
    return {
        all=function() return clone(state.roles) end,
        on_change=function(fn) listener=fn end,
        seed_original=function(key,snapshot,silent)
            local entry=role(key)
            if entry.original~=nil then return true end
            local okay,copy=pcall(clone,snapshot)
            if not okay then return false end
            entry.original=copy
            if commit(not silent) then return true end
            entry.original=nil;return false
        end,
        original=function(key)
            local entry=state.roles[key]
            return entry and entry.original and clone(entry.original) or nil
        end,
        seed_original_preset=function(key,slot,profile,silent)
            local entry=role(key)
            if type(entry.original_slots)~='table' then entry.original_slots={} end
            local name=tostring(slot)
            if entry.original_slots[name]~=nil then return true end
            local okay,copy=pcall(clone,profile)
            if not okay then return false end
            entry.original_slots[name]=copy
            if commit(not silent) then return true end
            entry.original_slots[name]=nil;return false
        end,
        get=function(key,slot)
            local entry=state.roles[key]
            if type(entry)~='table' then return nil end
            local val=slot~=nil and (type(entry.slots)=='table' and entry.slots[tostring(slot)]) or nil
            if slot==nil then val=entry.current end
            return val and clone(val) or nil
        end,
        put_current=function(key,snapshot,silent)
            local okay,copy=pcall(clone,snapshot)
            if not okay then log('snapshot cannot be serialized; prior save kept');return false end
            local entry=role(key)
            local previous=entry.current
            entry.current=copy
            if commit(not silent) then return true end
            entry.current=previous
            return false
        end,
        put_slot=function(key,slot,snapshot,silent)
            assert(slot~=nil,'preset slot required')
            local okay,copy=pcall(clone,snapshot)
            if not okay then log('preset cannot be serialized; prior save kept');return false end
            local entry=role(key)
            local oldslot=entry.slots[tostring(slot)]
            entry.slots[tostring(slot)]=copy
            if commit(not silent) then return true end
            entry.slots[tostring(slot)]=oldslot
            return false
        end,
        -- Legacy compatibility helper (kept for existing callers/fixtures).
        put=function(key,snapshot,slot,silent)
            local okay,copy=pcall(clone,snapshot)
            if not okay then log('snapshot cannot be serialized; prior save kept');return false end
            local entry=role(key)
            local previous=entry.current
            local oldslot=slot~=nil and entry.slots[tostring(slot)] or nil
            entry.current=copy
            if slot~=nil then entry.slots[tostring(slot)]=copy end
            if commit(not silent) then return true end
            entry.current=previous
            if slot~=nil then entry.slots[tostring(slot)]=oldslot end
            return false
        end,
        writable=function() return writable end,
    }
end
return M
