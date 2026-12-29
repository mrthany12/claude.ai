# Networked foot-yaw weighted brute-force resolver helper

## Files
- `footyaw_resolver.h`
- `footyaw_resolver.cpp`

Add both files to the project. This helper has no dependency on your project's logging framework.

## Enable debug output

Set an optional callback once during initialization:

```cpp
#include "footyaw_resolver.h"
#include <Windows.h>
#include <cstdio>

static void FootYawDebug(const char* message) {
    char line[600];
    std::snprintf(line, sizeof(line), "[footyaw] %s\\n", message);
    OutputDebugStringA(line);
}

// During initialization:
footyaw::SetDebugCallback(&FootYawDebug);

// To turn diagnostics off:
// footyaw::SetDebugCallback(nullptr);
```

Open Visual Studio's **Output** window and select **Debug** output. You can instead route the callback into your project's logger. Debugging is silent by default until the callback is installed.

The logs report:
- each accepted network foot-yaw sample and its entity index / timestamp
- malformed or ignored protobuf updates
- missing and expired samples
- each candidate's eye yaw, predicted foot yaw, angular error, prior, evidence and final weight
- the stable-sorted candidate order and which rank was selected for the current miss count

## Weighting

For every brute-force candidate, reconstruct its animation state and fill:
- `eye_yaw`: eye-yaw candidate to apply if selected
- `predicted_foot_yaw`: foot yaw predicted by that reconstructed animation state
- `prior_weight`: optional existing resolver prior; use `1.0f` if none

The helper compares predicted foot yaw with the network sample using circular angular distance:

`angular = exp(-0.5 * (angle_error / sigma)^2)`

It fades the evidence as the sample ages:

`freshness = max(0, 1 - sample_age / max_age)`

Then:

`weight = prior_weight * (1 + 3 * angular * freshness)`

Candidates are stable-sorted by descending weight. The existing per-player miss count selects the next candidate from that order. On a confirmed hit, reset that player's miss count. Defaults are sigma = 15 degrees and sample max age = 1.5 seconds.

**Compare the network foot-yaw sample with predicted foot yaw, not directly with the eye-yaw candidate.**

## Integration required

This is a helper, not a finished game hook. Your client must:
1. Own one `footyaw::Store` and clear it on disconnect / level shutdown.
2. Hook spotted-entity usermessage type 25 and pass only the protobuf payload bytes to `ParseAndStore`.
3. Build the resolver's current brute-force candidates, reconstruct each candidate's animation state to get `predicted_foot_yaw`, then call `GetCandidateByMiss`.
4. Fall back to the existing resolver when there is no fresh foot-yaw sample.

The spotted-entity message is intermittent; it is not a continuous angle feed. Verify the usermessage hook signature and bit-reader handling against your exact source build.

## Wire schema references
- https://github.com/SteamTracking/Protobufs/blob/master/csgo/cstrike15_usermessages.proto
- https://gitlab.com/KittenPopo/csgo-2018-source

No compile or in-game test has been performed.
