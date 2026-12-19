return {
    enabled=true,
    -- Supported scope: native Playtest VR; Desktop/Demo/UEVR are excluded.
    max_tracking_cm=1000,
    require_valid_tracking=true,
    -- Optional: follow the original selected animation-camera position only.
    -- Default off until headset comfort is checked. No forced head rotation.
    follow_target_position=false,
    max_follow_step_cm=25,
    shortcuts=false, -- native VR controls are entirely on the selected hand
    toggle_key='F7', -- Ctrl+F7: original VR POV Enter / Leave
    cycle_key='F8',  -- Ctrl+F8: original VR POV Change
    recenter_key='F9', -- Ctrl+F9: align current head pose once, inside POV only
    menu_key='F4', -- Ctrl+F4: native menu in VR POV
    controls={tracking_reparent=true},
    -- Missing sections in preserved older configs use the same module defaults.
    view_rotation={enabled=true,deadzone=0.25,yaw_degrees_per_second=90,pitch_degrees_per_second=60,
        pitch_limit_degrees=80,hmd_aligned_pitch=true,auto_level_on_exit=true,invert_pitch=false,
        resume_grip_after_center=true,resume_grip_delay=0.15,max_dt=0.05,max_gap=0.25},
    -- Full stick: 1 normalized unit/s; outside deadzone, lighter pressure is
    -- proportional. Optional blend_rate / speed_rate override the common rate.
    -- Preserved former rate=0.3 migrates to 1; other custom rates are retained.
    pose_controls={enabled=true,deadzone=0.35,cross_axis_deadzone=0.55,invert_speed_y=false,
        rate=1,max_dt=0.1,max_gap=0.25},
    singlehand={
        enabled=true,
        hand='Right', -- Left mirrors A to X; B/Y keep their native exit behavior
        experimental_native_mapping=true,
        mapping_priority=30000,
        press_threshold=0.65,
        release_threshold=0.25,
    },
    touch_feedback={
        enabled=true,
        haptics=true,
        reactions=true, -- existing normal-idle component/data; never active H/dance
        sample_hz=30,
        enter_amplitude=0.16,
        stroke_amplitude=0.08,
        max_amplitude=0.35,
        pulse_duration=0.04,
        stroke_hz=4,
        stroke_speed_cm_s=3,
        reentry_cooldown=0.5,
        reaction_dwell=0.25,
        reaction_cooldown=4,
        max_hand_jump_cm=30,
        -- Exact native Head/Breast/Hip groups; existing idle data is required.
        bone_parts={
            M_Head=0,Erika_Hair=0,Head=0,neck_01=0,FACIAL_C_FacialRoot=0,
            M_Spine4=1,R_Breast=1,L_Breast=1,R_Breast1=1,L_Breast1=1,
            M_Spine3=1,spine_02=1,spine_03=1,breast_r=1,breast_l=1,
            M_Spine1=2,M_Spine2=2,R_Buttock1_SR=2,L_Buttock1_SR=2,
            R_Back_Thigh_ST=2,L_Back_Thigh_ST=2,M_Hips=2,M_AbdomenMiddle2_ST=2,
            L_Back_Thigh_SRT=2,R_Back_Thigh_SRT=2,pelvis=2,spine_01=2,
        },
    },
    grip_controls={
        enabled=true,
        profile='touch',
        experimental_native_mapping=true, -- registered/read back; headset consumption unverified
        mapping_priority=20000,
        press_threshold=0.65,
        release_threshold=0.25,
        max_step_cm=25,
        max_hand_jump_cm=30,
    },
    dance_menu={
        enabled=false, -- Dance uses native Playtest controls since v0.6.10
        refresh_dancer_on_close=true,
    },
    pov_visibility={
        enabled=true, -- follow current local H whole-person hide setting
    },
    pov_controls={
        enabled=true,
        profile='touch',
        menu=true, -- legacy only; singlehand owns A/X menu and stick-click cycle
        grip=true, -- legacy fallback only when grip_controls is explicitly disabled
        turn=true,
        snap_turn_degrees=30, -- one turn per neutral-to-deflected stick gesture in POV
        require_controller_tracking=true,
        grip_press_threshold=0.8,
        grip_release_threshold=0.25,
    },
    gesture={
        enabled=false,
        profile='touch',
        experimental_native_mapping=true,
        press_threshold=0.8,
        release_threshold=0.25,
        mapping_priority=10000,
    },
}
