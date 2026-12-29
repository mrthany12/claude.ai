# Foot-yaw sample + animation-aware LBY resolver extension

This adds a dependency-free protobuf decoder and expiring per-player foot-yaw samples for the existing Grimacehackz source patch set.

## Verified wire format

Legacy usermessage 25, CCSUsrMsg_ProcessSpottedEntityUpdate:
- outer field 2: repeated length-delimited SpottedEntityUpdate
- nested field 1: entity_idx (int32 varint)
- nested fields 3–5: origin coordinates
- nested field 6: angle_y (int32 varint, degrees)

Schema references:
- https://github.com/SteamTracking/Protobufs/blob/master/csgo/cstrike15_usermessages.proto
- https://pkg.go.dev/github.com/Flo4604/go-steam/v4/csgo/protocol/protobuf
- KittenPopo 2018 source: https://gitlab.com/KittenPopo/csgo-2018-source

## Integration

1. Add src/footyaw_resolver.h and .cpp to the client project.
2. Own one footyaw::Store beside the resolver singleton; clear on disconnect/level shutdown.
3. Filter usermessage type 25 in CHLClient::DispatchUserMessage. Pass only the protobuf payload to ParseAndStore(payload, size, globals->m_curtime), then forward the original message untouched. Use a copy of bf_read or save/restore its cursor.
4. Verify the exact DispatchUserMessage signature, vtable index, and bf_read copy/read semantics against this archive before enabling the hook. This repo does not fabricate that adapter.
5. In candidate scoring, query Get(player_index, curtime, sample). A fresh sample is server foot yaw, not eye yaw or LBY: score candidate animation states by their predicted foot yaw. Never assign sample.yaw directly to eye_angles.y.
6. Improve LBY confidence using layer 3 (adjust/activity 979) sequence/cycle/weight transitions between distinct simulation records. Layer 6 movement transitions classify starts/stops; layer 11 alive-loop changes distinguish locomotion changes from stationary updates. Keep the existing lower-body-yaw netvar proxy authoritative.
7. Keep existing missed-shot brute-force rotation as fallback. Samples are intermittent (roughly 0.5–1.0 s) and expire after 1.5 s; never pin a resolver to stale data.

The parser bounds-checks varints and nested lengths, skips unknown protobuf fields, and validates entity indices and yaw range. It expects payload bytes, not the usermessage type prefix.

## Status

This is the parser/sample-store implementation plus integration contract. It is not yet a complete in-client hook/resolver integration: the encrypted source archive's exact bf_read wrapper and hook declaration must be checked before modifying those files. No Windows x86 build or gameplay test has been run. The existing resolver already uses activity 979 and has miss-based brute force; this extension is intended to feed measured foot-yaw into candidate scoring and use animation-layer transitions to improve timing confidence, not replace those systems.
