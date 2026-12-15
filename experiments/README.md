# Experiments

The master CSV contains 7,488 runs. Each of the twelve configurations was
evaluated on the same 624 BBM network/target pairs.

| `solver_config` | Fixed points | Completed | Timeout | OOM |
|---|---|---:|---:|---:|
| `cyber/full` | 01, 02, 03 | 564 | 60 | 0 |
| `cyber/complement-gfp` | 01, 02, 03 | 419 | 178 | 27 |
| `cyber/complement-gfp-plus-dependency-order` | 01, 02, 03 | 483 | 141 | 0 |
| `cyber/complement-gfp-plus-immutable` | 01, 02, 03 | 440 | 183 | 1 |
| `cyber/complement-gfp-plus-sink-scc` | 01, 02, 03 | 516 | 99 | 9 |
| `cyber/dependency-order-off` | 01, 02, 03 | 547 | 77 | 0 |
| `cyber/immutable-off` | 01, 02, 03 | 542 | 79 | 3 |
| `cyber/sink-scc-off` | 01, 02, 03 | 499 | 125 | 0 |
| `pyboolnet/cycle-free-3.0.16` | 01, 02, 03 | 429 | 195 | 0 |
| `pyboolnet/immutable` | 01, 02, 03 | 488 | 136 | 0 |
| `pyboolnet/immutable-plus-sink-scc` | 01, 02, 03 | 549 | 75 | 0 |
| `pyboolnet/sink-scc` | 01, 02, 03 | 485 | 139 | 0 |
| **Total** | | **5,961** | **1,487** | **40** |

Completed runs agree on basin cardinality for each network/target pair.

## Finding the raw logs

Use the fixed point, configuration, and network name from the CSV to find a run
under `raw_logs/<target_fixed_point>/<solver_config>/`. For example, the solver
output for `BBM/model_003.bnet`, fixed point `02`, and `cyber/full` is
[`raw_logs/02/cyber/full/model_003.solver.log`](raw_logs/02/cyber/full/model_003.solver.log).
The matching `.var` file contains runsolver measurements and the `.watcher`
file contains its monitoring log. Additional per-task records, where available,
share the same model prefix.

Run `sha256sum --quiet -c RAW_SHA256SUMS` from this directory to verify the
archived files.
