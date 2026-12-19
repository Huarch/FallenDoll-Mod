-- Binary read-overlay encoder and process-authenticated capture decoder.
-- Decouples capture reads from transient guard probe nonces (authenticates by
-- pid + process_created + monotonic sequence) and supports ordered schema v2
-- mutation events alongside legacy schema v1 snapshots.
local M={}
function M.open(storage,json,publish,log,directory)
    local arrays=dofile(directory..'arrays.lua')
    local overrides,names={},{}
    local dirty,catalog_time,payload=true,nil,nil
    local consumed_legacy={}
    local inverse={[0]=3,[1]=5,[2]=4,[3]=6,[4]=7,[5]=8,[6]=9,[7]=10,[8]=11,[9]=1,[10]=2,[11]=12,[12]=13,[13]=14,[14]=17,[15]=18}
    local function read(o,k) local ok,v=pcall(function() return o[k] end);if ok then return v end end
    local function text(v)
        if type(v)=='string' then return v end
        if v then local okay,result=pcall(function() return v:ToString() end);if okay then return result end end
    end
    local function encode(name,p)
        assert(type(name)=='string' and #name>0 and #name<=256 and not name:find('\0',1,true))
        assert(type(p.parts)=='table' and #p.parts<=19 and type(p.colors)=='table' and #p.colors<=256)
        local mask,bits=0,0
        for i,k in ipairs({'ApplyColorToAll','ApplyGlossinessToAll','CustomClothColor'}) do
            local v=(p.flags or {})[k]
            if v~=nil then assert(type(v)=='boolean');mask=mask+2^(i-1);if v then bits=bits+2^(i-1) end end
        end
        local out={string.pack('<I4',#name),name,string.pack('<I4I4I4',mask,bits,#p.parts)}
        local seen={}
        for _,part in ipairs(p.parts) do
            assert(type(part.good)=='number' and part.good>0 and part.good<=2147483647 and part.good%1==0)
            assert(type(part.type)=='number' and part.type>=0 and part.type<=18 and part.type%1==0 and not seen[part.type])
            local stat=part.stat or 0
            assert(type(stat)=='number' and stat>=0 and stat<=2 and stat%1==0)
            seen[part.type]=true;out[#out+1]=string.pack('<i4I4i4',part.good,part.type,stat)
        end
        out[#out+1]=string.pack('<I4',#p.colors)
        for _,group in ipairs(p.colors) do
            local kind=assert(inverse[group.part],'unsupported native dye part')
            assert(type(group.values)=='table' and #group.values<=128)
            out[#out+1]=string.pack('<I4I4',kind,#group.values)
            for _,v in ipairs(group.values) do
                assert(type(v.index)=='number' and v.index>=0 and v.index<=1024 and v.index%1==0)
                local c=assert(v.color);local floats={c.R,c.G,c.B,c.A,v.roughness or 0.3}
                for _,n in ipairs(floats) do assert(type(n)=='number' and n==n and math.abs(n)<1e10) end
                assert(#floats==5,'incomplete color')
                out[#out+1]=string.pack('<I4fffff',v.index,table.unpack(floats))
            end
        end
        return table.concat(out)
    end
    local function canonical(profile)
        local copy=json.decode(json.encode(profile))
        copy.parts=type(copy.parts)=='table' and copy.parts or {}
        copy.colors=type(copy.colors)=='table' and copy.colors or {}
        copy.flags=type(copy.flags)=='table' and copy.flags or {}
        table.sort(copy.parts,function(a,b) return a.type<b.type end)
        local by_part={};for _,group in ipairs(copy.colors) do by_part[group.part]=group end
        copy.colors={};for _,group in pairs(by_part) do copy.colors[#copy.colors+1]=group end
        table.sort(copy.colors,function(a,b) return a.part<b.part end)
        return copy
    end
    local function refresh()
        -- Refresh role catalogue only on initial empty state or explicit lifecycle invalidation
        -- (avoid periodic 30s FindAllOf('RolesSystemProxy') scans on GameThread).
        if not catalog_time or not next(names) then
            catalog_time=os.time()
            local okay,proxies=pcall(FindAllOf,'RolesSystemProxy')
            if okay and proxies then for _,proxy in pairs(proxies) do
                if proxy and proxy:IsValid() and not proxy:GetFullName():find('Default__',1,true) then
                    local valid,rows=pcall(function() return proxy:GetAllRoles() end)
                    if valid and rows then arrays.each(rows,function(row)
                        local id,name=read(row,'ID'),text(read(row,'Name'))
                        if type(id)=='number' and id%1==0 and id>=0 and type(name)=='string' and #name>0 and names[id]~=name then
                            names[id]=name;dirty=true
                        end
                    end) end
                end
            end end
        end
        if not dirty then return false end
        local saved=storage.all();local records={};local sorted={}
        for id,name in pairs(names) do
            local key='role-id:'..id
            local entry=saved[key] or saved['role:'..name]
            local profile=overrides[key] or overrides['role:'..name] or (entry and entry.current)
            if profile then
                local worked,record=pcall(encode,name,profile)
                if worked then sorted[#sorted+1]={name=name,data=record}
                else log('READ OVERLAY profile rejected; disk untouched: '..tostring(record)) end
            end
        end
        table.sort(sorted,function(a,b) return a.name<b.name end)
        assert(#sorted<=128,'too many local roles')
        for _,record in ipairs(sorted) do records[#records+1]=record.data end
        local current=string.pack('<I4I4',next(names) and 1 or 0,#records)..table.concat(records)
        dirty=false
        if current==payload then return false end
        payload=current;publish(current);return true
    end
    local function read_capture_file(status)
        if type(status)~='table' or type(status.pid)~='number' or type(status.process_created)~='string' then return nil end
        local file=io.open(directory..'wardrobe-capture.json','rb');if not file then return nil end
        local raw=file:read(2*1024*1024+1);file:close();if not raw or #raw>2*1024*1024 then return nil end
        local okay,data=pcall(json.decode,raw)
        if not okay or type(data)~='table' then return nil end
        if data.pid~=status.pid or data.process_created~=status.process_created then return nil end
        if data.schema==2 and type(data.events)=='table' then
            return data
        end
        -- Legacy schema 1 fallback (used by older offline fixtures).
        if data.schema==1 and data.nonce==status.nonce and type(data.roles)=='table' then
            return data
        end
        return nil
    end
    -- Legacy direct ingest (used only when outfit_state is not active, e.g. isolated fixtures).
    local function ingest(status,replacements)
        local data=read_capture_file(status)
        if not data then return end
        local committed={}
        if data.schema==2 then
            local originals=type(data.originals)=='table' and data.originals or {}
            for _,ev in ipairs(data.events) do
                local seq=tonumber(ev.seq)
                local id
                for role,rname in pairs(names) do if rname==ev.name then id=role;break end end
                if id and seq and seq>0 and seq<=9007199254740991 and seq>(consumed_legacy[ev.name] or 0) then
                    local key='role-id:'..id
                    if not storage.get(key) and storage.get('role:'..ev.name) then key='role:'..ev.name end
                    local base=storage.get(key) or originals[ev.name] or {parts={},colors={},flags={}}
                    local next_p=canonical(base)
                    if ev.kind=='equip' and type(ev.parts)=='table' then
                        next_p.parts=ev.parts
                    elseif ev.kind=='color' and type(ev.colors)=='table' and type(ev.flags)=='table' then
                        next_p.colors=ev.colors;next_p.flags=ev.flags
                    elseif ev.kind=='save_preset' and type(ev.parts)=='table' and type(ev.colors)=='table' and type(ev.flags)=='table' then
                        next_p={parts=ev.parts,colors=ev.colors,flags=ev.flags}
                    end
                    local worked,c,o=pcall(function()
                        local repl=replacements and replacements[ev.name]
                        local cur=canonical(repl or next_p)
                        encode(ev.name,cur)
                        local orig=originals[ev.name] and canonical(originals[ev.name]) or nil
                        if orig then encode(ev.name,orig) end
                        return cur,orig
                    end)
                    if worked then
                        consumed_legacy[ev.name]=seq
                        if o then storage.seed_original(key,o) end
                        if storage.put_current(key,c) then committed[key]=c end
                    end
                end
            end
            return committed
        end
        for _,entry in ipairs(data.roles) do
            if type(entry)=='table' and type(entry.name)=='string' and type(entry.sequence)=='string' then
                local seq=tonumber(entry.sequence)
                local id
                for role,rname in pairs(names) do if rname==entry.name then id=role;break end end
                if id and seq and seq>0 and seq<=9007199254740991 and seq>(consumed_legacy[entry.name] or 0) then
                    local worked,current,original=pcall(function()
                        local replacement=replacements and replacements[entry.name]
                        local c,o=canonical(replacement or entry.current),canonical(entry.original)
                        encode(entry.name,c);encode(entry.name,o);return c,o
                    end)
                    if worked then
                        local key='role-id:'..id
                        if not storage.get(key) and storage.get('role:'..entry.name) then key='role:'..entry.name end
                        consumed_legacy[entry.name]=seq
                        if storage.seed_original(key,original) and storage.put_current(key,current) then
                            committed[key]=current
                        else consumed_legacy[entry.name]=nil;log('manual native capture save failed; existing disk data kept') end
                    else log('manual native capture rejected; existing disk data kept: '..tostring(current)) end
                end
            end
        end
        return committed
    end
    local function preset_capture(status,name,slot)
        local data=read_capture_file(status)
        if not data then return end
        if data.schema==2 then
            -- Find the newest save_preset event for (name, slot), unaffected by later Equip/Color!
            local best_profile,best_seq
            for _,ev in ipairs(data.events) do
                local seq=tonumber(ev.seq)
                if ev.kind=='save_preset' and ev.name==name and ev.slot==slot and seq and seq>0
                    and seq<=9007199254740991 and (not best_seq or seq>best_seq) then
                    local okay,profile=pcall(function()
                        local p=canonical({parts=ev.parts,colors=ev.colors,flags=ev.flags})
                        encode(name,p);return p
                    end)
                    if okay then best_profile,best_seq=profile,seq end
                end
            end
            return best_profile,best_seq
        end
        for _,entry in ipairs(data.roles or {}) do
            local sequence=tonumber(entry.preset_sequence)
            if entry.name==name and entry.preset_slot==slot and sequence and sequence>0
                and sequence<=9007199254740991 and sequence==tonumber(entry.sequence) then
                local okay,profile=pcall(function()
                    local current=canonical(entry.current);encode(name,current);return current
                end)
                if okay then return profile,sequence end
            end
        end
    end
    return {
        refresh=refresh,
        ingest=ingest,
        preset_capture=preset_capture,
        read_capture=read_capture_file,
        canonical=canonical,
        validate_profile=function(name,profile)
            local c=canonical(profile)
            encode(name,c)
            return c
        end,
        override=function(key,profile) overrides[key]=profile;dirty=true end,
        invalidate=function(catalog) dirty=true;if catalog then catalog_time=nil;names={} end end,
        name=function(id) return names[id] end,
        id=function(name)
            for id,value in pairs(names) do if value==name then return id end end
        end,
        profile=function(id) local name=names[id];return storage.get('role-id:'..id) or (name and storage.get('role:'..name)) end,
    }
end
return M
