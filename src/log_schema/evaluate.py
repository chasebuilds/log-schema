"""Evaluation on synthetic streams with planted drift.

Three parts:

1. **Drift detection.** For each seed and each format (JSON, logfmt), several
   scenarios each plant 3 random drift events from the 9 kinds on distinct
   fields, plus one clean scenario (same spec, different sample). A finding is
   matched to ground truth by (kind, field). Precision and recall are per kind;
   findings on clean scenarios count as false positives.
2. **HyperLogLog error.** Relative error of the estimate against the true
   distinct count at several sizes, compared with the theoretical 1.04/sqrt(m).
3. **Template mining.** Messages generated from known templates are mined with
   Drain. Grouping accuracy: share of messages whose cluster holds exactly the
   messages of their own generator template. Template accuracy: share of
   generator templates whose dominant cluster's template equals the truth, where
   a truth token with a slot also matches a mined ``<*>``.

The generator and the detector have the same author; treat the numbers as a
regression baseline, not as a claim about real-world logs.
"""

from __future__ import annotations

import random
import time
from collections import Counter, defaultdict

from .diff import compare
from .drain import WILD, Drain
from .hll import HyperLogLog
from .schema import infer_lines
from .synth import (
    CHECKOUT_TEMPLATES,
    DRIFT_KINDS,
    NEW_TEMPLATES,
    SYSLOG_TEMPLATES,
    TEXT_TEMPLATES,
    make_scenario,
    render_template,
    truth_template,
)


def eval_drift(
    seeds: list[int],
    scenarios_per_seed: int = 6,
    records: int = 4000,
    formats: tuple[str, ...] = ("json", "logfmt"),
    intensity: str = "strong",
) -> dict:
    tp: Counter[str] = Counter()
    fp: Counter[str] = Counter()
    fn: Counter[str] = Counter()
    clean_fp = 0
    clean_runs = 0
    misses: list[dict] = []
    false_alarms: list[dict] = []
    runs = 0
    for seed in seeds:
        # Shuffle the 9 kinds once per seed and hand them out 3 at a time, so every kind is planted equally often.
        order = list(DRIFT_KINDS)
        random.Random(seed).shuffle(order)
        for fmt in formats:
            for k in range(scenarios_per_seed + 1):
                n_drifts = 3 if k < scenarios_per_seed else 0
                kinds = [order[(3 * k + j) % len(order)] for j in range(n_drifts)]
                sc = make_scenario(seed * 100 + k, fmt=fmt, n_drifts=n_drifts, records=records, kinds=kinds, intensity=intensity)
                base = infer_lines(sc.baseline_lines())
                cur = infer_lines(sc.current_lines())
                found = {(f.kind, f.field) for f in compare(base, cur)}
                truth = set(sc.truth)
                runs += 1
                if not n_drifts:
                    clean_runs += 1
                    clean_fp += len(found)
                for kind, fld in found - truth:
                    fp[kind] += 1
                    if len(false_alarms) < 20:
                        false_alarms.append({"seed": sc.seed, "format": fmt, "kind": kind, "field": fld})
                for kind, _fld in truth & found:
                    tp[kind] += 1
                for kind, fld in truth - found:
                    fn[kind] += 1
                    if len(misses) < 20:
                        misses.append({"seed": sc.seed, "format": fmt, "kind": kind, "field": fld})
    per_kind = {}
    kinds = list(DRIFT_KINDS) + sorted(k for k in fp if k not in DRIFT_KINDS)
    for kind in kinds:
        t, p, n = tp[kind], fp[kind], fn[kind]
        per_kind[kind] = {
            "planted": t + n,
            "tp": t,
            "fp": p,
            "fn": n,
            "precision": None if t + p == 0 else t / (t + p),
            "recall": None if t + n == 0 else t / (t + n),
        }
    T, P, N = sum(tp.values()), sum(fp.values()), sum(fn.values())
    return {
        "runs": runs,
        "records_per_side": records,
        "intensity": intensity,
        "per_kind": per_kind,
        "overall": {"tp": T, "fp": P, "fn": N, "precision": T / (T + P) if T + P else None, "recall": T / (T + N) if T + N else None},
        "clean_runs": clean_runs,
        "clean_false_positives": clean_fp,
        "misses": misses,
        "false_alarms": false_alarms,
    }


def eval_hll(seeds: list[int], sizes: tuple[int, ...] = (100, 1_000, 10_000, 100_000, 1_000_000), p: int = 12) -> dict:
    rows = []
    for n in sizes:
        errs = []
        for seed in seeds:
            h = HyperLogLog(p=p)
            for i in range(n):
                h.add(f"s{seed}-v{i}")
            errs.append((h.estimate() - n) / n)
        rows.append(
            {
                "true": n,
                "mean_abs_rel_error": sum(abs(e) for e in errs) / len(errs),
                "max_abs_rel_error": max(abs(e) for e in errs),
                "mean_signed_error": sum(errs) / len(errs),
            }
        )
    return {"p": p, "registers": 1 << p, "theoretical_std_error": HyperLogLog.standard_error(p), "rows": rows}


def _template_correct(mined: list[str], truth: str) -> bool:
    tt = truth.split()
    if len(tt) != len(mined):
        return False
    for m, t in zip(mined, tt, strict=True):
        if m == t:
            continue
        if WILD in t and (m == WILD or _slot_match(m, t)):
            continue
        return False
    return True


def _slot_match(mined: str, truth: str) -> bool:
    # truth "key=<*>," vs mined "key=<*>," handled above; here mined may keep a different wildcard layout
    return mined.replace(WILD, "") == truth.replace(WILD, "")


def eval_templates(seeds: list[int], messages: int = 20_000) -> dict:
    families = {
        "app (checkout)": [(t, w) for t, w in CHECKOUT_TEMPLATES] + [(t, 2) for t in NEW_TEMPLATES],
        "sshd (syslog)": SYSLOG_TEMPLATES,
        "worker (text)": TEXT_TEMPLATES,
    }
    rows = []
    for fam, temps in families.items():
        ga_list, ta_list, clusters_list = [], [], []
        for seed in seeds:
            rng = random.Random(seed)
            texts = [t for t, _ in temps]
            weights = [w for _, w in temps]
            dr = Drain()
            assign: list[tuple[int, int]] = []
            for _ in range(messages):
                ti = rng.choices(range(len(texts)), weights=weights)[0]
                c = dr.add(render_template(texts[ti], rng))
                assign.append((ti, -1 if c is None else c.id))
            by_truth: dict[int, Counter[int]] = defaultdict(Counter)
            by_cluster: dict[int, Counter[int]] = defaultdict(Counter)
            for ti, cid in assign:
                by_truth[ti][cid] += 1
                by_cluster[cid][ti] += 1
            correct = 0
            for cids in by_truth.values():
                if len(cids) == 1:
                    cid = next(iter(cids))
                    if cid >= 0 and len(by_cluster[cid]) == 1:
                        correct += cids[cid]
            ga_list.append(correct / messages)
            ok = 0
            for ti, cids in by_truth.items():
                cid = cids.most_common(1)[0][0]
                if cid >= 0 and _template_correct(dr.clusters[cid].tokens, truth_template(texts[ti])):
                    ok += 1
            ta_list.append(ok / len(by_truth))
            clusters_list.append(len(dr.clusters))
        rows.append(
            {
                "family": fam,
                "true_templates": len(temps),
                "mined_clusters": sum(clusters_list) / len(clusters_list),
                "grouping_accuracy": sum(ga_list) / len(ga_list),
                "template_accuracy": sum(ta_list) / len(ta_list),
            }
        )
    return {"messages_per_run": messages, "rows": rows}


def run(
    seeds: list[int],
    scenarios_per_seed: int = 6,
    records: int = 4000,
    hll_sizes: tuple[int, ...] = (100, 1_000, 10_000, 100_000, 1_000_000),
    template_messages: int = 20_000,
) -> dict:
    t0 = time.perf_counter()
    drift = eval_drift(seeds, scenarios_per_seed=scenarios_per_seed, records=records)
    subtle = eval_drift(seeds, scenarios_per_seed=scenarios_per_seed, records=records, intensity="subtle")
    t1 = time.perf_counter()
    hll = eval_hll(seeds, sizes=hll_sizes)
    t2 = time.perf_counter()
    templ = eval_templates(seeds, messages=template_messages)
    t3 = time.perf_counter()
    return {
        "seeds": seeds,
        "drift": drift,
        "drift_subtle": subtle,
        "hll": hll,
        "templates": templ,
        "seconds": {"drift": round(t1 - t0, 2), "hll": round(t2 - t1, 2), "templates": round(t3 - t2, 2)},
        "note": "Synthetic data only. The same author wrote the generator and the detector; "
        "these numbers are a regression baseline, not a real-world benchmark.",
    }


def _p(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.3f}"


def _drift_md(d: dict, seeds: list[int]) -> list[str]:
    out = [
        f"## Drift detection, {d['intensity']} drift (seeds {', '.join(map(str, seeds))})",
        "",
        f"{d['runs']} scenario runs ({d['clean_runs']} clean), {d['records_per_side']:,} records per side, JSON and logfmt.",
        "",
        "| drift kind | planted | TP | FP | FN | precision | recall |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for kind, row in d["per_kind"].items():
        out.append(
            f"| {kind} | {row['planted']} | {row['tp']} | {row['fp']} | {row['fn']} | {_p(row['precision'])} | {_p(row['recall'])} |"
        )
    o = d["overall"]
    out.append(f"| **all** | {o['tp'] + o['fn']} | {o['tp']} | {o['fp']} | {o['fn']} | {_p(o['precision'])} | {_p(o['recall'])} |")
    out += ["", f"Findings on clean (no drift) scenarios: {d['clean_false_positives']} across {d['clean_runs']} runs.", ""]
    if d["misses"]:
        out += ["Missed planted events (first 20):", ""]
        out += [f"- seed {m['seed']} {m['format']}: {m['kind']} on `{m['field']}`" for m in d["misses"]]
        out.append("")
    if d["false_alarms"]:
        out += ["False alarms (first 20):", ""]
        out += [f"- seed {m['seed']} {m['format']}: {m['kind']} on `{m['field']}`" for m in d["false_alarms"]]
        out.append("")
    return out


def to_markdown(r: dict) -> str:
    out = _drift_md(r["drift"], r["seeds"]) + _drift_md(r["drift_subtle"], r["seeds"])
    h = r["hll"]
    out += [
        f"## HyperLogLog error (p={h['p']}, {h['registers']} registers, theoretical standard error {h['theoretical_std_error']:.2%})",
        "",
        "| true distinct | mean abs rel error | max abs rel error | mean signed error |",
        "|---:|---:|---:|---:|",
    ]
    for row in h["rows"]:
        out.append(
            f"| {row['true']:,} | {row['mean_abs_rel_error']:.2%} | {row['max_abs_rel_error']:.2%} | {row['mean_signed_error']:+.2%} |"
        )
    t = r["templates"]
    out += [
        "",
        f"## Template mining ({t['messages_per_run']:,} messages per run)",
        "",
        "| family | true templates | mined clusters (mean) | grouping accuracy | template accuracy |",
        "|---|---:|---:|---:|---:|",
    ]
    for row in t["rows"]:
        out.append(
            f"| {row['family']} | {row['true_templates']} | {row['mined_clusters']:.1f} "
            f"| {row['grouping_accuracy']:.3f} | {row['template_accuracy']:.3f} |"
        )
    out += ["", f"_{r['note']}_", ""]
    return "\n".join(out)
