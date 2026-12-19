-- Single per-role outfit authority.
-- Enforces:
--   1. Only accepted user mutations change `current` and bump per-role `revision`.
--   2. `save_preset` NEVER modifies `current` or bumps active revision.
--   3. Sequence continuity & drop detection: refuses to ack across gaps/overflow.
--   4. Consumption cursors & process-scoped ACK advance ONLY after durable persistence.
--   5. Never substitutes role ID 0 for unresolved legacy role names.
local M={}
function M.open(d)
    local storage=d.storage
    local overlay=d.overlay
    local log=d.log
    local directory=d.directory
    local revisions={}
    local consumed_seq={}
    local acked_seq=0
    local pending_ack_seq=0
    local ack_initialized=false
    local pending_presets={} -- [role_name..':'..slot] = {seq=n, profile=p}
    local consumed_presets={} -- [role_name..':'..slot] = seq
    local latest_preset_seq={} -- [role_name] = highest save_preset seq observed
    local change_listeners={}
    local function equivalent(a,b)
        if type(a)~=type(b) then return false end
        if type(a)=='number' then return math.abs(a-b)<0.0001 end
        if type(a)~='table' then return a==b end
        for k,v in pairs(a) do if not equivalent(v,b[k]) then return false end end
        for k in pairs(b) do if a[k]==nil then return false end end
        return true
    end
    local function key_for(id,name)
        if type(id)=='number' and id>=0 and id==math.floor(id) then
            local key='role-id:'..tostring(id)
            if type(name)=='string' and #name>0 and not storage.get(key) and storage.get('role:'..name) then
                return 'role:'..name
            end
            return key
        end
        if type(name)=='string' and #name>0 then
            local resolved=overlay.id(name)
            if type(resolved)=='number' then return key_for(resolved,name) end
            return 'role:'..name
        end
        error('cannot build outfit key without valid role ID or name')
    end
    local function revision(key)
        local r=revisions[key]
        if r then return r end
        if storage.get(key)~=nil then revisions[key]=1;return 1 end
        return 0
    end
    local function bump(key,role_id,role_name,origin,detail)
        local prev=revision(key)
        local next_rev=prev+1
        revisions[key]=next_rev
        for _,fn in ipairs(change_listeners) do
            pcall(fn,key,next_rev,origin,role_id,role_name)
        end
        if log and origin then
            log(string.format('OUTFIT AUTHORITY role=%s(%s) rev=%d->%d origin=%s%s',
                tostring(key),tostring(role_name or '?'),prev,next_rev,tostring(origin),
                detail and (' '..detail) or ''))
        end
        return next_rev
    end
    local function compact_summary(profile)
        if type(profile)~='table' or type(profile.parts)~='table' then return 'parts=0' end
        local ids={}
        for _,p in ipairs(profile.parts) do
            ids[#ids+1]=tostring(p.type)..':'..tostring(p.good)..(p.stat and ('/'..tostring(p.stat)) or '')
        end
        return 'parts=['..table.concat(ids,',')..'] colors='..tostring(#(profile.colors or {}))
    end
    -- Durable ACK write: preserves previous valid ACK via backup and returns success boolean.
    local function write_ack(status,seq)
        if not directory then return true end
        if type(status)~='table' or type(status.pid)~='number'
            or type(status.process_created)~='string' or seq<=0 then return false end
        local tmp=directory..'capture-ack.txt.tmp'
        local dst=directory..'capture-ack.txt'
        local bak=directory..'capture-ack.txt.bak'
        local f=io.open(tmp,'wb')
        if not f then return false end
        local payload=tostring(status.pid)..':'..status.process_created..':'..tostring(seq)
        local wrote=f:write(payload)
        local flushed=wrote and f:flush()
        local closed=f:close()
        if not (wrote and flushed and closed) then
            os.remove(tmp)
            return false
        end
        local had_old=false
        local existing=io.open(dst,'rb')
        if existing then
            existing:close()
            had_old=true
            os.remove(bak)
            if not os.rename(dst,bak) then
                os.remove(tmp)
                return false
            end
        end
        if not os.rename(tmp,dst) then
            if had_old then os.rename(bak,dst) end
            os.remove(tmp)
            return false
        end
        return true
    end
    local function publish_once()
        overlay.invalidate()
        overlay.refresh()
        assert(d.guarded(),'read overlay/guard unavailable')
    end
    local function drain_native(status)
        if type(status)~='table' then
            local ready,fresh=d.guarded('operation')
            if not ready then return false,nil,{} end
            status=fresh
        end
        overlay.refresh()
        -- Retry any previously failed ACK publication before proceeding.
        if pending_ack_seq>acked_seq then
            if write_ack(status,pending_ack_seq) then
                acked_seq=pending_ack_seq
                pending_ack_seq=0
            else
                if log then log('OUTFIT AUTHORITY ACK persistence retry failed seq='..pending_ack_seq) end
                return false,status,{}
            end
        end
        local native_ack=tonumber(status.capture_acked) or 0
        if not ack_initialized then
            ack_initialized=true
            if native_ack>acked_seq then acked_seq=native_ack end
        elseif native_ack>acked_seq then
            acked_seq=native_ack
        end
        local observed=tonumber(status.capture_sequence) or 0
        local exported=tonumber(status.capture_exported)
        if exported==nil then exported=observed end
        local dropped=tonumber(status.capture_dropped) or 0
        local data=overlay.read_capture(status)
        if data and data.schema==2 then
            local file_dropped=tonumber(data.dropped) or 0
            if file_dropped>dropped then dropped=file_dropped end
        end
        -- Refuse to silently acknowledge past unacknowledged ring eviction!
        if dropped>0 then
            if log then log('OUTFIT AUTHORITY capture ring overflow detected dropped='..dropped..'; refusing silent ACK') end
            return false,status,{}
        end
        if observed>acked_seq then
            if not data then
                if log then log('OUTFIT AUTHORITY capture file missing/invalid for observed seq='..observed) end
                return false,status,{}
            end
            if data.schema==2 then
                local file_seq=tonumber(data.capture_sequence) or 0
                if file_seq<acked_seq then
                    if log then log('OUTFIT AUTHORITY capture file behind acked seq='..file_seq..'<'..acked_seq) end
                    return false,status,{}
                end
            end
        end
        if not data then return true,status,{} end
        local changed={}
        local failed_roles={}
        local any_failure=false
        local any_current_changed=false
        local highest_contiguous_ok=acked_seq
        local expected_next_seq=acked_seq+1
        local blocked_ack=false
        local originals=type(data.originals)=='table' and data.originals or {}
        if data.schema==2 then
            for _,ev in ipairs(data.events or {}) do
                local seq=tonumber(ev.seq)
                local rname=ev.name
                if seq and seq>acked_seq and seq<=9007199254740991 then
                    -- Strict sequence continuity check: reject any gap before applying subsequent events.
                    if seq~=expected_next_seq then
                        if log then log('OUTFIT AUTHORITY capture sequence gap expected='..expected_next_seq..' got='..seq..'; blocking ACK') end
                        any_failure=true
                        blocked_ack=true
                        break
                    end
                    expected_next_seq=seq+1
                    local id=type(rname)=='string' and overlay.id(rname) or nil
                    local role_floor=math.max(consumed_seq[rname] or 0,acked_seq)
                    if id==nil or failed_roles[rname] then
                        blocked_ack=true
                        if failed_roles[rname] then any_failure=true end
                    elseif seq>role_floor then
                        local key=key_for(id,rname)
                        if originals[rname] and not storage.original(key) then
                            local ok_o,orig=pcall(overlay.validate_profile,rname,originals[rname])
                            if ok_o then storage.seed_original(key,orig,true) end
                        end
                        local event_ok=false
                        if ev.kind=='equip' and type(ev.parts)=='table' then
                            local base=storage.get(key) or originals[rname] or {parts={},colors={},flags={}}
                            local candidate={parts=ev.parts,colors=base.colors or {},flags=base.flags or {}}
                            local ok,validated=pcall(overlay.validate_profile,rname,candidate)
                            if ok then
                                local existing=storage.get(key)
                                if equivalent(existing,validated) then
                                    event_ok=true
                                elseif storage.put_current(key,validated,true) then
                                    local rev=bump(key,id,rname,'native_equip','seq='..seq..' '..compact_summary(validated))
                                    changed[key]={id=id,name=rname,rev=rev,kind='equip',profile=validated}
                                    any_current_changed=true
                                    event_ok=true
                                else
                                    log('OUTFIT AUTHORITY persistence failed for native equip seq='..seq..'; retaining for retry')
                                    failed_roles[rname]=true;any_failure=true;blocked_ack=true
                                end
                            else
                                log('OUTFIT AUTHORITY rejected malformed native equip seq='..seq..': '..tostring(validated))
                                event_ok=true
                            end
                        elseif ev.kind=='color' and type(ev.colors)=='table' and type(ev.flags)=='table' then
                            local base=storage.get(key) or originals[rname] or {parts={},colors={},flags={}}
                            local candidate={parts=base.parts or {},colors=ev.colors,flags=ev.flags}
                            local ok,validated=pcall(overlay.validate_profile,rname,candidate)
                            if ok then
                                local existing=storage.get(key)
                                if equivalent(existing,validated) then
                                    event_ok=true
                                elseif storage.put_current(key,validated,true) then
                                    local rev=bump(key,id,rname,'native_color','seq='..seq..' '..compact_summary(validated))
                                    changed[key]={id=id,name=rname,rev=rev,kind='color',profile=validated}
                                    any_current_changed=true
                                    event_ok=true
                                else
                                    log('OUTFIT AUTHORITY persistence failed for native color seq='..seq..'; retaining for retry')
                                    failed_roles[rname]=true;any_failure=true;blocked_ack=true
                                end
                            else
                                log('OUTFIT AUTHORITY rejected malformed native color seq='..seq..': '..tostring(validated))
                                event_ok=true
                            end
                        elseif ev.kind=='save_preset' and type(ev.slot)=='number'
                            and type(ev.parts)=='table' and type(ev.colors)=='table' and type(ev.flags)=='table' then
                            -- SavePreset ONLY populates the pending slot snapshot; NEVER overwrites `current`!
                            local candidate={parts=ev.parts,colors=ev.colors,flags=ev.flags}
                            local ok,validated=pcall(overlay.validate_profile,rname,candidate)
                            if ok then
                                pending_presets[rname..':'..ev.slot]={seq=seq,slot=ev.slot,profile=validated}
                                if seq>(latest_preset_seq[rname] or 0) then latest_preset_seq[rname]=seq end
                                event_ok=true
                            else
                                log('OUTFIT AUTHORITY rejected malformed native save_preset seq='..seq..': '..tostring(validated))
                                event_ok=true
                            end
                        else
                            event_ok=true
                        end
                        if event_ok then
                            consumed_seq[rname]=seq
                            if not blocked_ack and seq>highest_contiguous_ok then
                                highest_contiguous_ok=seq
                            end
                        end
                    elseif not blocked_ack and seq>highest_contiguous_ok then
                        highest_contiguous_ok=seq
                    end
                end
            end
        elseif data.schema==1 then
            for _,entry in ipairs(data.roles or {}) do
                local seq=tonumber(entry.sequence)
                local rname=entry.name
                local id=type(rname)=='string' and overlay.id(rname) or nil
                if id~=nil and seq and seq>math.max(consumed_seq[rname] or 0,acked_seq) and seq<=9007199254740991 then
                    local key=key_for(id,rname)
                    local ok,cur,orig=pcall(function()
                        return overlay.validate_profile(rname,entry.current),
                            entry.original and overlay.validate_profile(rname,entry.original) or nil
                    end)
                    if ok then
                        if orig then storage.seed_original(key,orig,true) end
                        local already=equivalent(storage.get(key),cur)
                        local persisted=already or storage.put_current(key,cur,true)
                        if persisted then
                            consumed_seq[rname]=seq
                            if not already then
                                local rev=bump(key,id,rname,'native_legacy','seq='..seq..' '..compact_summary(cur))
                                changed[key]={id=id,name=rname,rev=rev,kind='legacy',profile=cur}
                                any_current_changed=true
                            end
                            local pseq=tonumber(entry.preset_sequence)
                            if pseq and pseq==seq and type(entry.preset_slot)=='number' then
                                pending_presets[rname..':'..entry.preset_slot]={seq=pseq,slot=entry.preset_slot,profile=cur}
                                if pseq>(latest_preset_seq[rname] or 0) then latest_preset_seq[rname]=pseq end
                            end
                            if not blocked_ack and seq>highest_contiguous_ok then highest_contiguous_ok=seq end
                        else
                            any_failure=true;blocked_ack=true
                        end
                    end
                end
            end
        end
        if any_current_changed then
            publish_once()
        end
        if highest_contiguous_ok>acked_seq then
            if write_ack(status,highest_contiguous_ok) then
                acked_seq=highest_contiguous_ok
                pending_ack_seq=0
            else
                pending_ack_seq=highest_contiguous_ok
                any_failure=true
                if log then log('OUTFIT AUTHORITY ACK write failed seq='..highest_contiguous_ok..'; blocking advance') end
            end
        end
        local complete=(not any_failure) and (not blocked_ack) and (pending_ack_seq==0)
            and (observed<=exported) and (observed<=acked_seq or observed==0)
        return complete,status,changed
    end
    local function commit_current(role_id,role_name,profile,origin)
        local key=key_for(role_id,role_name)
        local validated=role_name and overlay.validate_profile(role_name,profile) or overlay.canonical(profile)
        assert(storage.put_current(key,validated,true),'cannot persist active local outfit')
        local rev=bump(key,role_id,role_name,origin or 'local_edit',compact_summary(validated))
        publish_once()
        return validated,rev
    end
    -- Returns: (committed:bool, drain_complete:bool, profile, rev)
    local function commit_dress_state(role_id,role_name,states,status,origin)
        local ok,fresh_status=drain_native(status)
        if not ok then return false,false,nil,nil end
        local key=key_for(role_id,role_name)
        local profile=storage.get(key)
        if not profile then return false,true,nil,nil end
        local changed=false
        for _,part in ipairs(profile.parts) do
            local current=states[part.type]
            if current and current.good==part.good and (part.stat or 0)~=current.stat then
                part.stat=current.stat~=0 and current.stat or nil
                changed=true
            end
        end
        if not changed then return false,true,nil,nil end
        local validated,rev=commit_current(role_id,role_name,profile,origin or 'dress_state')
        return true,true,validated,rev
    end
    local function save_preset_from_capture(role_id,role_name,slot,status,min_seq)
        local ok,fresh_status=drain_native(status)
        assert(ok,'native clothing guard captures incomplete; preset save deferred')
        local pkey=role_name..':'..tostring(slot)
        local item=pending_presets[pkey]
        pending_presets[pkey]=nil -- always consume/clear on attempt so failed saves cannot replay stale snapshots
        if not item then
            local profile,seq=overlay.preset_capture(fresh_status,role_name,slot)
            if profile and seq then item={seq=seq,slot=slot,profile=profile} end
        end
        local fence=math.max(consumed_presets[pkey] or 0,min_seq or 0)
        assert(item and item.seq>fence and item.seq==(latest_preset_seq[role_name] or item.seq),
            'no fresh preset arguments from original save handler; existing slots kept')
        local key=key_for(role_id,role_name)
        assert(storage.put_slot(key,slot,item.profile,true),'cannot commit local preset slot')
        consumed_presets[pkey]=item.seq
        log(string.format('OUTFIT AUTHORITY preset saved role=%s(%s) slot=%d seq=%d %s',
            key,role_name,slot,item.seq,compact_summary(item.profile)))
        return item.profile,item.seq
    end
    local function save_preset_profile(role_id,role_name,slot,profile)
        local key=key_for(role_id,role_name)
        local validated=role_name and overlay.validate_profile(role_name,profile) or overlay.canonical(profile)
        assert(storage.put_slot(key,slot,validated,true),'cannot commit local preset slot')
        log(string.format('OUTFIT AUTHORITY preset saved role=%s(%s) slot=%d %s',
            key,tostring(role_name or '?'),slot,compact_summary(validated)))
        return validated
    end
    local function activate_preset(role_id,role_name,slot,status,fallback_profile)
        assert(drain_native(status),'pending native captures not drained; preset load deferred')
        local key=key_for(role_id,role_name)
        local profile=storage.get(key,slot) or fallback_profile
        assert(profile,'no local preset in selected slot')
        local validated,rev=commit_current(role_id,role_name,profile,'explicit_preset_load_slot_'..tostring(slot))
        return validated,rev
    end
    return {
        key_for=key_for,
        revision=revision,
        current=function(key) return storage.get(key) end,
        slot=function(key,slot_idx) return storage.get(key,slot_idx) end,
        has_slot=function(key,slot_idx) return storage.get(key,slot_idx)~=nil end,
        on_change=function(fn) change_listeners[#change_listeners+1]=fn end,
        publish=publish_once,
        drain_native=drain_native,
        commit_current=commit_current,
        commit_dress_state=commit_dress_state,
        save_preset_from_capture=save_preset_from_capture,
        save_preset_profile=save_preset_profile,
        activate_preset=activate_preset,
        last_sequence=function() return acked_seq end,
    }
end
return M
