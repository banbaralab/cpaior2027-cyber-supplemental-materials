#!/usr/bin/env python3
"""Compute a CFB, optionally using only basin12's immutable/sink-SCC reductions."""
from __future__ import annotations

import argparse
import csv
from pathlib import Path
import re


def load_attractor_csv(fname):
    """Read one target; reject malformed rows rather than silently changing it."""
    target = {}
    with open(fname, encoding="utf-8-sig", newline="") as stream:
        for line, row in enumerate(csv.reader(stream), 1):
            if not row or not any(x.strip() for x in row):
                continue
            if row[0].lstrip().startswith("#"):
                continue
            row = [x.strip() for x in row]
            if not target and row == ["variable_name", "value"]:
                continue
            if len(row) != 2 or row[1] not in {"0", "1"} or not row[0]:
                raise ValueError(f"{fname}:{line}: expected variable_name,0/1 (one target only)")
            if row[0] in target:
                raise ValueError(f"{fname}:{line}: duplicate variable {row[0]}")
            target[row[0]] = int(row[1])
    if not target:
        raise ValueError("Attractor CSV is empty")
    return target


def reconstruct_cfb(result, retained, fixed, sink_count, original_count):
    """Lift the reduced CFB: fixed literals AND reduced formula; sinks are free."""
    import reduce_bn as r
    formula = re.sub(r"\bTRUE\b", "true", re.sub(r"\bFALSE\b", "false", result["formula"]))
    # Count the formula exactly, avoiding NuSMV/PyBoolNet floating-point cardinalities.
    reduced_size = r.BddVariableSet(sorted(retained)).eval_expression(r.Expr(formula)).cardinality()
    size = reduced_size << sink_count
    literals = [name if value else f"!{name}" for name, value in sorted(fixed.items())]
    lifted = " & ".join([f"({result['formula']})"] + literals)
    return {"size": size, "perc": 100 * (size / (1 << original_count)), "formula": lifted}


def compute(bnet_file, target, reduction="none", update="asynchronous", minimize=False,
            emit=print):
    from pyboolnet.file_exchange import bnet2primes
    from pyboolnet.basins_of_attraction import cycle_free_basin

    if reduction not in {"none", "immutable", "sink-scc", "both"}:
        raise ValueError(f"Unknown reduction: {reduction}")
    if reduction != "none" and update != "asynchronous":
        raise ValueError("Reductions require --update asynchronous")
    emit(f"Reduction mode: {reduction}")
    if reduction == "none":
        emit("Converting original BNET to primes...")
        primes = bnet2primes(str(bnet_file))
        original_count = len(primes)
        unknown = set(target) - primes.keys()
        if unknown:
            raise ValueError(f"Unknown target variables: {sorted(unknown)}")
        emit(f"Original variables: {original_count}")
        emit("Immutable pruned variables: 0")
        emit("Sink-SCC pruned variables: 0")
        emit("Total pruned variables: 0")
        emit(f"Retained variables: {original_count}")
        return cycle_free_basin(primes=primes, update=update, subspace=target, minimize=minimize)

    emit("Loading BNET for structural reductions...")
    import reduce_bn as r
    rules = r.load_network(Path(bnet_file))
    names = set(r.variable_names(rules))
    original_count = len(names)
    emit(f"Original variables: {original_count}")
    unknown = set(target) - names
    if unknown:
        raise ValueError(f"Unknown target variables: {sorted(unknown)}")
    if set(target) != names:
        raise ValueError("Reductions require a complete fixed-point target (one value per variable)")
    # PyBoolNet interprets variables without a rule as identity inputs.
    defined = {rule.target for rule in rules}
    if len(defined) != len(rules):
        raise ValueError("Reductions require exactly one update rule per target variable")
    rules += [r.Rule(n, r.Expr.mk_var(n)) for n in sorted(names - defined)]
    emit("Validating fixed point and reducing BNET...")
    report, reduced, _ = r.reduce_network(
        rules, {n: bool(v) for n, v in target.items()},
        immutable=reduction in {"immutable", "both"},
        sink_scc=reduction in {"sink-scc", "both"},
        on_immutable=lambda count: emit(f"Immutable pruned variables: {count}"),
    )
    emit(f"Sink-SCC pruned variables: {report['sink_scc_count']}")
    emit(f"Total pruned variables: {report['total_pruned_count']}")
    emit(f"Retained variables: {report['retained_count']}")
    retained = report["retained_variables"]
    if retained:
        lines = ["targets, factors"]
        for rule in reduced:
            expression = re.sub(r"\bfalse\b", "0", re.sub(r"\btrue\b", "1", str(rule.expression)))
            lines.append(f"{rule.target}, {expression}")
        text = "\n".join(lines) + "\n"
        emit("Converting reduced BNET to primes...")
        reduced_primes = bnet2primes(text)
        if set(reduced_primes) != set(retained):
            raise ValueError("Reduced rules are not closed over retained variables")
        emit("Computing reduced cycle-free basin...")
        result = cycle_free_basin(
            primes=reduced_primes, update=update,
            subspace={n: target[n] for n in retained}, minimize=minimize,
        )
    else:
        # Zero-dimensional state space contains one state; do not invoke NuSMV.
        result = {"size": 1, "perc": 100, "formula": "TRUE"}
    return reconstruct_cfb(result, retained, report["immutable_values"],
                           report["sink_scc_count"], original_count)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Compute the cycle-free basin; no preprocessing unless --reduction is specified.",
        epilog="Example: %(prog)s MODEL.bnet ATTRACTOR.csv --reduction both",
    )
    parser.add_argument("bnet_file")
    parser.add_argument("attractor_csv")
    parser.add_argument("--reduction", choices=["none", "immutable", "sink-scc", "both"],
                        default="none", help="default: none; both runs immutable then sink-scc")
    parser.add_argument("-u", "--update", choices=["asynchronous", "synchronous", "mixed"],
                        default="asynchronous", help="default: asynchronous; required for reductions")
    parser.add_argument("-m", "--minimize", action="store_true", help="minimize reduced basin expression")
    args = parser.parse_args(argv)
    try:
        result = compute(args.bnet_file, load_attractor_csv(args.attractor_csv),
                         args.reduction, args.update, args.minimize,
                         emit=lambda line: print(line, flush=True))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print("\n=== Cycle-Free Basin ===")
    print(f"size: {result['size']}")
    # print(f"percentage: {result['perc']:.4f}%")
    # print(f"formula: {result['formula']}")


if __name__ == "__main__":
    main()
