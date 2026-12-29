#!/usr/bin/env python3
"""
Patch Grimacehackz with spotted-entity foot-yaw resolver input and animation-based LBY timing.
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


def replace_function(source: str, start: str, end: str, replacement: str, label: str) -> str:
    if source.count(start) != 1:
        raise RuntimeError(f"{label}: expected one function start, found {source.count(start)}")
    start_at = source.index(start)
    end_at = source.find(end, start_at + len(start))
    if end_at < 0:
        raise RuntimeError(f"{label}: could not find the following function/comment anchor")
    return source[:start_at] + replacement + source[end_at:]


def safe_extract(archive_path: Path, password: str, output_root: Path) -> None:
    output_root.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path) as archive:
        archive.setpassword(password.encode("utf-8"))
        root = output_root.resolve()
        for member in archive.infolist():
            destination = (root / member.filename).resolve()
            if destination != root and root not in destination.parents:
                raise RuntimeError(f"Unsafe ZIP member path: {member.filename}")
        bad_member = archive.testzip()
        if bad_member:
            raise RuntimeError(f"ZIP CRC check failed for {bad_member}")
        archive.extractall(root)


def patch_sources(root: Path) -> None:
    paths = {
        "aimbot_h": root / "aimbot.h",
        "resolver_h": root / "resolver.h",
        "resolver_cpp": root / "resolver.cpp",
        "hooks_h": root / "hooks.h",
        "hooks_cpp": root / "hooks.cpp",
    }
    for path in paths.values():
        if not path.is_file():
            raise FileNotFoundError(f"Required source file not found: {path}")

    # Read and validate all source files before writing any changes.
    src = {key: path.read_text(encoding="utf-8-sig") for key, path in paths.items()}

    # Store a per-entity foot-yaw sample independently of lag records. The message can
    # arrive while a player is dormant, and the sample must not outlive its entity.
    a = src["aimbot_h"]
    a = replace_once(
        a,
        "\tfloat m_min_feet_yaw;\n",
        "\tfloat m_min_feet_yaw;\n"
        "\n"
        "\t// Server spotted-entity foot-yaw sample (intermittent, short-lived).\n"
        "\tfloat m_network_foot_yaw = 0.f;\n"
        "\tfloat m_network_foot_yaw_time = -1.f;\n"
        "\tvec3_t m_network_foot_yaw_origin{};\n"
        "\tfloat m_network_foot_yaw_spawn = -1.f;\n"
        "\tPlayer* m_network_foot_yaw_owner = nullptr;\n"
        "\tint m_network_foot_yaw_samples = 0;\n"
        "\tbool m_network_foot_yaw_valid = false;\n",
        "aimbot.h foot-yaw storage",
    )
    rh = src["resolver_h"]
    rh = replace_once(
        rh,
        "\tvoid OnBodyUpdate(Player* player, float value);\n",
        "\tvoid OnBodyUpdate(Player* player, float value);\n"
        "\tvoid ProcessSpottedEntityMessage(const unsigned char* bytes, size_t size);\n"
        "\tvoid OnSpottedEntityUpdate(int entity_index, float foot_yaw);\n"
        "\tbool GetNetworkFootYaw(AimPlayer* data, LagRecord* record, float& foot_yaw) const;\n",
        "resolver.h spotted-message declarations",
    )

    # Minimal protobuf wire decoder. It deliberately reads only fields needed by the
    # resolver and safely skips all other known protobuf wire types.
    rc = src["resolver_cpp"]
    rc = replace_once(
        rc,
        "void Resolver::MatchShot( AimPlayer* data, LagRecord* record )\n",
        r'''namespace
{
	bool ReadSpottedVarInt(const unsigned char*& cursor, const unsigned char* end, unsigned long long& value)
	{
		value = 0;
		for (unsigned int shift = 0; shift < 70 && cursor < end; shift += 7)
		{
			const unsigned char byte = *cursor++;
			if (shift == 63 && (byte & 0xFE))
				return false;

			value |= static_cast<unsigned long long>(byte & 0x7F) << shift;
			if (!(byte & 0x80))
				return true;
		}

		return false;
	}

	bool SkipSpottedField(const unsigned char*& cursor, const unsigned char* end, unsigned int wire_type)
	{
		unsigned long long length = 0;
		switch (wire_type)
		{
		case 0:
			return ReadSpottedVarInt(cursor, end, length);
		case 1:
			if (static_cast<size_t>(end - cursor) < 8)
				return false;
			cursor += 8;
			return true;
		case 2:
			if (!ReadSpottedVarInt(cursor, end, length) || length > static_cast<unsigned long long>(end - cursor))
				return false;
			cursor += static_cast<size_t>(length);
			return true;
		case 5:
			if (static_cast<size_t>(end - cursor) < 4)
				return false;
			cursor += 4;
			return true;
		default:
			return false;
		}
	}

	bool ParseSpottedEntityUpdate(const unsigned char* bytes, size_t size, int& entity_index, int& foot_yaw)
	{
		const unsigned char* cursor = bytes;
		const unsigned char* end = bytes + size;
		bool has_index = false;
		bool has_yaw = false;

		while (cursor < end)
		{
			unsigned long long key = 0;
			if (!ReadSpottedVarInt(cursor, end, key) || key == 0)
				return false;

			const unsigned int field = static_cast<unsigned int>(key >> 3);
			const unsigned int wire_type = static_cast<unsigned int>(key & 7);
			if (field == 1 && wire_type == 0)
			{
				unsigned long long value = 0;
				if (!ReadSpottedVarInt(cursor, end, value))
					return false;
				entity_index = static_cast<int>(static_cast<unsigned int>(value));
				has_index = true;
			}
			else if (field == 6 && wire_type == 0)
			{
				unsigned long long value = 0;
				if (!ReadSpottedVarInt(cursor, end, value))
					return false;
				foot_yaw = static_cast<int>(static_cast<unsigned int>(value));
				has_yaw = true;
			}
			else if (!SkipSpottedField(cursor, end, wire_type))
			{
				return false;
			}
		}

		return has_index && has_yaw;
	}
}

void Resolver::ProcessSpottedEntityMessage(const unsigned char* bytes, size_t size)
{
	if (!bytes || !size || size > 8192)
		return;

	const unsigned char* cursor = bytes;
	const unsigned char* end = bytes + size;

	while (cursor < end)
	{
		unsigned long long key = 0;
		if (!ReadSpottedVarInt(cursor, end, key) || key == 0)
			return;

		const unsigned int field = static_cast<unsigned int>(key >> 3);
		const unsigned int wire_type = static_cast<unsigned int>(key & 7);
		if (field == 2 && wire_type == 2)
		{
			unsigned long long length = 0;
			if (!ReadSpottedVarInt(cursor, end, length) || length > static_cast<unsigned long long>(end - cursor))
				return;

			int entity_index = 0;
			int foot_yaw = 0;
			if (ParseSpottedEntityUpdate(cursor, static_cast<size_t>(length), entity_index, foot_yaw))
				OnSpottedEntityUpdate(entity_index, static_cast<float>(foot_yaw));

			cursor += static_cast<size_t>(length);
		}
		else if (!SkipSpottedField(cursor, end, wire_type))
		{
			return;
		}
	}
}

void Resolver::OnSpottedEntityUpdate(int entity_index, float foot_yaw)
{
	if (!g_csgo.m_globals || !g_csgo.m_entlist
		|| entity_index < 1
		|| entity_index > g_csgo.m_globals->m_max_clients
		|| entity_index > static_cast<int>(g_aimbot.m_players.size()))
	{
		return;
	}

	Player* player = g_csgo.m_entlist->GetClientEntity<Player*>(entity_index);
	if (!player || !player->IsPlayer() || !player->alive())
		return;

	AimPlayer* data = &g_aimbot.m_players[entity_index - 1];
	const float now = g_csgo.m_globals->m_curtime;
	const float spawn_time = player->m_flSpawnTime();

	const bool previous_sample_valid =
		data->m_network_foot_yaw_valid
		&& data->m_network_foot_yaw_owner == player
		&& data->m_network_foot_yaw_spawn == spawn_time
		&& now >= data->m_network_foot_yaw_time
		&& now - data->m_network_foot_yaw_time <= 1.25f
		&& fabsf(math::AngleDiff(foot_yaw, data->m_network_foot_yaw)) <= 35.f;

	data->m_network_foot_yaw_samples = previous_sample_valid
		? std::min(data->m_network_foot_yaw_samples + 1, 5)
		: 1;
	data->m_network_foot_yaw = math::NormalizedAngle(foot_yaw);
	data->m_network_foot_yaw_time = now;
	data->m_network_foot_yaw_origin = player->m_vecOrigin();
	data->m_network_foot_yaw_spawn = spawn_time;
	data->m_network_foot_yaw_owner = player;
	data->m_network_foot_yaw_valid = true;
}

bool Resolver::GetNetworkFootYaw(AimPlayer* data, LagRecord* record, float& foot_yaw) const
{
	if (!data || !record || !record->m_player || !g_csgo.m_globals
		|| !data->m_network_foot_yaw_valid
		|| data->m_network_foot_yaw_owner != record->m_player
		|| data->m_network_foot_yaw_spawn != record->m_player->m_flSpawnTime())
	{
		return false;
	}

	const float age = g_csgo.m_globals->m_curtime - data->m_network_foot_yaw_time;
	if (age < -0.05f || age > 1.25f)
		return false;

	// A spotted-entity packet is intermittent. On a moving target, require a much
	// fresher sample; while standing, the 1.25s window remains useful for LBY solving.
	if (record->m_velocity.length_2d() > 10.f && age > 0.20f)
		return false;

	// Do not carry the angle over a teleport or meaningful movement since receipt.
	if ((record->m_origin - data->m_network_foot_yaw_origin).length_sqr() > (64.f * 64.f))
		return false;

	foot_yaw = data->m_network_foot_yaw;
	return true;
}

void Resolver::MatchShot(AimPlayer* data, LagRecord* record)
''',
        "resolver.cpp protobuf and foot-yaw methods",
    )

    check_animations = r'''void Resolver::CheckAnimations(LagRecord* record, AimPlayer* data)
{
	int new_count = 0, old_count = 0;
	bool old = false;

	for (int i = 0; i < data->m_records.size(); i++)
	{
		LagRecord* cur = data->m_records[i].get();
		if (!cur)
			continue;

		if (cur->m_left_dormancy)
			break;

		LagRecord* previous = (i + 1 < data->m_records.size())
			? data->m_records[i + 1].get()
			: nullptr;

		const auto& adjust = cur->m_layers[3];
		const bool is_979 = data->m_player->GetSequenceActivity(adjust.m_sequence) == 979;
		const bool previous_is_979 = previous
			&& data->m_player->GetSequenceActivity(previous->m_layers[3].m_sequence) == 979;

		const bool sequence_entered = is_979 && !previous_is_979;
		const bool cycle_wrapped = is_979 && previous_is_979 && previous
			&& previous->m_layers[3].m_cycle > 0.85f && adjust.m_cycle < 0.15f;
		const bool weight_started = is_979 && previous_is_979 && previous
			&& previous->m_layers[3].m_weight <= 0.001f && adjust.m_weight > 0.001f;
		const bool reset_marker = is_979
			&& adjust.m_cycle <= 0.001f
			&& adjust.m_prev_cycle < 0.92f
			&& (!previous || previous->m_layers[3].m_cycle > 0.001f
				|| previous->m_layers[3].m_weight > 0.001f);

		// Layer 11 is the alive-loop; sequence/rate changes and cycle wraps help
		// distinguish a new animation update from a repeated stale layer snapshot.
		const bool alive_loop_transition = previous
			&& (cur->m_layers[11].m_sequence != previous->m_layers[11].m_sequence
				|| fabsf(cur->m_layers[11].m_playback_rate - previous->m_layers[11].m_playback_rate) > 0.0001f
				|| (previous->m_layers[11].m_cycle > 0.80f && cur->m_layers[11].m_cycle < 0.20f));

		const bool move_layer_transition = previous
			&& fabsf(cur->m_layers[6].m_weight - previous->m_layers[6].m_weight) > 0.15f;
		const bool primary_adjust_event = sequence_entered || cycle_wrapped || weight_started || reset_marker;
		const bool supporting_transition = alive_loop_transition || move_layer_transition;
		const bool adjust_event = is_979
			&& (primary_adjust_event
				|| (supporting_transition && (adjust.m_weight > 0.001f || adjust.m_cycle <= 0.001f)));

		if (i == 0 && adjust_event
			&& (cur->m_flags & FL_ONGROUND)
			&& cur->m_velocity.length_2d() <= 1.f
			&& !data->m_cant_predict_lby)
		{
			const float interval = g_csgo.m_globals ? g_csgo.m_globals->m_interval : 0.015625f;
			const float event_time = record ? record->m_anim_time : cur->m_anim_time;
			const bool duplicate_time = !data->m_update_offsets.empty()
				&& fabsf(data->m_update_offsets.front().second - event_time) < interval * 0.5f;

			if (!duplicate_time)
				data->m_update_offsets.push_front({ data->m_updates_post_lby, event_time });
		}

		// Preserve the existing 979 record counts used by the resolver's parity logic.
		if (adjust.m_weight == 0.f && adjust.m_cycle == 0.f)
		{
			if (old)
				++old_count;
			else
				++new_count;
		}

		if (cur->m_mode == RESOLVE_UPDATE)
		{
			if (old)
				break;
			old = true;
		}
	}

	if (!old)
		return;

	data->m_979_count = new_count;
	data->m_old_979_count = old_count;
}'''
    rc = replace_function(
        rc,
        "void Resolver::CheckAnimations( LagRecord* record, AimPlayer* data )\n",
        "\nint Resolver::GetTimingOffset(",
        check_animations,
        "resolver.cpp CheckAnimations",
    )

    # Reset the standing prediction window when the movement or landing animation
    # transitions into a grounded idle state. Layer 6 and layer 5 disambiguate it.
    resolve_stand_prefix = "void Resolver::ResolveStand( AimPlayer* data, LagRecord* record )\n{\n"
    stand_transition = r'''void Resolver::ResolveStand( AimPlayer* data, LagRecord* record )
{
	LagRecord* previous_record = data->m_records.size() > 1
		? data->m_records[1].get()
		: nullptr;

	const bool stopped_from_move = previous_record
		&& previous_record->m_mode == RESOLVE_MOVE
		&& (previous_record->m_velocity.length_2d() > 0.1f
			|| previous_record->m_layers[6].m_weight > 0.1f)
		&& (record->m_velocity.length_2d() <= 0.1f
			|| record->m_layers[6].m_weight < previous_record->m_layers[6].m_weight - 0.1f);

	const bool landed = previous_record
		&& !(previous_record->m_flags & FL_ONGROUND)
		&& (record->m_flags & FL_ONGROUND)
		&& (record->m_layers[5].m_weight > 0.001f
			|| previous_record->m_layers[4].m_weight > 0.001f);

	if (stopped_from_move || landed)
	{
		data->m_lby_timer = record->m_anim_time + 0.22f;
		data->m_updates_post_lby = -1;
		data->m_cant_predict_lby = true;
		data->m_update_offsets.clear();
		data->m_979_count = 0;
		data->m_old_979_count = 0;
	}

'''
    rc = replace_once(rc, resolve_stand_prefix, stand_transition, "resolver.cpp stand timer transition")
    rc = replace_once(
        rc,
        "data->m_cant_predict_lby && data->m_body == data->m_old_body",
        "data->m_cant_predict_lby && data->m_body == data->m_old_body "
        "&& (data->m_lby_timer <= 0.f || record->m_anim_time < data->m_lby_timer)",
        "resolver.cpp delayed stop/landing LBY gate",
    )

    select_anchor = "\trecord->m_eye_angles.y = SelectBest( GetTrack( data, record, clamp_preference ), data, record, angles, clamp_preference ).second;"
    footyaw_candidates = r'''	float observed_foot_yaw = 0.f;
	if (GetNetworkFootYaw(data, record, observed_foot_yaw))
	{
		// The observed foot yaw anchors a full desync-range scan. Shot-log selection
		// still chooses the candidate; sorting makes the server observation the
		// deterministic tie-breaker when several candidates have equal history.
		constexpr std::array<float, 13> foot_offsets = {
			0.f, -10.f, 10.f, -20.f, 20.f, -30.f, 30.f,
			-40.f, 40.f, -50.f, 50.f, -58.f, 58.f
		};

		for (const float offset : foot_offsets)
			angles.emplace_back(math::NormalizedAngle(observed_foot_yaw + offset));

		std::stable_sort(angles.begin(), angles.end(), [observed_foot_yaw](float a, float b)
		{
			return fabsf(math::AngleDiff(a, observed_foot_yaw))
				< fabsf(math::AngleDiff(b, observed_foot_yaw));
		});
	}

	record->m_eye_angles.y = SelectBest( GetTrack( data, record, clamp_preference ), data, record, angles, clamp_preference ).second;'''
    rc = replace_once(rc, select_anchor, footyaw_candidates, "resolver.cpp foot-yaw brute-force candidates")

    air_fn = r'''void Resolver::ResolveAir( AimPlayer* data, LagRecord* record )
{
	record->m_mode = RESOLVE_AIR;
	data->m_lby_change_standing = false;

	if (data->m_body != data->m_old_body)
	{
		data->m_updates_post_lby = 0;
		data->m_lby_timer = record->m_anim_time + 0.22f;

		record->m_mode = RESOLVE_UPDATE;
		record->m_eye_angles.y = data->m_air_angle = data->m_body;
		return;
	}

	float observed_foot_yaw = 0.f;
	if (GetNetworkFootYaw(data, record, observed_foot_yaw))
	{
		data->m_air_angle = record->m_eye_angles.y = observed_foot_yaw;
		data->m_resolver_confidence = data->m_network_foot_yaw_samples >= 2
			? AimPlayer::ResolverConfidence_t::MEDIUM
			: AimPlayer::ResolverConfidence_t::LOW;
		return;
	}

	record->m_eye_angles.y = data->m_air_angle;
	data->m_resolver_confidence = AimPlayer::ResolverConfidence_t::LOW;
}'''
    rc = replace_function(
        rc,
        "void Resolver::ResolveAir( AimPlayer* data, LagRecord* record )\n",
        "\n// the ~45 degree accuracy",
        air_fn,
        "resolver.cpp ResolveAir",
    )

    # A fresh spotted-entity angle is the server's absolute/feet yaw. Use it as the
    # animation-state absolute yaw on the stand-to-move desync solve, then retain the
    # existing layer-6 playback-rate solver as the fallback when no fresh sample exists.
    twist_anchor = (
        "\tif ( abs( math::NormalizedAngle( record->m_max_feet_yaw - record->m_min_feet_yaw ) ) <= 5.f )\n"
        "\t\treturn;"
    )
    twist_fo_yaw = r'''	float observed_foot_yaw = 0.f;
	if (GetNetworkFootYaw(data, record, observed_foot_yaw))
	{
		data->m_player->SetAnimLayers(previous->m_layers);
		*state = record->m_old_state;
		state->m_abs_yaw = observed_foot_yaw;
		data->UpdatePlayerAnims(state);
		CheckUnclamped(data, state->m_abs_yaw);

		float flAimYaw = math::AngleDiff(state->m_eye_yaw, state->m_abs_yaw);
		if (flAimYaw >= 0 && state->m_aim_yaw_max != 0)
			flAimYaw = (flAimYaw / state->m_aim_yaw_max) * -60.0f;
		else if (state->m_aim_yaw_min != 0)
			flAimYaw = (flAimYaw / state->m_aim_yaw_min) * 60.0f;

		g_csgo.m_model_cache->BeginLock();
		{
			data->m_player->SetPoseParameter(PLAYER_POSE_PARAM_BODY_YAW, flAimYaw);
		}
		g_csgo.m_model_cache->EndLock();

		data->m_detected_desync = true;
		return;
	}

''' + twist_anchor
    rc = replace_once(rc, twist_anchor, twist_fo_yaw, "resolver.cpp ResolveTwist foot-yaw anchor")

    # Extend the VMT hook interface and retain the original trampoline returned by VMT::add.
    hh = src["hooks_h"]
    hh = replace_once(
        hh,
        "\tusing FrameStageNotify_t = void( __thiscall* )( void*, Stage_t );\n",
        "\tusing FrameStageNotify_t = void( __thiscall* )( void*, Stage_t );\n"
        "\tusing DispatchUserMessage_t = bool( __thiscall* )( void*, int, bf_read& );\n",
        "hooks.h dispatch typedef",
    )
    hh = replace_once(
        hh,
        "\tvoid                     FrameStageNotify( Stage_t stage );\n",
        "\tvoid                     FrameStageNotify( Stage_t stage );\n"
        "\tbool                     DispatchUserMessage( int msg_type, bf_read& msg_data );\n",
        "hooks.h dispatch method",
    )
    hh = replace_once(
        hh,
        "\t// netvar proxies.\n",
        "\t// original client usermessage dispatcher.\n"
        "\tDispatchUserMessage_t    m_DispatchUserMessage_original = nullptr;\n\n"
        "\t// netvar proxies.\n",
        "hooks.h dispatch trampoline",
    )

    hc = src["hooks_cpp"]
    hc = replace_once(
        hc,
        "\tm_client.add(CHLClient::FRAMESTAGENOTIFY, util::force_cast(&Hooks::FrameStageNotify));\n",
        "\tm_client.add(CHLClient::FRAMESTAGENOTIFY, util::force_cast(&Hooks::FrameStageNotify));\n"
        "\tm_DispatchUserMessage_original = m_client.add<DispatchUserMessage_t>(CHLClient::DISPATCHUSERMESSAGE, util::force_cast(&Hooks::DispatchUserMessage));\n",
        "hooks.cpp DispatchUserMessage registration",
    )

    dispatch_method = r'''
bool Hooks::DispatchUserMessage(int msg_type, bf_read& msg_data)
{
	// CS:GO 2018 usermessage 25 is ProcessSpottedEntityUpdate. bf_read exposes
	// the original input buffer and bit count; protobuf messages are byte-aligned.
	if (msg_type == 25 && msg_data.m_pDataIn && msg_data.m_nDataBits > 0 && msg_data.m_nDataBytes > 0)
	{
		const size_t bit_bytes = (static_cast<size_t>(msg_data.m_nDataBits) + 7) / 8;
		const size_t byte_count = std::min(static_cast<size_t>(msg_data.m_nDataBytes), bit_bytes);
		if (byte_count > 0 && byte_count <= 8192)
		{
			const auto* bytes = reinterpret_cast<const unsigned char*>(msg_data.m_pDataIn);
			g_resolver.ProcessSpottedEntityMessage(bytes, byte_count);
		}
	}

	// VMT callbacks receive the hooked CHLClient pointer as this; the saved
	// trampoline lives on the global Hooks instance, not on that interface object.
	return g_hooks.m_DispatchUserMessage_original
		? g_hooks.m_DispatchUserMessage_original(this, msg_type, msg_data)
		: false;
}

'''
    hc = replace_once(
        hc,
        "void Hooks::init()\n{\n",
        dispatch_method + "void Hooks::init()\n{\n",
        "hooks.cpp DispatchUserMessage implementation",
    )

    updated = {
        paths["aimbot_h"]: a,
        paths["resolver_h"]: rh,
        paths["resolver_cpp"]: rc,
        paths["hooks_h"]: hh,
        paths["hooks_cpp"]: hc,
    }

    for path, content in updated.items():
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="original encrypted Grimacehackz ZIP")
    parser.add_argument("--password", help="ZIP password")
    parser.add_argument("--output", type=Path, default=Path("grimacehackz-foot-yaw-resolver"))
    parser.add_argument("--source", type=Path, help="already-extracted grimacehackz source directory")
    args = parser.parse_args()

    try:
        if args.source:
            source_root = args.source
            if not source_root.is_dir():
                parser.error(f"Source directory does not exist: {source_root}")
        else:
            if not args.archive or not args.password:
                parser.error("Provide --source or both --archive and --password")
            if not args.archive.is_file():
                parser.error(f"Archive does not exist: {args.archive}")
            safe_extract(args.archive, args.password, args.output)
            source_root = args.output / "grimacehackz"

        patch_sources(source_root)
    except (RuntimeError, OSError, zipfile.BadZipFile) as exc:
        print(f"Patch failed: {exc}", file=sys.stderr)
        print("No source files were written unless all source anchors validated.", file=sys.stderr)
        return 1

    print(f"Patched source tree: {source_root.resolve()}")
    print("Added ProcessSpottedEntityUpdate foot-yaw capture and resolver integration.")
    print("Added animation-layer transition handling for LBY stop/landing prediction.")
    print("Original ZIP archive remains unchanged.")
    print("Build with the original Visual Studio toolchain; this patch is not compile-tested.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
