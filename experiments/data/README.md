# Experimental master data

`master_results.csv` contains one row per network, fixed point, and solver
configuration. The fixed points cover 218 networks for `01`, 209 for `02`,
and 197 for `03`. The [configuration and outcome table](../README.md) lists
which fixed points each configuration covers.

## Reading the data

The network path in `problem` resolves from `benchmarks/`. For example,
`BBM/model_003.bnet` with `target_fixed_point` equal to `02` uses
`benchmarks/BBM/model_003_02.csv`. Preserve the leading zero in the target
number when looking up inputs and logs.

CPU and wall times are in seconds, peak resident memory is in KiB, and basin
sizes are exact integers. All runs used CPU and wall limits of 1,800 seconds
and a memory limit of 64,000 MB. The CSV combines runs collected at different
times. Empty metadata fields indicate values unavailable for that run.

## Configurations

| `solver_config` | role |
|---|---|
| `cyber/full` | full CyBER configuration |
| `cyber/complement-gfp` | complement-based greatest fixed point only |
| `cyber/complement-gfp-plus-immutable` | Complement GFP plus immutable-variable propagation |
| `cyber/complement-gfp-plus-sink-scc` | Complement GFP plus sink-SCC elimination |
| `cyber/complement-gfp-plus-dependency-order` | Complement GFP plus dependency ordering |
| `cyber/immutable-off` | Full with immutable-variable propagation disabled |
| `cyber/sink-scc-off` | Full with sink-SCC elimination disabled |
| `cyber/dependency-order-off` | Full with dependency ordering disabled |
| `pyboolnet/cycle-free-3.0.16` | external cycle-free-basin baseline |
| `pyboolnet/immutable` | PyBoolNet with immutable-variable propagation |
| `pyboolnet/sink-scc` | PyBoolNet with sink-SCC elimination |
| `pyboolnet/immutable-plus-sink-scc` | PyBoolNet with both reductions |

Run `sha256sum -c SHA256SUMS` from this directory to verify the master CSV.
