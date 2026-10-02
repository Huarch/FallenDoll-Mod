return {
    enabled=true,
    -- Supported scope: native Playtest VR; Desktop/Demo/UEVR are excluded.
    max_tracking_cm=1000,
    require_valid_tracking=true,
    -- Optional: follow the original selected animation-camera position only.
    -- Default off until headset comfort is checked. No forced head rotation.
    follow_target_position=false,
    max_follow_step_cm=25,
    shortcuts=true,
    toggle_key='F7', -- Ctrl+F7: original VR POV Enter / Leave
    cycle_key='F8',  -- Ctrl+F8: original VR POV Change
    recenter_key='F9', -- Ctrl+F9: align current head pose once, inside POV only
    menu_key='F4', -- Ctrl+F4: native menu in VR POV
    controls={tracking_reparent=true},
    dance_menu={
        enabled=true,
        refresh_dancer_on_close=true,
    },
    pov_controls={
        enabled=true,
        profile='touch',
        menu=true, -- either thumbstick click; retains native X/A/Y/B POV actions
        grip=true, -- original GrabStart / Grabing / GrabEnd, no Trigger replay
        turn=false, -- optional continuous native turn is not enabled by default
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
