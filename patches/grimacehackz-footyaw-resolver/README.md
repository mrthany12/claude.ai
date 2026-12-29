# Foot-yaw anchored brute-force resolver extension

The networked foot yaw is the brute-force base angle. This design does **not** rank candidates or use heuristic candidate scoring.

## Brute-force sequence

For a fresh foot-yaw sample, the candidate eye yaw is:

`normalize(foot_yaw + offset[misses] * max_yaw_delta)`

The 13-step fixed sequence is:
`0, +1, -1, +5/6, -5/6, +4/6, -4/6, +3/6, -3/6, +2/6, -2/6, +1/6, -1/6`
of the allowed yaw delta. With a 60-degree delta, this checks the center and then symmetric offsets out to both desync extremes. Each miss advances one slot; after 13 misses it cycles. A hit should reset the existing per-player miss counter.

Use the actual animation state's allowed yaw delta when available; the helper defaults to 60 degrees. The stored spotted-entity foot yaw is treated as an anchor, never as the eye yaw itself.

## Parser / storage

`src/footyaw_resolver.h/.cpp` contains:
- bounded decoder for legacy usermessage 25
- per-player foot-yaw samples with a 1.5-second expiry
- `BruteForce::GetCandidate(..., missed_shots, out_yaw, max_yaw_delta)`

The parser expects only the protobuf payload bytes. Filter usermessage type 25 in the caller.

## Wire schema

- outer field 2: repeated length-delimited SpottedEntityUpdate
- nested field 1: entity_idx (int32 varint)
- nested field 6: angle_y (int32 varint, degrees)

References:
- https://github.com/SteamTracking/Protobufs/blob/master/csgo/cstrike15_usermessages.proto
- https://pkg.go.dev/github.com/Flo4604/go-steam/v4/csgo/protocol/protobuf
- https://gitlab.com/KittenPopo/csgo-2018-source

## Integration boundary

The missing game-specific step is plumbing the parsed payload into one `footyaw::Store` and using `BruteForce::GetCandidate` in the resolver's angle-selection path, passing that player's existing miss count and animation state's max yaw delta. Do not mix the sampled foot yaw into `m_eye_angles.y` directly. Keep the existing LBY netvar update as the timing signal and keep samples expiring; spotted updates are intermittent and must not drive resolution once stale.

This branch contains the parser and the deterministic foot-yaw sweep helper. The hook and resolver call-site have not been wired into the encrypted source archive, and this code has not been compiled or gameplay-tested.
