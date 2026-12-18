# STAND-08 runs of 2026-12-09

Journal: [`DASH01_journal_2026-12-09.md`](../../DASH01_journal_2026-12-09.md). File times are the Pi clock, which shows 2026-08-23.

| Run | Log (`policyrun_20260823_…`) | Video | Result |
|---|---|---|---|
| S0 | none (0 policy ticks) | — | approach did not converge |
| S1, S2 | `105508`, `105706` | — | on the stand, says nothing about balance |
| S3, S4 | `111705`, `113818` | — | on the ground, cut by the rate guard after 1.1 s |
| S5, S6, S7 | `113942`, `114044`, `114118` | — | 10 s each, contact unknown |
| **S8** | `120111` | `video_S8_…_IMG_4903` | **stands 20 s untouched, cords slack** |
| S9 | `120215` | `video_S9_…_IMG_4904` | goes backward, held by hand |
| S10 | `120311` | `video_S10_…_IMG_4905` | falls forward |
| S11, S12 | `120441`, `120549` | `…_IMG_4906`, `…_IMG_4907` | untouched and stable for 13 s, cut by the rate guard |
| S13, S14 | `121153`, `121257` | `…_IMG_4908`, `…_IMG_4909` | go backward, held by hand |
| S15 | `S15_blackbox_20Hz.csv` | `video_S15_…_IMG_4910` | held by hand, then the robot switches off |

| Other files | Content |
|---|---|
| `fig_runs_stand08_sol.png`, `make_figure.py` | S3–S7: pitch, stiffness, cam torque |
| `fig_positions_S5-S7.png`, `make_figure_positions.py` | S5–S7: joint positions, measured and target |
| `fig_runs_stand08_20s.png`, `make_figure_20s.py` | S8–S15: pitch |
| `Rendu/Rapport/Figures/stand08_2026-12-09/` (report repo) | per-run figures S8–S15, S8 detail, and `stand08_S05-S15_positions` (all ground runs); script `Rendu/Rapport/Figures/scripts/make_stand08_runs.py` |
| `frames_S8_20s.jpg` | five frames of S8 |
| `events_blackbox.jsonl.gz` | black box event log, all sessions |
| `workspace_pi_xshape_sans_protege_genoux.npz` | workspace profile active on the Pi |

**Not in git, on Tim's Mac only:** the eight `video_S*.MOV` files and the raw black box segments `A_*.bbseg`
(`c2dfc4d8` contains S9 to S15, `a49d751e` is the restart after the shutdown).
