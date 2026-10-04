-- Pure transform math. All positions are Unreal centimetres; quaternions XYZW.
local M={}
function M.finite(x) return type(x)=='number' and x==x and math.abs(x)<1e12 end
function M.vec(v)
    assert(v and M.finite(v.X) and M.finite(v.Y) and M.finite(v.Z),'invalid vector')
    return {X=v.X,Y=v.Y,Z=v.Z}
end
function M.quat(q)
    assert(q and M.finite(q.X) and M.finite(q.Y) and M.finite(q.Z) and M.finite(q.W),'invalid quaternion')
    local n=math.sqrt(q.X*q.X+q.Y*q.Y+q.Z*q.Z+q.W*q.W)
    assert(n>0.99 and n<1.01,'quaternion is not normalized')
    return {X=q.X/n,Y=q.Y/n,Z=q.Z/n,W=q.W/n}
end
function M.transform(t)
    local s=M.vec(t.Scale3D)
    assert(s.X>0.001 and s.Y>0.001 and s.Z>0.001 and s.X<100 and s.Y<100 and s.Z<100,'invalid transform scale')
    return {Translation=M.vec(t.Translation),Rotation=M.quat(t.Rotation),Scale3D=s}
end
function M.inverse(q) return {X=-q.X,Y=-q.Y,Z=-q.Z,W=q.W} end
function M.mul(a,b)
    return M.quat({X=a.W*b.X+a.X*b.W+a.Y*b.Z-a.Z*b.Y,
        Y=a.W*b.Y-a.X*b.Z+a.Y*b.W+a.Z*b.X,
        Z=a.W*b.Z+a.X*b.Y-a.Y*b.X+a.Z*b.W,
        W=a.W*b.W-a.X*b.X-a.Y*b.Y-a.Z*b.Z})
end
function M.rotate(q,v)
    local tx=2*(q.Y*v.Z-q.Z*v.Y); local ty=2*(q.Z*v.X-q.X*v.Z); local tz=2*(q.X*v.Y-q.Y*v.X)
    return {X=v.X+q.W*tx+q.Y*tz-q.Z*ty,Y=v.Y+q.W*ty+q.Z*tx-q.X*tz,Z=v.Z+q.W*tz+q.X*ty-q.Y*tx}
end
function M.yaw(degrees)
    assert(M.finite(degrees),'invalid yaw')
    local h=degrees*math.pi/360;return {X=0,Y=0,Z=math.sin(h),W=math.cos(h)}
end
function M.from_rotator(r)
    assert(M.finite(r.Pitch) and M.finite(r.Yaw) and M.finite(r.Roll),'invalid rotator')
    local p,y,b=r.Pitch*math.pi/360,r.Yaw*math.pi/360,r.Roll*math.pi/360
    local sp,cp,sy,cy,sr,cr=math.sin(p),math.cos(p),math.sin(y),math.cos(y),math.sin(b),math.cos(b)
    -- Unreal FRotator::Quaternion: pitch/roll signs differ from a standard XYZ Euler rotation.
    return M.quat({X=cr*sp*sy-sr*cp*cy,Y=-cr*sp*cy-sr*cp*sy,Z=cr*cp*sy-sr*sp*cy,W=cr*cp*cy+sr*sp*sy})
end
function M.yaw_degrees(q)
    return math.atan(2*(q.W*q.Z+q.X*q.Y),1-2*(q.Y*q.Y+q.Z*q.Z))*180/math.pi
end
function M.pitch_degrees(q)
    q=M.quat(q)
    local s=2*(q.Z*q.X-q.W*q.Y)
    s=math.max(-1,math.min(1,s))
    return math.asin(s)*180/math.pi
end
function M.inverse_position(t,p)
    local v=M.rotate(M.inverse(t.Rotation),{X=p.X-t.Translation.X,Y=p.Y-t.Translation.Y,Z=p.Z-t.Translation.Z})
    return {X=v.X/t.Scale3D.X,Y=v.Y/t.Scale3D.Y,Z=v.Z/t.Scale3D.Z}
end
function M.inverse_vector(t,v)
    local r=M.rotate(M.inverse(t.Rotation),v)
    return {X=r.X/t.Scale3D.X,Y=r.Y/t.Scale3D.Y,Z=r.Z/t.Scale3D.Z}
end
function M.position(t,p)
    local v=M.rotate(t.Rotation,{X=t.Scale3D.X*p.X,Y=t.Scale3D.Y*p.Y,Z=t.Scale3D.Z*p.Z})
    return {X=v.X+t.Translation.X,Y=v.Y+t.Translation.Y,Z=v.Z+t.Translation.Z}
end
function M.identity()
    return {Translation={X=0,Y=0,Z=0},Rotation={X=0,Y=0,Z=0,W=1},Scale3D={X=1,Y=1,Z=1}}
end
function M.close(a,b)
    for _,key in ipairs({'X','Y','Z'}) do
        if math.abs(a.Translation[key]-b.Translation[key])>0.01 or math.abs(a.Scale3D[key]-b.Scale3D[key])>0.0001 then return false end
    end
    local qa,qb=a.Rotation,b.Rotation
    return math.abs(qa.X*qb.X+qa.Y*qb.Y+qa.Z*qb.Z+qa.W*qb.W)>0.999999
end
function M.center(parent,eye_world,heading,head,scale,max_cm)
    -- Unreal composes component TRS without shear. Uniform parent scale keeps
    -- the nested point equation exact; unusual nonuniform parents are rejected.
    assert(math.abs(parent.Scale3D.X-parent.Scale3D.Y)<0.000001 and math.abs(parent.Scale3D.X-parent.Scale3D.Z)<0.000001,'nonuniform VR parent scale is unsupported')
    assert(math.abs(head.Translation.X)<=max_cm and math.abs(head.Translation.Y)<=max_cm and math.abs(head.Translation.Z)<=max_cm,'tracking pose outside configured bounds')
    -- Parent chain may include VROrigin=-88cm. Solve in that parent's frame.
    -- Remove only the entry-time heading; preserve headset pitch/roll and later 6DoF.
    local q=M.mul(M.mul(M.inverse(parent.Rotation),M.yaw(heading)),M.inverse(M.yaw(M.yaw_degrees(head.Rotation))))
    local goal=M.inverse_position(parent,eye_world)
    local offset=M.rotate(q,{X=head.Translation.X*scale.X,Y=head.Translation.Y*scale.Y,Z=head.Translation.Z*scale.Z})
    return M.transform({Translation={X=goal.X-offset.X,Y=goal.Y-offset.Y,Z=goal.Z-offset.Z},Rotation=q,Scale3D=scale})
end
return M
