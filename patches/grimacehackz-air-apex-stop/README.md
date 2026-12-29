# Grimacehackz: jump-apex air-stop patch

This patch targets the password-protected Grimacehackz source archive already stored in this repository. It does not rewrite or replace the original ZIP.

## What it changes

- Corrects Movement::NullVelocity() to use horizontal velocity only and to calculate the counter-strafe direction in the same forward/side convention as FixMove().
- Samples vertical velocity once per predicted user command and detects the positive-to-nonpositive Z-velocity crossing.
- Reuses the existing jump-stop config key (aimbot_jump_stop); the menu label is now jump-shot.
- Removes the SSG 08-only and 100-damage restrictions. Any valid target accepted by the normal aimbot weapon settings can trigger the stop at the apex.
- Continues counter-steering across commands until horizontal speed is at most 4 units/s, the player lands, movement becomes invalid, or the 0.5-second safety timeout expires.
- Scales air-stop wishspeed using sv_airaccelerate and the tick interval to reduce low-speed overshoot.

## Apply it

Extract the archive from your local clone and run:

    python patches/grimacehackz-air-apex-stop/apply_patch.py \
      --archive "grimacehackz hackvshack.net.zip" \
      --password "YOUR_ARCHIVE_PASSWORD" \
      --output "grimacehackz-air-apex-stop"

The script uses Python's standard-library ZIP reader and supports the archive's traditional ZIP encryption. It validates all source anchors before writing patched files. The resulting source is in grimacehackz-air-apex-stop/grimacehackz/.

## Important implementation notes

The Source movement code constructs an air-movement wish direction from forward/side input, then applies AirAccelerate() to horizontal velocity. Zeroing forward/side input does not erase existing momentum. This patch therefore keeps issuing a counter-strafe command and stops issuing it only once horizontal velocity is small.

The air-acceleration estimate reads sv_airaccelerate if available and falls back to the common default of 12. Server-specific movement settings and tick rates can affect how many commands are needed to stop. The 4-unit/s threshold and 0.5-second timeout are conservative starting values, not verified competitive settings.

The aimbot path handles firearm categories such as pistols, shotguns, SMGs, rifles, sniper rifles and machine guns. Knife handling uses a separate DoKnifeBot path, while grenades and C4 return before normal target scanning; they are not covered by this aimbot-triggered option.

The archive is an older C++ project. This environment cannot build or run the Windows x86 game client, so the patch is source-reviewed but not compile-tested or gameplay-tested. Review the diff, compile using the project's original Visual Studio toolchain, and test offline or on a server where client modifications are permitted.

## Source reference

Movement-model reference supplied for this project: https://gitlab.com/KittenPopo/csgo-2018-source/
