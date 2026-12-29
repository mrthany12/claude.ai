# Networked foot-yaw weighted brute-force resolver extension

The spotted-entity update includes the server's absolute foot yaw (`angle_y`). Use that as a measured reference for brute-force candidate weighting.

## Heuristic

For each brute-force eye-yaw candidate, first reconstruct its animation state and obtain the **predicted foot yaw**. Compare that predicted foot yaw with the latest networked sample using circular angular distance:

`angular = exp(-0.5 * (angle_error / sigma)^2)`

Then fade the evidence linearly as the sample ages:

`freshness = max(0, 1 - sample_age / max_age)`

The candidate weight is:

`weight = prior_weight * (1 + 3 * angular * freshness)`

Default sigma is 15 degrees and max sample age is 1.5 seconds. Candidates are stable-sorted by descending weight; the existing per-player miss count selects the next candidate from that order. On a hit, reset the miss count. If the sample is stale or unavailable, the helper returns false so the caller uses its existing resolver path.

**Important:** compare network foot yaw against each candidate's *predicted foot yaw*, not directly against candidate eye yaw. Foot yaw and eye yaw are not interchangeable. This is a soft heuristic, not a guarantee that the server sample describes the current simulation tick.

## Parser

`src/footyaw_resolver.h/.cpp` contains:
- bounds-checked protobuf parsing for legacy usermessage 25
- per-player foot-yaw samples with expiry
- `BruteForce::OrderByFootYaw` and `GetCandidateByMiss`

The parser expects only the protobuf payload bytes. Filter usermessage type 25 before calling it.

## Wire schema

- outer field 2: repeated length-delimited SpottedEntityUpdate
- nested field 1: entity_idx (int32 varint)
- nested field 6: angle_y (int32 varint, degrees)

References:
- https://github.com/SteamTracking/Protobufs/blob/master/csgo/cstrike15_usermessages.proto
- https://pkg.go.dev/github.com/Flo4604/go-steam/v4/csgo/protocol/protobuf
- https://gitlab.com/KittenPopo/csgo-2018-source

## Integration boundary

The missing game-specific steps are:
1. Feed the payload from usermessage type 25 into one `footyaw::Store`.
2. Build the resolver's usual brute-force candidates. Run each candidate through the animation-state reconstruction and put the resulting predicted foot yaw in `Candidate::predicted_foot_yaw`.
3. Call `GetCandidateByMiss` with that player's missed-shot count; use the returned eye yaw. Reset that player's miss count after a confirmed hit.
4. Keep the existing LBY netvar update as the timing signal. The spotted sample is intermittent, so it only boosts candidate confidence while fresh.

This branch contains the parser and weighted candidate-ordering helper. The game-specific message hook and resolver call-site have not been wired into the encrypted source archive. No Windows build or gameplay test has been performed.
