#!/usr/bin/env python3
"""
Extract and patch the Grimacehackz source archive with persistent jump-apex air-stop.
The original archive is left unchanged.
"""
from __future__ import annotations
import argparse
import sys
import zipfile
from pathlib import Path


def replace_once(source: str, old: str, new: str, label: str) -> str:
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"{label}: expected exactly one matching source block, found {count}. "
            "The archive may be a different revision; no files were written."
        )
    return source.replace(old, new, 1)


def patch_sources(root: Path) -> None:
    movement_h = root / "movement.h"
    movement_cpp = root / "movement.cpp"
    client_cpp = root / "client.cpp"
    aimbot_cpp = root / "aimbot.cpp"
    menu_cpp = root / "menu.cpp"

    for path in (movement_h, movement_cpp, client_cpp, aimbot_cpp, menu_cpp):
        if not path.is_file():
            raise FileNotFoundError(f"Required source file not found: {path}")

    # Read and validate all source anchors before writing any file.
    contents = {
        movement_h: movement_h.read_text(encoding="utf-8"),
        movement_cpp: movement_cpp.read_text(encoding="utf-8"),
        client_cpp: client_cpp.read_text(encoding="utf-8"),
        aimbot_cpp: aimbot_cpp.read_text(encoding="utf-8"),
        menu_cpp: menu_cpp.read_text(encoding="utf-8"),
    }

    h = contents[movement_h]
    h = replace_once(
        h,
        "\tbool m_stop_the_fakewalk;\n",
        "\tbool m_stop_the_fakewalk;\n"
        "\n"
        "\t// Jump-apex / persistent air-stop state.\n"
        "\tfloat m_previous_vertical_velocity = 0.f;\n"
        "\tint m_apex_command_number = -1;\n"
        "\tint m_air_stop_start_command = -1;\n"
        "\tbool m_air_stop_active = false;\n",
        "movement.h state",
    )
    h = replace_once(
        h,
        "\tvoid NullVelocity( CUserCmd* cmd );\n",
        "\tvoid NullVelocity( CUserCmd* cmd );\n"
        "\tvoid UpdateJumpApex();\n"
        "\tbool IsAtJumpApex() const;\n"
        "\tvoid StartAirStop();\n"
        "\tvoid ApplyAirStop( CUserCmd* cmd );\n",
        "movement.h declarations",
    )

    m = contents[movement_cpp]
    old_null_velocity = (
        "void Movement::NullVelocity( CUserCmd* cmd )\n"
        "{\n"
        "\tvec3_t vel = g_ctx.m_local->m_vecVelocity();\n"
        "\n"
        "\tif ( vel.length() <= 30.f )\n"
        "\t{\n"
        "\t\tcmd->m_forward_move = cmd->m_side_move = 0.f;\n"
        "\t\treturn;\n"
        "\t}\n"
        "\n"
        "\tang_t direction;\n"
        "\tmath::VectorAngles( vel, direction );\n"
        "\n"
        "\tang_t view_angles;\n"
        "\tg_csgo.m_engine->GetViewAngles( view_angles );\n"
        "\n"
        "\tdirection.y = view_angles.y - direction.y;\n"
        "\n"
        "\tvec3_t forward;\n"
        "\tmath::AngleVectors( direction, &forward );\n"
        "\n"
        "\tconst vec3_t negative_forward_direction = forward * -g_csgo.cl_forwardspeed->GetFloat();\n"
        "\tconst vec3_t negative_side_direction = forward * -g_csgo.cl_sidespeed->GetFloat();\n"
        "\n"
        "\tcmd->m_forward_move = negative_forward_direction.x;\n"
        "\tcmd->m_side_move = negative_side_direction.y;\n"
        "}\n"
    )
    new_null_velocity = (
        "void Movement::NullVelocity( CUserCmd* cmd )\n"
        "{\n"
        "\tif ( !cmd || !g_ctx.m_local )\n"
        "\t\treturn;\n"
        "\n"
        "\tconst vec3_t vel = g_ctx.m_local->m_vecVelocity();\n"
        "\tconst float speed = vel.length_2d();\n"
        "\n"
        "\tif ( speed <= 30.f )\n"
        "\t{\n"
        "\t\tcmd->m_forward_move = cmd->m_side_move = 0.f;\n"
        "\t\treturn;\n"
        "\t}\n"
        "\n"
        "\t// Movement input is a 2D vector. Ignore vertical velocity when\n"
        "\t// calculating the counter-strafe direction.\n"
        "\tang_t view_angles;\n"
        "\tg_csgo.m_engine->GetViewAngles( view_angles );\n"
        "\n"
        "\tconst float view_yaw = view_angles.y * 0.017453292519943295f;\n"
        "\tconst float counter_yaw = std::atan2( -vel.y, -vel.x ) - view_yaw;\n"
        "\tconst float max_move_speed = std::max( {\n"
        "\t\tg_csgo.cl_forwardspeed->GetFloat(),\n"
        "\t\tg_csgo.cl_backspeed->GetFloat(),\n"
        "\t\tg_csgo.cl_sidespeed->GetFloat()\n"
        "\t} );\n"
        "\n"
        "\tcmd->m_forward_move = std::cos( counter_yaw ) * max_move_speed;\n"
        "\t// Source right-vector Y is negative at zero yaw, so side input\n"
        "\t// must use the inverse sine sign to oppose world-space velocity.\n"
        "\tcmd->m_side_move = -std::sin( counter_yaw ) * max_move_speed;\n"
        "}\n"
        "\n"
        "void Movement::UpdateJumpApex()\n"
        "{\n"
        "\tif ( !g_ctx.m_local || !g_ctx.m_local->alive() || !g_ctx.m_cmd )\n"
        "\t{\n"
        "\t\tm_previous_vertical_velocity = 0.f;\n"
        "\t\tm_apex_command_number = -1;\n"
        "\t\tm_air_stop_active = false;\n"
        "\t\tm_air_stop_start_command = -1;\n"
        "\t\treturn;\n"
        "\t}\n"
        "\n"
        "\tconst int move_type = g_ctx.m_local->m_MoveType();\n"
        "\tconst bool invalid_move_type = move_type == MOVETYPE_LADDER\n"
        "\t\t|| move_type == MOVETYPE_NOCLIP\n"
        "\t\t|| move_type == MOVETYPE_OBSERVER;\n"
        "\tconst bool on_ground = ( g_ctx.m_flags & FL_ONGROUND )\n"
        "\t\t|| ( g_ctx.m_local->m_fFlags() & FL_ONGROUND );\n"
        "\n"
        "\tif ( invalid_move_type || on_ground )\n"
        "\t{\n"
        "\t\tm_previous_vertical_velocity = 0.f;\n"
        "\t\tm_apex_command_number = -1;\n"
        "\t\tm_air_stop_active = false;\n"
        "\t\tm_air_stop_start_command = -1;\n"
        "\t\treturn;\n"
        "\t}\n"
        "\n"
        "\tconst float vertical_velocity = g_ctx.m_local->m_vecVelocity().z;\n"
        "\tconst int command_number = g_ctx.m_cmd->m_command_number;\n"
        "\n"
        "\t// Detect the positive-to-nonpositive Z-velocity crossing once per command.\n"
        "\tif ( m_previous_vertical_velocity > 0.f && vertical_velocity <= 0.f )\n"
        "\t\tm_apex_command_number = command_number;\n"
        "\n"
        "\tm_previous_vertical_velocity = vertical_velocity;\n"
        "\n"
        "\tif ( m_apex_command_number >= 0\n"
        "\t\t&& command_number - m_apex_command_number > game::TIME_TO_TICKS( 0.1f ) )\n"
        "\t{\n"
        "\t\tm_apex_command_number = -1;\n"
        "\t}\n"
        "}\n"
        "\n"
        "bool Movement::IsAtJumpApex() const\n"
        "{\n"
        "\tif ( !g_ctx.m_cmd || m_apex_command_number < 0 )\n"
        "\t\treturn false;\n"
        "\n"
        "\tconst int age = g_ctx.m_cmd->m_command_number - m_apex_command_number;\n"
        "\treturn age >= 0 && age <= game::TIME_TO_TICKS( 0.1f );\n"
        "}\n"
        "\n"
        "void Movement::StartAirStop()\n"
        "{\n"
        "\t// Do not move the start tick forward while the apex window is latched.\n"
        "\tif ( m_air_stop_active || !g_ctx.m_cmd )\n"
        "\t\treturn;\n"
        "\n"
        "\tm_air_stop_active = true;\n"
        "\tm_air_stop_start_command = g_ctx.m_cmd->m_command_number;\n"
        "}\n"
        "\n"
        "void Movement::ApplyAirStop( CUserCmd* cmd )\n"
        "{\n"
        "\tif ( !m_air_stop_active )\n"
        "\t\treturn;\n"
        "\n"
        "\tif ( !cmd || !g_ctx.m_local || !g_ctx.m_local->alive() )\n"
        "\t{\n"
        "\t\tm_air_stop_active = false;\n"
        "\t\tm_air_stop_start_command = -1;\n"
        "\t\treturn;\n"
        "\t}\n"
        "\n"
        "\tconst int move_type = g_ctx.m_local->m_MoveType();\n"
        "\tconst bool invalid_move_type = move_type == MOVETYPE_LADDER\n"
        "\t\t|| move_type == MOVETYPE_NOCLIP\n"
        "\t\t|| move_type == MOVETYPE_OBSERVER;\n"
        "\tconst bool on_ground = ( g_ctx.m_flags & FL_ONGROUND )\n"
        "\t\t|| ( g_ctx.m_local->m_fFlags() & FL_ONGROUND );\n"
        "\tconst int elapsed = cmd->m_command_number - m_air_stop_start_command;\n"
        "\n"
        "\t// Landing, invalid movement, or a safety timeout ends the stop state.\n"
        "\tif ( invalid_move_type || on_ground || elapsed < 0\n"
        "\t\t|| elapsed > game::TIME_TO_TICKS( 0.5f ) )\n"
        "\t{\n"
        "\t\tm_air_stop_active = false;\n"
        "\t\tm_air_stop_start_command = -1;\n"
        "\t\treturn;\n"
        "\t}\n"
        "\n"
        "\tconst vec3_t vel = g_ctx.m_local->m_vecVelocity();\n"
        "\tconst float speed = vel.length_2d();\n"
        "\tif ( speed <= 4.f )\n"
        "\t{\n"
        "\t\tcmd->m_forward_move = cmd->m_side_move = 0.f;\n"
        "\t\tm_air_stop_active = false;\n"
        "\t\tm_air_stop_start_command = -1;\n"
        "\t\treturn;\n"
        "\t}\n"
        "\n"
        "\tconst float interval = std::max( g_csgo.m_globals->m_interval, 0.001f );\n"
        "\tauto* air_accel_var = g_csgo.m_cvar->FindVar( HASH( \"sv_airaccelerate\" ) );\n"
        "\tconst float air_accel = air_accel_var\n"
        "\t\t? std::max( air_accel_var->GetFloat(), 0.1f )\n"
        "\t\t: 12.f;\n"
        "\n"
        "\tfloat max_speed = 260.f;\n"
        "\tif ( g_ctx.m_weapon_info )\n"
        "\t{\n"
        "\t\tmax_speed = g_ctx.m_local->m_bIsScoped()\n"
        "\t\t\t? g_ctx.m_weapon_info->m_max_player_speed_alt\n"
        "\t\t\t: g_ctx.m_weapon_info->m_max_player_speed;\n"
        "\t}\n"
        "\tif ( max_speed <= 0.f )\n"
        "\t\tmax_speed = 260.f;\n"
        "\n"
        "\t// AirAccelerate uses uncapped wishspeed for accelspeed. This adaptive\n"
        "\t// wishspeed reduces the low-speed overshoot from a fixed full-input stop.\n"
        "\tconst float wish_speed = std::min( max_speed, speed / ( air_accel * interval ) );\n"
        "\n"
        "\tang_t view_angles;\n"
        "\tg_csgo.m_engine->GetViewAngles( view_angles );\n"
        "\tconst float view_yaw = view_angles.y * 0.017453292519943295f;\n"
        "\tconst float counter_yaw = std::atan2( -vel.y, -vel.x ) - view_yaw;\n"
        "\n"
        "\tcmd->m_forward_move = std::cos( counter_yaw ) * wish_speed;\n"
        "\tcmd->m_side_move = -std::sin( counter_yaw ) * wish_speed;\n"
        "}\n"
    )
    m = replace_once(m, old_null_velocity, new_null_velocity, "movement.cpp NullVelocity")

    c = contents[client_cpp]
    c = replace_once(
        c,
        "\tg_movement.FakeWalk();\n",
        "\tg_movement.FakeWalk();\n"
        "\t// Continue an armed air-stop before prediction so the predicted\n"
        "\t// velocity/accuracy state includes the counter-strafe.\n"
        "\tg_movement.ApplyAirStop( m_cmd );\n",
        "client.cpp early air-stop",
    )
    c = replace_once(
        c,
        "\t// predict 1 tick ahead.\n"
        "\tg_inputpred.predict();\n\n"
        "\tg_inputpred.GetDatamap( g_inputpred.og_predicted );",
        "\tg_inputpred.predict();\n"
        "\tg_movement.UpdateJumpApex();\n\n"
        "\tg_inputpred.GetDatamap( g_inputpred.og_predicted );",
        "client.cpp apex sampling",
    )
    c = replace_once(
        c,
        "\tg_hvh.AntiAim();\n",
        "\tg_hvh.AntiAim();\n"
        "\t// Re-apply after anti-aim so the final command remains a counter-strafe.\n"
        "\tg_movement.ApplyAirStop( m_cmd );\n",
        "client.cpp final air-stop",
    )

    a = contents[aimbot_cpp]
    a = replace_once(
        a,
        "\tif ( !best.player || !best.record )\n"
        "\t\treturn;\n",
        "\tif ( !best.player || !best.record )\n"
        "\t\treturn;\n"
        "\n"
        "\t// Reuse the existing jump-stop option for any weapon handled by the aimbot.\n"
        "\t// ScanPlayer has already accepted the target against active weapon settings.\n"
        "\tif ( g_Variables.m_bools[ \"aimbot_jump_stop\" ]\n"
        "\t\t&& !( g_ctx.m_flags & FL_ONGROUND )\n"
        "\t\t&& !( g_ctx.m_local->m_fFlags() & FL_ONGROUND )\n"
        "\t\t&& g_movement.IsAtJumpApex() )\n"
        "\t{\n"
        "\t\tg_movement.StartAirStop();\n"
        "\t}\n",
        "aimbot.cpp apex trigger",
    )

    contents[movement_h] = h
    contents[movement_cpp] = m
    contents[client_cpp] = c
    contents[aimbot_cpp] = a
    contents[menu_cpp] = replace_once(
        contents[menu_cpp], '"jump-scout"', '"jump-shot"', "menu.cpp option label"
    )

    for path, text in contents.items():
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path, help="Grimacehackz ZIP archive")
    parser.add_argument("--password", required=True, help="ZIP password")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("grimacehackz-air-apex-stop"),
        help="directory for the extracted and patched source tree",
    )
    args = parser.parse_args()

    if not args.archive.is_file():
        parser.error(f"Archive does not exist: {args.archive}")

    args.output.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(args.archive) as archive:
            archive.setpassword(args.password.encode("utf-8"))
            output_root = args.output.resolve()
            for member in archive.infolist():
                destination = (output_root / member.filename).resolve()
                if destination != output_root and output_root not in destination.parents:
                    raise RuntimeError(f"Unsafe ZIP member path: {member.filename}")
            bad_member = archive.testzip()
            if bad_member:
                raise RuntimeError(f"ZIP CRC check failed for {bad_member}")
            archive.extractall(output_root)

        source_root = args.output / "grimacehackz"
        patch_sources(source_root)
    except (RuntimeError, OSError, zipfile.BadZipFile) as exc:
        print(f"Patch failed: {exc}", file=sys.stderr)
        print("The original ZIP was not modified.", file=sys.stderr)
        return 1

    print(f"Patched source tree: {source_root.resolve()}")
    print("The existing jump-scout checkbox now arms apex-triggered Scout air-stop.")
    print("Review the changes and build with the project's original toolchain.")
    print("The original password-protected ZIP remains unchanged.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
