sudo ip link set can0 up type can bitrate 1000000
sudo ip link set can1 up type can bitrate 1000000

to init CAN bus on raspberry pi

104 = abduction (polling 200Hz)
105 = cam
106 = hip


scp -r nemo@100.127.143.113:running_controller/fixed_gait* "C:\Users\Nathann\Downloads\running_robot\fixed_gait"                                      

## mit_bench.py -- free-cam MIT/servo diagnostic (MOVES ONE MOTOR)

    cd ~/running_robot/robot && ../.venv/bin/python tools/mit_bench.py --channel can1 --id 105 --phase A --dry-run

One drive, unlinked from the leg, with the daemon stopped. Runs the phase A steps of
docs/sim2real/DASH01_plan_banc_came_2026-11-25.md with speed/current/temperature/error/silence/runaway
guards; every stop releases (1 s of ticks "MIT limp frame, then SET_CURRENT 0", then SET_CURRENT 0).
`--hold --kp K --kd D` holds one MIT setpoint until Ctrl+C. `--phase B` is the blocked-cam bench
(cam against a rigid stop, Iq set by the MIT target offset, capped at 12 A): `--proof` load-tests
the stop, the default runs the current-loop calibration ladder. Writes one .npz per session; analyse
it on the Mac with tools/mit_bench/analyze.py (phase A) or tools/mit_bench/stability_map.py
(phase B), repo root. Procedure: tools/mit_bench/README.md.

## can_probe.py -- passive CAN / daemon probe (listens, never sends)

    cd ~/running_robot/robot && .venv/bin/python tools/can_probe.py --seconds 10 --bench --threads --json /tmp/probe.json

Per interface: frames/s, the daemon's commands (seen through socketcan loopback), tx_dropped and
txqueuelen. Per drive: status period and delay after the last command (tells a drive that emits
periodically at 200 Hz from one that replies to commands). `--bench`: per-frame read cost, python-can
vs raw AF_CAN socket. `--threads`: per-thread CPU of the running daemon. Run it before and after
each change to the CAN path.

## policy_cli.py -- run a policy from the terminal, no web UI

    ssh nemo@192.168.4.1
    cd ~/running_robot/robot
    python3 tools/policy_cli.py pose standing04_xshape_best.npz        # MANUAL + slow move to the start pose
    python3 tools/policy_cli.py run  standing04_xshape_best.npz --standing --allow-uncalibrated-thermal
    python3 tools/policy_cli.py stop      # soft stop (--hard: gains to zero now)
    python3 tools/policy_cli.py limp      # release every motor (0 A), after a run
    python3 tools/policy_cli.py estop     # E-STOP
    python3 tools/policy_cli.py status

It sends the requests the panel's buttons send. Every safety check stays in the daemon. Runs last
10 s by default, at most 20 s. `run` asks for the harness confirmation, holds the dead-man at 2.5 Hz, and on the
first Ctrl+C sends a soft stop, on the second a hard stop. If the script dies, the daemon
soft-stops within 1.5 s. At the end it saves the run log and prints the timing summary.

Close the web UI tab first: an open panel makes the daemon re-read its cold state from the SD
card (35-68 ms each time) and holds the control token for 15 s after each click (run 5,
2026-11-20). Other options: `--seconds N` (N <= 20), `--no-worker`, `--takeover`,
`--url` (from the Mac: http://192.168.4.1:8081).

`run` needs one of two options (2026-12-09):
- `--standing`: the robot is on its soles. The policy starts straight from the held pose, whatever
  the cams carry. The pose must still be within 1 deg of the policy's.
- `--hung`: the feet are unloaded. The legs first crawl to the stance at kp 40, which cannot carry
  the robot. The daemon refuses if the cams carry more than 5 N*m, but near Home a standing robot
  can be below that: never use it with the robot on its feet.

## boot_probe.py -- raw positions after a power cycle (READ-ONLY, SET_CURRENT 0 only)

    cd ~/running_robot/robot && ../.venv/bin/python tools/boot_probe.py --label A1_before

Web UI stopped first (LIMP, then `sudo systemctl stop runningrobot-ui runningrobot-webui`); the tool
refuses to run if the service, another CAN program or foreign commands on the bus are detected.
Streams SET_CURRENT 0 (0 A) to the six drives at 50 Hz for 1 s, and appends one CSV row per motor
(median raw position, std, sample count, temperature, error code) to
`fixed_gait/webui/data/boot_probe/boot_probe.csv`. Positions are in the raw drive frame. Never sends
a position, a gain or SET_ORIGIN. `--mock` runs it on canio.MockBus.

Compare trials with `tools/boot_probe_analyze.py` (offline): repeatability of the A readings
(+-0.2 deg), and for a joint turned by hand before the boot, whether its delta fits an
output-absolute encoder, a single-turn rotor encoder (360/gear: 45 deg on the AKE90-8) or a boot
at 0.0:

    python tools/boot_probe_analyze.py --csv boot_probe.csv --repeat A1_before A1_after A2_after \
        A3_after --trial B_plus10:10:right.cam --trial C_plus60:60:right.cam
