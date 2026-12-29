#!/usr/bin/env python3
from __future__ import annotations
import argparse
import sys
import zipfile
from pathlib import Path

def replace_once(text: str, old: str, new: str, label: str) -> str:
    count = text.count(old)
    if count == 0 and new.strip() in text:
        return text
    if count != 1:
        raise RuntimeError(f"{label}: expected one anchor, found {count}")
    return text.replace(old, new, 1)

def safe_extract(archive: zipfile.ZipFile, output: Path, password: str) -> None:
    root = output.resolve()
    for member in archive.infolist():
        target = (root / member.filename).resolve()
        if target != root and root not in target.parents:
            raise RuntimeError(f"unsafe ZIP path: {member.filename}")
    archive.setpassword(password.encode("utf-8"))
    bad = archive.testzip()
    if bad:
        raise RuntimeError(f"ZIP CRC/password check failed at: {bad}")
    archive.extractall(root)

def patch_sources(root: Path) -> None:
    names = ("hooks.h", "hooks.cpp", "clientdll.cpp", "resolver.cpp",
             "includes.h", "supremacy_csgo.vcxproj", "supremacy_csgo.vcxproj.filters")
    paths = {name: root / name for name in names}
    missing = [str(path) for path in paths.values() if not path.is_file()]
    if missing:
        raise FileNotFoundError("missing required source files: " + ", ".join(missing))

    data = {name: path.read_text(encoding="utf-8-sig") for name, path in paths.items()}

    # Make the helper visible to the existing translation units.
    data["includes.h"] = replace_once(
        data["includes.h"], '#include "resolver.h"\n',
        '#include "resolver.h"\n#include "footyaw_resolver.h"\n',
        "includes.h foot-yaw include")

    h = data["hooks.h"]
    h = replace_once(h, "#pragma once\n", "#pragma once\n\nclass bf_read;\n", "hooks.h bf_read forward")
    h = replace_once(
        h, "using FrameStageNotify_t = void( __thiscall* )( void*, Stage_t );\n",
        "using FrameStageNotify_t = void( __thiscall* )( void*, Stage_t );\n"
        "    using DispatchUserMessage_t = bool( __thiscall* )( void*, int, bf_read& );\n",
        "hooks.h dispatch typedef")
    h = replace_once(
        h, "bool                     TempEntities( void* msg );\n",
        "bool                     TempEntities( void* msg );\n"
        "    bool                     DispatchUserMessage( int msg_type, bf_read& msg_data );\n",
        "hooks.h dispatch method")
    data["hooks.h"] = h

    hooks = data["hooks.cpp"]
    hooks = replace_once(
        hooks, '#include "minhook/MinHook.h"\n',
        '#include "minhook/MinHook.h"\n\n'
        'static void FootYawDebugOutput(const char* message)\n'
        '{\n'
        '    if (!message) return;\n'
        '    OutputDebugStringA("[footyaw] ");\n'
        '    OutputDebugStringA(message);\n'
        '    OutputDebugStringA("\\n");\n'
        '}\n',
        "hooks.cpp debug callback")
    hooks = replace_once(
        hooks, "void Hooks::init()\n{\n\tMH_Initialize();",
        "void Hooks::init()\n{\n\tfootyaw::SetDebugCallback(&FootYawDebugOutput);\n\tMH_Initialize();",
        "hooks.cpp debug enable")
    hooks = replace_once(
        hooks,
        "\tm_client.add(CHLClient::FRAMESTAGENOTIFY, util::force_cast(&Hooks::FrameStageNotify));\n",
        "\tm_client.add(CHLClient::FRAMESTAGENOTIFY, util::force_cast(&Hooks::FrameStageNotify));\n"
        "\tm_client.add(CHLClient::DISPATCHUSERMESSAGE, util::force_cast(&Hooks::DispatchUserMessage));\n",
        "hooks.cpp usermessage VMT hook")
    data["hooks.cpp"] = hooks

    clientdll = data["clientdll.cpp"]
    dispatch = (
        "bool Hooks::DispatchUserMessage(int msg_type, bf_read& msg_data)\n"
        "{\n"
        "    if (msg_type == 25)\n"
        "    {\n"
        "        std::size_t payload_bytes = static_cast<std::size_t>(msg_data.m_nDataBytes);\n"
        "        if (msg_data.m_nDataBits > 0)\n"
        "            payload_bytes = std::min(payload_bytes, (static_cast<std::size_t>(msg_data.m_nDataBits) + 7u) / 8u);\n"
        "\n"
        "        if (msg_data.m_pDataIn && payload_bytes > 0 && payload_bytes <= 65536u && g_csgo.m_globals)\n"
        "        {\n"
        "            const auto* payload = reinterpret_cast<const std::uint8_t*>(msg_data.m_pDataIn);\n"
        "            g_footyaw_store.ParseAndStore(payload, payload_bytes, g_csgo.m_globals->m_curtime);\n"
        "        }\n"
        "        else\n"
        "        {\n"
        "            footyaw::DebugLog(\"type-25 message had no usable bf_read payload: ptr=%p bytes=%zu bits=%d\",\n"
        "                static_cast<const void*>(msg_data.m_pDataIn), payload_bytes, msg_data.m_nDataBits);\n"
        "        }\n"
        "    }\n"
        "\n"
        "    return g_hooks.m_client.GetOldMethod< DispatchUserMessage_t >( CHLClient::DISPATCHUSERMESSAGE )( this, msg_type, msg_data );\n"
        "}\n\n"
    )
    clientdll = replace_once(clientdll, "void Hooks::Shutdown()\n{\n", dispatch + "void Hooks::Shutdown()\n{\n", "clientdll.cpp dispatch implementation")
    clientdll = replace_once(
        clientdll, "void Hooks::LevelShutdown()\n{\n\tg_aimbot.reset();\n",
        "void Hooks::LevelShutdown()\n{\n\tg_aimbot.reset();\n\tg_footyaw_store.Clear();\n",
        "clientdll.cpp clear samples")
    data["clientdll.cpp"] = clientdll

    resolver = data["resolver.cpp"]
    helper = (
        "static void GetNetworkFootYawOffsets(Player* player, float& min_yaw, float& max_yaw)\n"
        "{\n"
        "    min_yaw = -58.f;\n"
        "    max_yaw = 58.f;\n"
        "    if (!player) return;\n"
        "    auto* state = player->m_PlayerAnimState();\n"
        "    if (!state) return;\n"
        "    float width = math::Lerp(std::clamp(state->m_speed_as_portion_of_run_top_speed, 0.f, 1.f),\n"
        "        1.f, math::Lerp(state->m_walk_run_transition, 0.8f, 0.5f));\n"
        "    if (state->m_anim_duck_amount > 0.f)\n"
        "        width = math::Lerp(state->m_anim_duck_amount * std::clamp(state->m_speed_as_portion_of_crouch_top_speed, 0.f, 1.f), width, 0.5f);\n"
        "    min_yaw = state->m_aim_yaw_min * width;\n"
        "    max_yaw = state->m_aim_yaw_max * width;\n"
        "    if (min_yaw > max_yaw) std::swap(min_yaw, max_yaw);\n"
        "}\n\n"
        "static void AppendNetworkFootYawCandidates(LagRecord* record, std::vector<float>& angles)\n"
        "{\n"
        "    if (!record || !record->m_player || !g_csgo.m_globals) return;\n"
        "    footyaw::Sample sample{};\n"
        "    if (!g_footyaw_store.Get(record->m_player->index(), g_csgo.m_globals->m_curtime, sample)) return;\n"
        "    float min_yaw = -58.f, max_yaw = 58.f;\n"
        "    GetNetworkFootYawOffsets(record->m_player, min_yaw, max_yaw);\n"
        "    const std::size_t old_count = angles.size();\n"
        "    auto add_candidate = [&](float offset) {\n"
        "        const float candidate = math::NormalizedAngle(sample.yaw + offset);\n"
        "        for (const float existing : angles)\n"
        "            if (std::fabs(math::NormalizedAngle(existing - candidate)) <= 1.f) return;\n"
        "        angles.emplace_back(candidate);\n"
        "    };\n"
        "    for (float offset = min_yaw; offset <= max_yaw; offset += 10.f) add_candidate(offset);\n"
        "    add_candidate(max_yaw);\n"
        "    footyaw::DebugLog(\"added network-foot-yaw candidates: entity=%d foot_yaw=%.1f LBY=%.1f range=[%.1f, %.1f] added=%zu\",\n"
        "        record->m_player->index(), sample.yaw, record->m_body, min_yaw, max_yaw, angles.size() - old_count);\n"
        "}\n\n"
    )
    resolver = replace_once(
        resolver,
        "std::pair<float, float> SelectBest( std::array<float, num_buckets> track, AimPlayer* data, LagRecord* record, std::vector<float>& angles, const int& clamp_preference )\n",
        helper + "std::pair<float, float> SelectBest( std::array<float, num_buckets> track, AimPlayer* data, LagRecord* record, std::vector<float>& angles, const int& clamp_preference )\n",
        "resolver network foot-yaw helpers")
    resolver = replace_once(
        resolver,
        "\tfloat best_chance = -FLT_MAX;\n\tfloat best_angle = -1.f;\n",
        "\tfloat best_chance = -FLT_MAX;\n\tfloat best_angle = -1.f;\n"
        "\tfootyaw::Sample network_foot_yaw{};\n"
        "\tconst float network_time = g_csgo.m_globals ? g_csgo.m_globals->m_curtime : 0.f;\n"
        "\tconst bool has_network_foot_yaw = record && record->m_player && g_csgo.m_globals\n"
        "\t\t&& g_footyaw_store.Get(record->m_player->index(), network_time, network_foot_yaw);\n"
        "\tfloat network_min_yaw = -58.f, network_max_yaw = 58.f;\n"
        "\tif (record && record->m_player) GetNetworkFootYawOffsets(record->m_player, network_min_yaw, network_max_yaw);\n",
        "resolver network sample selection state")
    resolver = replace_once(
        resolver,
        "\t\tauto& cur = track[ get_bucket( ang ) ];\n\n\t\tif ( cur > best_chance )\n\t\t{\n\t\t\tbest_chance = cur;\n",
        "\t\tauto& cur = track[ get_bucket( ang ) ];\n"
        "\t\tfloat candidate_chance = cur;\n"
        "\t\tif ( has_network_foot_yaw )\n"
        "\t\t{\n"
        "\t\t\tconst float foot_weight = footyaw::EyeYawWeight(network_foot_yaw, ang, record->m_body,\n"
        "\t\t\t\tnetwork_min_yaw, network_max_yaw, network_time);\n"
        "\t\t\tcandidate_chance += foot_weight * 2.5f;\n"
        "\t\t\tfootyaw::DebugLog(\"candidate weight: entity=%d eye_yaw=%.1f foot_yaw=%.1f track=%.3f foot_weight=%.3f combined=%.3f\",\n"
        "\t\t\t\trecord->m_player->index(), ang, network_foot_yaw.yaw, cur, foot_weight, candidate_chance);\n"
        "\t\t}\n\n"
        "\t\tif ( candidate_chance > best_chance )\n\t\t{\n\t\t\tbest_chance = candidate_chance;\n",
        "resolver candidate scoring")
    resolver = replace_once(
        resolver,
        "\treturn { best_chance, best_angle };\n",
        "\tif (has_network_foot_yaw)\n"
        "\t\tfootyaw::DebugLog(\"selected eye_yaw=%.1f for entity=%d from network foot_yaw=%.1f age=%.3f score=%.3f\",\n"
        "\t\t\tbest_angle, record->m_player->index(), network_foot_yaw.yaw, network_time - network_foot_yaw.received_at, best_chance);\n"
        "\treturn { best_chance, best_angle };\n",
        "resolver selected candidate log")
    resolver = replace_once(
        resolver,
        "\trecord->m_eye_angles.y = SelectBest( GetTrack( data, record, clamp_preference ), data, record, angles, clamp_preference ).second;\n",
        "\tAppendNetworkFootYawCandidates(record, angles);\n"
        "\trecord->m_eye_angles.y = SelectBest( GetTrack( data, record, clamp_preference ), data, record, angles, clamp_preference ).second;\n",
        "resolver append network candidates")
    data["resolver.cpp"] = resolver

    project = data["supremacy_csgo.vcxproj"]
    project = replace_once(
        project, '    <ClCompile Include="resolver.cpp" />\n',
        '    <ClCompile Include="resolver.cpp" />\n    <ClCompile Include="footyaw_resolver.cpp" />\n',
        "project compile item")
    data["supremacy_csgo.vcxproj"] = project

    filters = data["supremacy_csgo.vcxproj.filters"]
    if "footyaw_resolver.cpp" not in filters:
        filters = replace_once(
            filters, "</Project>",
            '  <ItemGroup>\n'
            '    <ClCompile Include="footyaw_resolver.cpp">\n'
            '      <Filter>lagcomp\\resolver</Filter>\n'
            '    </ClCompile>\n'
            '    <ClInclude Include="footyaw_resolver.h">\n'
            '      <Filter>lagcomp\\resolver</Filter>\n'
            '    </ClInclude>\n'
            '  </ItemGroup>\n</Project>',
            "project filters items")
    data["supremacy_csgo.vcxproj.filters"] = filters

    # Install helper source files in the project root.
    helper_dir = Path(__file__).resolve().parent / "src"
    for filename in ("footyaw_resolver.h", "footyaw_resolver.cpp"):
        source_file = helper_dir / filename
        if not source_file.is_file():
            raise FileNotFoundError(f"helper source missing beside patcher: {source_file}")

    # All anchors are validated before the first source write.
    for name, content in data.items():
        paths[name].write_text(content, encoding="utf-8", newline="\n")
    for filename in ("footyaw_resolver.h", "footyaw_resolver.cpp"):
        target = root / filename
        target.write_text((helper_dir / filename).read_text(encoding="utf-8"), encoding="utf-8", newline="\n")

def main() -> int:
    parser = argparse.ArgumentParser(description="Integrate network foot-yaw sampling and resolver weighting.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--archive", type=Path, help="password-protected source ZIP")
    group.add_argument("--source", type=Path, help="already-extracted folder containing hooks.cpp and resolver.cpp")
    parser.add_argument("--password", default="hvh.net", help="ZIP password (default: hvh.net)")
    parser.add_argument("--output", type=Path, default=Path("grimacehackz-footyaw-build"))
    args = parser.parse_args()
    try:
        if args.archive:
            if not args.archive.is_file():
                parser.error(f"archive not found: {args.archive}")
            args.output.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(args.archive) as zf:
                safe_extract(zf, args.output, args.password)
            root = args.output / "grimacehackz"
        else:
            root = args.source
        if not root.is_dir():
            raise FileNotFoundError(f"source directory not found: {root}")
        patch_sources(root)
    except (OSError, RuntimeError, zipfile.BadZipFile) as exc:
        print(f"Foot-yaw integration failed: {exc}", file=sys.stderr)
        print("No partially validated source edits were written.", file=sys.stderr)
        return 1
    print(f"Integrated foot-yaw network hook and resolver weighting in: {root.resolve()}")
    print("Added footyaw_resolver.cpp to the Visual Studio project.")
    print("Debug output uses OutputDebugStringA; check Visual Studio Output -> Debug.")
    print("Build and verify a 'network sample' log before gameplay testing.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
