# Foot-yaw network hook + weighted resolver integration

This patch now wires the spotted-entity usermessage into the actual source tree and uses the samples in the resolver. It is built against the source archive in this repository.

## What it hooks

- `CHLClient::DISPATCHUSERMESSAGE` VMT slot 37.
- Filters legacy usermessage type 25 (`ProcessSpottedEntityUpdate`).
- Reads the payload from the archived `bf_read::m_pDataIn` and `m_nDataBytes` fields without changing the engine reader's cursor.
- Parses outer field 2; nested field 1 is entity index and nested field 6 is `angle_y` (server foot yaw).
- Stores timestamped samples per entity; samples expire after 1.5 seconds.

## Resolver integration

The archive's `ResolveStand` already builds candidate eye yaws and chooses with `SelectBest`. The patch adds eye-yaw candidates centered on the measured network foot yaw, across the current animstate aim-yaw min/max range (10-degree steps). It then adds a Gaussian heuristic weight to the existing track score.

The preferred edge is selected from the observed relationship between network foot yaw and lower-body yaw, mirroring the logic already present in the archive's `AbsYawLog`:
- positive `foot_yaw - LBY`: favor `foot_yaw + aim_yaw_max`
- otherwise: favor `foot_yaw + aim_yaw_min`

Weight fades linearly to zero over the 1.5-second sample lifetime. Existing shot-history scores and blacklisted-angle miss progression remain in place. If no fresh sample is available, the resolver follows its original path.

The base resolver already uses layer 3 activity 979 for LBY timing, and uses layers 6/11 during animation/velocity reconstruction. This patch leaves those existing routines intact.

## Debugging

The patch installs an `OutputDebugStringA` callback. Open Visual Studio's Output window with Debug output selected. It logs:
- accepted/rejected type-25 protobuf updates
- entity indices, received foot yaw and timestamps
- candidate-pool additions and current aim-yaw limits
- each candidate's foot-yaw weight, track score and combined score
- selected eye yaw and sample age

## Apply

The patcher can either extract the repository ZIP itself or patch an existing extracted source folder:

```bat
python apply_patch.py --archive "grimacehackz hackvshack.net.zip" --password "hvh.net" --output "grimacehackz-footyaw-build"
```

To patch a source folder you already extracted (preserves other local source edits):

```bat
python apply_patch.py --source "C:\path\to\grimacehackz"
```

The script also adds `footyaw_resolver.cpp` to `supremacy_csgo.vcxproj` and the matching Visual Studio filters. Rebuild the `.sln` after applying.

## Validation

The hook signature follows this archive's VMT wrapper and the `bf_read` fields in its `engineclient.h`. No Windows x86 game-client build or in-game packet capture has been run here. Verify the debug output shows `network sample` lines before expecting weighted resolver candidates. If those lines do not appear, usermessage 25 is not reaching this hook or the packet schema differs in the running build.
