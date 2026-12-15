# CyBER experimental materials

This repository contains the CPAIOR 2027 experiments on exact BDD-based
cycle-free-basin computation. It includes the CyBER source, the PyBoolNet driver,
the BBM inputs and fixed-point targets, one master CSV, and the raw logs for
every run.
The appendices of the paper (all proofs, a worked example of sink-SCC
elimination, related work, and limitations) are in
[`supplement.pdf`](supplement.pdf).

The master CSV contains 7,488 runs. Eight CyBER configurations and four
PyBoolNet configurations were evaluated on the same 624 network/target pairs.
The bundled CyBER source exposes six public configurations.

## Quick check

```sh
cargo build --release --locked --manifest-path cyber/Cargo.toml
./cyber/target/release/cyber \
  -cyber benchmarks/BBM/model_003_01.csv \
  --cyber-config full \
  --cyber-order dependency \
  benchmarks/BBM/model_003.bnet
(cd experiments/data && sha256sum -c SHA256SUMS)
```

The solver should report basin cardinality `337920`. The checksum command
verifies the master CSV containing all 7,488 observations.

## Layout

- `supplement.pdf`: supplementary material (appendices) of the paper
- `cyber/`: minimal Rust source for source revision `0f8d662`
- [`pyboolnet/`](pyboolnet/README.md): Python driver, library setup, and commands for all four PyBoolNet configurations
- `benchmarks/BBM/`: 230 BBM networks and 624 fixed-point targets; the
  experiments use the 218 networks that have at least one target (12 networks
  have none, see [`benchmarks/README.md`](benchmarks/README.md))
- `benchmarks/all_instances.tsv`: the 624 network/target pairs
- `experiments/data/master_results.csv`: all 7,488 normalized observations
- `experiments/raw_logs/`: solver output and runsolver measurements by fixed point, configuration, and model

All solver runs used 1,800-second CPU and wall limits and a 64,000 MB memory
limit. See [the experiment summary](experiments/README.md) for outcome counts
and log paths.

The bundled CyBER source is released under the MIT License. See
[`THIRD_PARTY.md`](THIRD_PARTY.md) for third-party attribution.
