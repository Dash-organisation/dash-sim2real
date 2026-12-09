# STAND-08 planted-standing follow-up

This follow-up tests whether the STAND-08 policy can hold a planted stance
consistently for 30 seconds with brief corrections around Home. It starts
from the original run's saved `best` at 36,864,000 steps, including its
observation normalization. The optimizer is fresh. The provisional P5 twin,
reset bank, load-bearing stiffness floors, and randomization match the
[first run](../stand08_20261207/STATUS.md).

## Training and evaluation

- Train for 50 million additional steps with 30-second no-push episodes.
  Start the reset curriculum at level 1, which the parent reached.
- The primary score is completion of the full planted episode. The existing
  fall and foot guards still end a trial. The six-second deadline to begin
  the initial quiet hold is diagnostic and carries no training bonus.
- The tolerant score requires at least 95% of the final five seconds to
  meet the quiet pose and loaded-contact criteria, with no interruption
  longer than 0.20 seconds. Keep the original uninterrupted hold verdict
  and pose-deadline count as diagnostics. Use the tolerant score in promotion
  probes.
- Evaluate the parent at step zero and repeat the same seed-1234 96-trial
  test bank throughout training. Select `best` by planted completion, using
  the tolerant score to break ties. Save every evaluated training checkpoint.

## Izar submission

Slurm accepted job `3284663` on 9 December 2026 at 11:55 Zurich time. The
initial state was pending on priority. The job requests one GPU with a
six-hour limit and uses preset `stand08_planted_hold` with seed 2.

The experiment directory is
`/home/rizkalla/running_robot_experiments/stand08_20261209_planted_hold/`.
The job log is `stand08-planted-3284663.out`. The training source is commit
`04d715d96487d5b4be1968357fa6f2f452a9716f` and the verified source and parent
archive SHA-256 is
`18b6089b6ea0222a790d164dab4383c3112b2bd6d03def988cc2ab8a70c63779`.
The parent weights SHA-256 is
`0da48a49e0c0084c0a2076676be8518a2d776e547c5f18906738d25f550a27d4`.

Nineteen focused tests passed. A local CPU smoke run loaded the parent,
recorded a baseline, completed a PPO update, and evaluated and saved the
eight-step result. Two legacy tests were deselected because their V2 CAD
meshes are absent from this checkout.

## Results and hardware test candidate

Job `3284663` completed 50,006,016 additional steps. On the matched 96-start
bank, the saved best at 22,118,400 steps recorded 94 planted completions,
70 tolerant holds and 59 strict holds. The final checkpoint recorded 88,
67 and 51. The final checkpoint's eight planted misses all ended on a foot
guard within 2.01 seconds, and all eight replays crossed the 50 mm sole drift
limit.

The [v3 deployment bundle](../../../controller/deploy/bundles/stand08_planted_hold_s2_best_3284663.npz)
contains the saved best. It passed 600 ticks of simulation-to-runtime parity
and a five-second mock run with zero late ticks and no clamping. The controller
and policy panel support its per-joint stiffness floors.

The exported Home pose was 8.9° outside the more permissive of the two checked-in
workspace profiles, using the checked-in joint map. Confirm at least 1° of Home
clearance against the Pi's active workspace and joint map before arming.
