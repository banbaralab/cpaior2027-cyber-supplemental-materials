# PyBoolNet

This driver computes the cycle-free basin of a fixed point using PyBoolNet
3.0.16. The CPAIOR 2027 experiments used asynchronous updates and the four
reduction settings listed below.

## Setup

Use Python 3.10 on x86-64 Linux. The experiment used Debian 12 with Git and
the runtime libraries for PyBoolNet's BNetToPrime and NuSMV binaries. On
Debian 12, install the system dependencies with the following commands.

```sh
sudo apt-get update
sudo apt-get install -y ca-certificates git libstdc++6 libtinfo5 libxml2
```

From the repository root, create a virtual environment and install the pinned
PyBoolNet revision and reduction libraries.

```sh
cd pyboolnet
python3.10 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

## Quick check

Run from this directory.

```sh
.venv/bin/python compute_cyclefree_basin.py \
  ../benchmarks/BBM/model_003.bnet \
  ../benchmarks/BBM/model_003_01.csv \
  --update asynchronous --reduction none
```

The expected basin cardinality is `size: 337920` for all four settings.

| Configuration in the master CSV | `--reduction` |
|---|---|
| `pyboolnet/cycle-free-3.0.16` | `none` |
| `pyboolnet/immutable` | `immutable` |
| `pyboolnet/sink-scc` | `sink-scc` |
| `pyboolnet/immutable-plus-sink-scc` | `both` |

To select another fixed point on the same network, change the target CSV.
Use `model_003_02.csv` for `size: 1536` or `model_003_03.csv` for `size: 61440`.
