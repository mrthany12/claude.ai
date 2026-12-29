# Grimacehackz: spotted foot-yaw resolver and animation-based LBY timing

This patch extends the existing resolver in the password-protected Grimacehackz archive. It does not modify the original ZIP.

## What it changes

- Hooks `CHLClient::DispatchUserMessage` at the source's confirmed VMT slot 37 and inspects only usermessage type 25 (`ProcessSpottedEntityUpdate`).
- Parses the protobuf wire data directly, with no protobuf runtime dependency: outer field 2 contains entity updates; nested field 1 is the entity index and nested field 6 is `angle_y`.
- Stores each foot-yaw observation against the entity pointer, spawn time, receipt time and last observed origin. Samples expire after 1.25 seconds and are ignored if the target has moved more than 64 units or respawned.
- Adds a foot-yaw-centered 10-degree brute-force candidate band to the existing standing resolver. Candidate priority is ordered toward the latest valid server foot-yaw observation; existing shot-log selection, angle blacklists and miss-based brute force remain in place.
- On a valid stand-to-move desync solve, uses a sufficiently fresh observed server foot yaw as the animation state's absolute yaw and updates the body-yaw pose parameter; the existing layer-6 playback-rate brute force remains the fallback when the sample is stale or unavailable.
- Uses a fresh foot-yaw observation as an airborne fallback when there is no new LBY update.
- Improves LBY prediction at movement-stop and landing transitions using layer 5 (land), layer 6 (move), layer 11 (alive loop), and layer 3's activity-979 sequence/cycle/weight transitions.
- Keeps the existing LBY cadence history and blacklisted-timing logic, but logs distinct animation transitions instead of relying only on an exact zero-weight/zero-cycle layer snapshot.

## Apply it

To patch the original archive:

    python patches/grimacehackz-foot-yaw-resolver/apply_patch.py \
      --archive "grimacehackz hackvshack.net.zip" \
      --password "YOUR_ARCHIVE_PASSWORD" \
      --output "grimacehackz-foot-yaw-resolver"

To combine it with the jump-apex air-stop patch already in this repository, first run that patch's `apply_patch.py`, then run:

    python patches/grimacehackz-foot-yaw-resolver/apply_patch.py \
      --source "grimacehackz-air-apex-stop/grimacehackz"

The `--source` form edits the extracted source tree in place. The original ZIP remains unchanged.

## Notes and limits

The spotted-entity message is intermittent (server scheduled, not a live per-tick angle stream), so the sample is a short-lived anchor, not permanent ground truth. The origin-distance and spawn-time checks prevent an old sample from being reused after movement or entity reuse.

This patch is source-level only. The legacy Windows x86 project cannot be compiled or run in this environment, so it has not been compile-tested or gameplay-tested. Build with the project's original Visual Studio toolchain and validate on a permitted test server. Keep in mind that the resolver remains heuristic: server foot yaw constrains the likely eye-yaw range but does not reveal the eye yaw exactly.

## Source reference

The 2018 client/server implementation reference is [KittenPopo's CS:GO 2018 source](https://gitlab.com/KittenPopo/csgo-2018-source/). The hook parses the `ProcessSpottedEntityUpdate` usermessage shape and treats its `angle_y` as the intermittent absolute/feet-yaw observation described in that source and the associated networking analysis.
