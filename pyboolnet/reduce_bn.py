#!/usr/bin/env python3
"""Fixed-point immutable/sink-SCC preprocessing; no whole-network basin search.

Requires biodivine-aeon and networkx. SVG/PNG rendering additionally uses matplotlib.
"""
from __future__ import annotations

import argparse
from collections import deque
import csv
from dataclasses import dataclass
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import re
import sys
import time

try:
    from biodivine_aeon import Bdd, BddVariableSet, BooleanExpression as Expr
    import networkx as nx
except ImportError as exc:
    raise SystemExit(
        f"Install dependencies with python -m pip install -r {Path(__file__).with_name('requirements.txt')}"
    ) from exc


@dataclass(frozen=True)
class Rule:
    target: str
    expression: Expr


@dataclass(frozen=True)
class Limits:
    explicit: int = 20
    symbolic: int = 24
    nodes: int = 250_000
    iterations: int = 256
    seconds: float | None = None


def load_network(path: Path) -> list[Rule]:
    lines = [
        (i, line.strip()) for i, line in
        enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1)
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if not lines or [s.strip() for s in lines[0][1].split(",")] != ["targets", "factors"]:
        raise ValueError(f"{path}: expected targets,factors header")
    rules = []
    for i, line in lines[1:]:
        parts = line.split(",", 1)
        if len(parts) != 2:
            raise ValueError(f"{path}:{i}: expected target,expression")
        target, formula = (x.strip() for x in parts)
        if not re.fullmatch(r"\w+", target) or target in {"0", "1", "true", "false"}:
            raise ValueError(f"{path}:{i}: invalid target {target!r}")
        if not formula or re.search(r"[^\w\s!&|()]", formula):
            raise ValueError(f"{path}:{i}: only variables, !, &, |, and parentheses are supported")
        # AEON parses 0/1 as variable names, but standard BNET uses them as constants.
        formula = re.sub(r"\b0\b", "false", re.sub(r"\b1\b", "true", formula))
        try:
            expression = Expr(formula)
        except Exception as exc:
            raise ValueError(f"{path}:{i}: invalid expression: {exc}") from exc
        rules.append(Rule(target, expression))
    return rules


def variable_names(rules: list[Rule]) -> list[str]:
    return sorted({r.target for r in rules} | {
        name for r in rules for name in r.expression.support_set()
    })


def load_target(path: Path, names: list[str]) -> dict[str, bool]:
    target = {}
    for i, row in enumerate(csv.reader(path.read_text(encoding="utf-8-sig").splitlines()), 1):
        if not row or not any(x.strip() for x in row):
            continue
        if row[0].strip().startswith("#"):
            continue
        if row[0].strip() == "---":
            raise ValueError(f"{path}:{i}: only a single fixed-point target is supported")
        if len(row) != 2 or row[1].strip() not in {"0", "1"}:
            raise ValueError(f"{path}:{i}: expected variable,0/1 (no header)")
        name = row[0].strip()
        if name in target:
            raise ValueError(f"{path}:{i}: duplicate variable {name}")
        target[name] = row[1].strip() == "1"
    if set(target) != set(names):
        raise ValueError(
            f"Target variable mismatch: missing={sorted(set(names) - target.keys())}, "
            f"unknown={sorted(target.keys() - set(names))}"
        )
    return target


def substitute(expression: Expr, fixed: dict[str, bool], witness: str) -> Expr:
    """Constant folding only, matching Rust substitute_fixed_inputs.

    Explicit stack avoids Python recursion limits on long nested BNET expressions.
    Constants at the root are encoded using witness to preserve Rust's syntactic graph.
    """
    tasks = [("visit", expression)]
    values = []
    while tasks:
        op, item = tasks.pop()
        if op == "visit":
            name = item.as_var()
            const = item.as_const()
            negated = item.as_not()
            binary = item.as_binary()
            if name is not None:
                values.append(fixed.get(name, item))
            elif const is not None:
                values.append(const)
            elif negated is not None:
                tasks.extend([("not", None), ("visit", negated)])
            elif binary is not None and binary[0] in {"and", "or"}:
                kind, left, right = binary
                tasks.extend([(kind, None), ("visit", right), ("visit", left)])
            else:
                raise ValueError(f"Unsupported expression: {item}")
        elif op == "not":
            arg = values.pop()
            values.append(not arg if isinstance(arg, bool) else Expr.mk_not(arg))
        else:
            right, left = values.pop(), values.pop()
            absorbing = op == "or"
            identity = not absorbing
            if left is absorbing or right is absorbing:
                values.append(absorbing)
            elif left is identity:
                values.append(right)
            elif right is identity:
                values.append(left)
            else:
                values.append((Expr.mk_and if op == "and" else Expr.mk_or)(left, right))
    result = values.pop()
    if isinstance(result, bool):
        var = Expr.mk_var(witness)
        return (Expr.mk_or if result else Expr.mk_and)(var, Expr.mk_not(var))
    return result


def dependency_graph(rules: list[Rule], names) -> nx.DiGraph:
    """Syntactic edges regulator -> target, including self-dependencies."""
    graph = nx.DiGraph()
    graph.add_nodes_from(sorted(names))
    for rule in rules:
        graph.add_edges_from((name, rule.target) for name in sorted(rule.expression.support_set()))
    return graph


def propagate_immutable(rules, names, target, ctx):
    original_bdds = [ctx.eval_expression(r.expression) for r in rules]
    for rule, bdd in zip(rules, original_bdds):
        if bdd.r_restrict(target).as_bool() != target[rule.target]:
            raise ValueError(f"Target is not a fixed point: rule for {rule.target}")
    fixed, rounds = {}, []
    while True:
        mutable = set()
        for rule, bdd in zip(rules, original_bdds):
            if rule.target not in fixed:
                if bdd.r_restrict(fixed) != ctx.mk_literal(rule.target, True):
                    mutable.add(rule.target)
        added = sorted(set(names) - mutable - fixed.keys())
        if not added:
            break
        rounds.append(added)
        fixed.update((name, target[name]) for name in added)
    reduced = [
        Rule(r.target, substitute(r.expression, fixed, r.target))
        for r in rules if r.target not in fixed
    ]
    return fixed, reduced, rounds


def and_partial(left, right):
    if left is False or right is False:
        return False
    if left is True and right is True:
        return True
    return None


def enabled_kernels(component, rules, ctx, node_limit=None):
    kernels = []
    for name in sorted(component):
        enabled = ctx.mk_false()
        for rule in rules:
            if rule.target == name:
                # Rust bounds the accumulated kernels, not construction of each update.
                update = ctx.eval_expression(rule.expression)
                term = ctx.mk_literal(name, True).l_xor(update)
                enabled = enabled.l_or(term, limit=node_limit)
        kernels.append((name, enabled))
    return kernels


def compile_bdd(bdd, names, bit_index):
    """Plain Python BDD evaluator table for the explicit local-state check."""
    rows = []
    for pointer in bdd.pointers():
        variable = bdd.node_variable(pointer)
        if variable is None:
            rows.append(None)
        else:
            low, high = bdd.node_links(pointer)
            rows.append((bit_index[names[int(variable)]], int(low), int(high)))
    return rows, int(bdd.root())


def eval_table(table, state):
    rows, node = table
    while node > 1:
        bit, low, high = rows[node]
        node = high if state & (1 << bit) else low
    return node == 1


def explicit_proof(component, external, rules, target, ctx, names, check_deadline):
    local = sorted(component)
    variables = local + sorted(external)
    index = {name: i for i, name in enumerate(variables)}
    kernels = enabled_kernels(component, rules, ctx)
    tables = [compile_bdd(bdd, names, index) for _, bdd in kernels]
    local_target = sum(int(target[n]) << i for i, n in enumerate(local))
    external_target = sum(int(target[n]) << i for i, n in enumerate(sorted(external)))
    state_count = 1 << len(local)
    for ext in range(1 << len(external)):
        check_deadline()
        enabled = []
        indegree = [0] * state_count
        for state in range(state_count):
            if state % 256 == 0:
                check_deadline()
            combined = state | (ext << len(local))
            mask = sum(1 << i for i, table in enumerate(tables) if eval_table(table, combined))
            enabled.append(mask)
            if ext == external_target and mask == 0 and state != local_target:
                return False, "non_target_terminal"
            while mask:
                bit = mask & -mask
                indegree[state ^ bit] += 1
                mask ^= bit
        queue = deque(i for i, degree in enumerate(indegree) if degree == 0)
        removed = 0
        while queue:
            if removed % 256 == 0:
                check_deadline()
            state = queue.popleft()
            removed += 1
            mask = enabled[state]
            while mask:
                bit = mask & -mask
                successor = state ^ bit
                indegree[successor] -= 1
                if indegree[successor] == 0:
                    queue.append(successor)
                mask ^= bit
        if removed != state_count:
            return False, "internal_cycle"
    return True, "proved"


def symbolic_proof(component, rules, target, ctx, limits, check_deadline):
    kernels = enabled_kernels(component, rules, ctx, limits.nodes)
    infinite = ctx.mk_true()
    for _ in range(limits.iterations):
        check_deadline()
        predecessor = ctx.mk_false()
        for name, enabled in kernels:
            if enabled.is_false():
                continue
            term = Bdd.apply2(
                enabled, infinite, and_partial,
                flip_right=ctx.find_variable(name), limit=limits.nodes,
            )
            predecessor = predecessor.l_or(term, limit=limits.nodes)
        if predecessor == infinite:
            break
        infinite = predecessor
    else:
        return False, "iteration_limit"
    if not infinite.is_false():
        return False, "internal_cycle"
    enabled_any = ctx.mk_false()
    for _, enabled in kernels:
        enabled_any = enabled_any.l_or(enabled, limit=limits.nodes)
    terminal = enabled_any.l_not().r_restrict({
        n: value for n, value in target.items() if n not in component
    })
    target_cube = ctx.mk_conjunctive_clause({n: target[n] for n in sorted(component)})
    if not terminal.l_and(target_cube.l_not()).is_false():
        return False, "non_target_terminal"
    return True, "proved"


def prove_component(component, graph, rules, target, ctx, names, limits):
    external = set().union(*(set(graph.predecessors(n)) for n in component)) - component
    started = time.monotonic()
    dimension = len(component) + len(external)
    method = "explicit" if dimension <= limits.explicit else "symbolic"
    if dimension > limits.symbolic and dimension > limits.explicit:
        return False, "dimension_limit", "skipped", len(external)

    def check_deadline():
        if limits.seconds is not None and time.monotonic() - started > limits.seconds:
            raise TimeoutError

    try:
        if method == "explicit":
            proved, reason = explicit_proof(
                component, external, rules, target, ctx, names, check_deadline,
            )
        else:
            proved, reason = symbolic_proof(
                component, rules, target, ctx, limits, check_deadline,
            )
    except InterruptedError:
        proved, reason = False, "bdd_node_limit"
    except TimeoutError:
        proved, reason = False, "time_limit"
    return proved, reason, method, len(external)


def reduce_network(rules, target, limits=Limits(), *, immutable=True, sink_scc=True,
                   on_immutable=None):
    names = variable_names(rules)
    if set(names) != set(target):
        raise ValueError("A complete target valuation is required")
    ctx = BddVariableSet(names)
    if immutable:
        fixed, simplified, immutable_rounds = propagate_immutable(rules, names, target, ctx)
    else:
        for rule in rules:
            if ctx.eval_expression(rule.expression).r_restrict(target).as_bool() != target[rule.target]:
                raise ValueError(f"Target is not a fixed point: rule for {rule.target}")
        fixed, simplified, immutable_rounds = {}, list(rules), []
    if on_immutable is not None:
        on_immutable(len(fixed))
    graph = dependency_graph(simplified, names)
    retained, removed, checks, rounds = set(names), set(), [], []
    while sink_scc:
        subgraph = graph.subgraph(retained)
        removable = set()
        for component in sorted(nx.strongly_connected_components(subgraph), key=lambda s: sorted(s)):
            if component <= fixed.keys():
                continue  # No rules: cannot have a unique terminal local state.
            if any(v not in component for u in component for v in subgraph.successors(u)):
                continue
            proved, reason, method, external_count = prove_component(
                component, graph, simplified, target, ctx, names, limits,
            )
            checks.append({
                "round": len(rounds) + 1, "variables": sorted(component),
                "external_count": external_count, "method": method,
                "removed": proved, "reason": reason,
            })
            if proved:
                removable.update(component)
        if not removable:
            break
        rounds.append(sorted(removable))
        removed.update(removable)
        retained.difference_update(removable)
    retained.difference_update(fixed)
    sink_removed = removed - fixed.keys()
    assert set(names) == set(fixed) | sink_removed | retained
    report = {
        "original_count": len(names),
        "immutable_count": len(fixed),
        "sink_scc_count": len(sink_removed),
        "total_pruned_count": len(fixed) + len(sink_removed),
        "retained_count": len(retained),
        "immutable_values": dict(sorted(fixed.items())),
        "immutable_rounds": immutable_rounds,
        "sink_scc_variables": sorted(sink_removed),
        "sink_scc_rounds": rounds,
        "retained_variables": sorted(retained),
        "sink_scc_checks": checks,
        "limits": vars(limits),
        "dependency_kind": "syntactic; regulator -> target",
    }
    graphs = {
        "original": dependency_graph(rules, names),
        "after_immutable": graph.subgraph(set(names) - fixed.keys()).copy(),
        "reduced": graph.subgraph(retained).copy(),
    }
    return report, [r for r in simplified if r.target in retained], graphs


COLORS = {"immutable": "#78b8e6", "sink_scc": "#f3b562", "retained": "#9acb9a", "mixed": "#bd9cce"}


def graph_view(graph, report, view):
    fixed, sink = set(report["immutable_values"]), set(report["sink_scc_variables"])

    def category(n):
        return "immutable" if n in fixed else "sink_scc" if n in sink else "retained"

    if view == "variables":
        graph = graph.copy()
        graph.graph["condensed_view"] = False
        for n in graph:
            graph.nodes[n].update(label=n, category=category(n), members=[n])
        return graph
    components = sorted(nx.strongly_connected_components(graph), key=lambda s: sorted(s))
    condensed = nx.condensation(graph, components)
    condensed.graph["condensed_view"] = True
    for i, component in enumerate(components):
        kinds = {category(n) for n in component}
        label = next(iter(component)) if len(component) == 1 else f"SCC {i}\n{len(component)} variables"
        condensed.nodes[i].update(
            label=label, category=next(iter(kinds)) if len(kinds) == 1 else "mixed",
            members=sorted(component),
        )
    return condensed


def save_graph(graph, output: Path, title: str, file_format: str, labels: bool):
    # DOT export works without Graphviz or matplotlib; every node also has a stable ID.
    ids = {node: f"n{i}" for i, node in enumerate(graph)}
    dot = ["digraph dependency {", '  rankdir="LR";', f"  label={json.dumps(title)};"]
    for node, attr in graph.nodes(data=True):
        dot.append(
            f"  {ids[node]} [label={json.dumps(attr['label'])}, style=filled, "
            f"fillcolor={json.dumps(COLORS[attr['category']])}, "
            f"tooltip={json.dumps(', '.join(attr['members']))}];"
        )
    dot.extend(f"  {ids[u]} -> {ids[v]};" for u, v in sorted(graph.edges, key=str))
    dot.append("}")
    output.with_suffix(".dot").write_text("\n".join(dot) + "\n", encoding="utf-8")
    if file_format == "dot":
        return
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch

    # A condensation is a DAG: put successive dependency layers left-to-right.
    # Directed spring layouts otherwise collapse upstream nodes into a dense hub.
    position = {}
    height = 12
    if graph and graph.graph.get("condensed_view"):
        layers = [sorted(layer, key=str) for layer in nx.topological_generations(graph)]
        height = max(8, min(30, max(map(len, layers)) * 0.45))
        for level, layer in enumerate(layers):
            for row, node in enumerate(layer):
                position[node] = (level * 3, row - (len(layer) - 1) / 2)
    elif graph:
        position = nx.spring_layout(graph.to_undirected(), seed=42, iterations=100)
    fig, ax = plt.subplots(figsize=(16, height))
    if graph:
        nx.draw_networkx(
            graph, pos=position, ax=ax, with_labels=labels,
            labels={n: attr["label"] for n, attr in graph.nodes(data=True)},
            node_color=[COLORS[attr["category"]] for _, attr in graph.nodes(data=True)],
            node_size=600 if len(graph) < 100 else 100, font_size=7,
            arrows=True, arrowsize=8, width=0.5, edge_color="#777777",
        )
    else:
        ax.text(0.5, 0.5, "No retained variables", ha="center", va="center", transform=ax.transAxes)
    ax.set_title(title + f"\n{len(graph)} nodes, {graph.number_of_edges()} edges")
    fig.legend(handles=[Patch(color=color, label=name) for name, color in COLORS.items()],
               loc="lower center", ncol=4)
    ax.set_axis_off()
    fig.tight_layout(rect=(0, 0.045, 1, 1))
    fig.savefig(output.with_suffix("." + file_format), dpi=180)
    plt.close(fig)


def write_outputs(output, report, reduced, graphs, target, args):
    output.mkdir(parents=True, exist_ok=True)
    (output / "report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8",
    )
    (output / "reduced.bnet").write_text(
        "targets,factors\n" + "".join(f"{r.target}, {r.expression}\n" for r in reduced),
        encoding="utf-8",
    )
    (output / "reduced_attractor.csv").write_text("".join(
        f"{n},{int(target[n])}\n" for n in report["retained_variables"]
    ), encoding="utf-8")
    if args.graph:
        for stage, graph in graphs.items():
            display = graph_view(graph, report, args.graph_view)
            save_graph(
                display, output / stage, f"{report['label']} / {stage} / {args.graph_view}",
                args.graph, not args.no_labels,
            )
            if args.graph_view == "scc":
                (output / (stage + ".members.json")).write_text(json.dumps({
                    str(n): attr["members"] for n, attr in display.nodes(data=True)
                }, indent=2) + "\n", encoding="utf-8")


def jobs_from_args(args):
    if args.instances:
        if args.model or args.attractor:
            raise ValueError("Use either MODEL ATTRACTOR or --instances, not both")
        jobs, labels = [], set()
        for i, line in enumerate(args.instances.read_text(encoding="utf-8-sig").splitlines(), 1):
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            row = line.split("\t")
            if len(row) != 3:
                raise ValueError(f"{args.instances}:{i}: expected label<TAB>attractor<TAB>model")
            label, attractor, model = row
            if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*", label) or label in labels:
                raise ValueError(f"Invalid or duplicate label: {label}")
            labels.add(label)
            jobs.append((label, args.benchmark_dir / model, args.benchmark_dir / attractor))
        if not jobs:
            raise ValueError("Empty instance list")
        return jobs
    if args.model is None or args.attractor is None:
        raise ValueError("Provide MODEL.bnet ATTRACTOR.csv")
    return [(args.model.stem, args.model, args.attractor)]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", nargs="?", type=Path)
    parser.add_argument("attractor", nargs="?", type=Path)
    parser.add_argument("--instances", type=Path, help="label/attractor/model TSV used by Laurel")
    parser.add_argument("--benchmark-dir", type=Path, default=Path("benchmark"))
    parser.add_argument("--output", type=Path, required=True, help="output directory (must not exist)")
    parser.add_argument("--graph", choices=["dot", "svg", "png"], help="save all three graph stages")
    parser.add_argument("--graph-view", choices=["variables", "scc"], default="variables")
    parser.add_argument("--no-labels", action="store_true", help="hide labels in SVG/PNG")
    parser.add_argument("--explicit-limit", type=int, default=20)
    parser.add_argument("--symbolic-limit", type=int, default=24)
    parser.add_argument("--bdd-node-limit", type=int, default=250_000)
    parser.add_argument("--iteration-limit", type=int, default=256)
    parser.add_argument("--scc-time-limit", type=float, help="optional soft seconds per SCC proof")
    args = parser.parse_args(argv)
    try:
        if not (0 <= args.explicit_limit <= args.symbolic_limit <= 24):
            raise ValueError("Require 0 <= explicit-limit <= symbolic-limit <= 24")
        if args.bdd_node_limit < 2 or args.iteration_limit < 1:
            raise ValueError("BDD node limit must be >= 2; iteration limit must be >= 1")
        if args.scc_time_limit is not None and not (0 < args.scc_time_limit < float("inf")):
            raise ValueError("scc-time-limit must be positive and finite")
        jobs = jobs_from_args(args)
        for _, model, attractor in jobs:
            if not model.is_file() or not attractor.is_file():
                raise ValueError(f"Missing model/target: {model}, {attractor}")
        if args.output.exists():
            raise ValueError(f"Output already exists; choose a new directory: {args.output}")
        if args.graph in {"svg", "png"}:
            import importlib.util
            if importlib.util.find_spec("matplotlib") is None:
                raise ValueError("SVG/PNG requires matplotlib (or use --graph dot)")
        args.output.mkdir(parents=True)
        limits = Limits(args.explicit_limit, args.symbolic_limit, args.bdd_node_limit,
                        args.iteration_limit, args.scc_time_limit)
        failures, summary = 0, []
        if args.instances:
            print("model\toriginal\timmutable\tsink_scc\tretained", flush=True)
        for label, model, attractor in jobs:
            started = time.monotonic()
            output = args.output / label if args.instances else args.output
            print(f"Reducing {label}...", file=sys.stderr, flush=True)
            try:
                rules = load_network(model)
                target = load_target(attractor, variable_names(rules))
                report, reduced, graphs = reduce_network(rules, target, limits)
                report.update(label=label, model=str(model), attractor=str(attractor),
                              elapsed_seconds=time.monotonic() - started,
                              model_sha256=hashlib.sha256(model.read_bytes()).hexdigest(),
                              attractor_sha256=hashlib.sha256(attractor.read_bytes()).hexdigest(),
                              biodivine_aeon_version=version("biodivine-aeon"))
                write_outputs(output, report, reduced, graphs, target, args)
                summary.append({k: report[k] for k in (
                    "label", "original_count", "immutable_count", "sink_scc_count",
                    "retained_count", "elapsed_seconds",
                )})
                if args.instances:
                    print(label, report["original_count"], report["immutable_count"],
                          report["sink_scc_count"], report["retained_count"], sep="\t", flush=True)
                else:
                    print(f"Original variables: {report['original_count']}")
                    print(f"Immutable pruned variables: {report['immutable_count']}")
                    print(f"Sink-SCC pruned variables: {report['sink_scc_count']}")
                    print(f"Total pruned variables: {report['total_pruned_count']}")
                    print(f"Retained variables: {report['retained_count']}", flush=True)
            except (ValueError, RuntimeError, OSError) as exc:
                failures += 1
                output.mkdir(parents=True, exist_ok=True)
                (output / "error.txt").write_text(str(exc) + "\n", encoding="utf-8")
                summary.append({"label": label, "error": str(exc)})
                print(f"{label}: {exc}", file=sys.stderr)
        if args.instances:
            (args.output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        return int(failures > 0)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
