"""Reproduce the AIRBench paper's win rates and panel mean differences offline."""

import argparse
import csv
import hashlib
import random
from pathlib import Path

SCORES = Path(__file__).resolve().parent / "data" / "scores.csv"
SHA256 = "6ff51f9143e7301456d2ffaa5298a0ed659328e16a59e02c65a3f201ff7e7fab"
PANEL = ("DeepSeek-V4-Pro", "GLM-5.2-1M", "Kimi-K2.6", "MiniMax-M3", "Qwen3.5-397B")
SPECIALIST = "DeepReviewer-14B"
FIELDS = ("rating", "soundness", "presentation", "contribution")
PAPERS = range(1, 118)


def load():
    if hashlib.sha256(SCORES.read_bytes()).hexdigest() != SHA256:
        raise ValueError("Expected the original data/scores.csv (LF line endings).")
    scores = {}
    with SCORES.open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source):
            key = int(row["paper"]), row["reviewer"], row["version"]
            if key in scores:
                raise ValueError("Duplicate review.")
            scores[key] = tuple(int(row[field]) for field in FIELDS)
    if set(scores) != {(p, m, v) for p in PAPERS for m in (*PANEL, SPECIALIST) for v in "HAC"}:
        raise ValueError("Expected 117 matched triples per reviewer.")
    return scores


def win_rates(scores, papers, models, version):
    """Return per-paper win credits and pooled win/tie/loss counts."""
    per_paper, credits = [], []
    for paper in papers:
        credit = []
        for model in models:
            delta = scores[paper, model, version][0] - scores[paper, model, "H"][0]
            credit.append(1.0 if delta > 0 else 0.5 if delta == 0 else 0.0)
        per_paper.append(sum(credit) / len(credit))
        credits.extend(credit)
    counts = "/".join(str(credits.count(x)) for x in (1.0, 0.5, 0.0))
    return per_paper, counts


def rank_key(version, deltas):
    """Compare equal-sized samples exactly, before rounding either metric."""
    # W - 0.5 = (wins - losses) / (2*n). The same n applies to every reviewer.
    balance = sum((d > 0) - (d < 0) for d in deltas)
    if version == "A":
        return abs(balance), sum(abs(d) for d in deltas)
    if version == "C":
        return balance, sum(deltas)
    raise ValueError("Expected A or C.")


def reviewer_keys(scores, version):
    return {
        name: rank_key(version, [scores[p, name, version][0] - scores[p, name, "H"][0]
                                 for p in PAPERS])
        for name in (*PANEL, SPECIALIST)
    }


def rank(key, keys):
    """Reviewers tied on both metrics share a rank."""
    return 1 + sum(other < key for other in set(keys))


def interval(values, rng, specialist=False):
    # Panel intervals use interpolated percentiles. Specialist intervals use order statistics.
    n = len(values)
    if specialist:
        draws = sorted(sum(rng.choices(values, k=n)) / n for _ in range(10_000))
        return draws[250], draws[9750]
    draws = sorted(sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(10_000))

    def percentile(q):
        position = (len(draws) - 1) * q
        i = int(position)
        weight = position - i
        return draws[i] * (1 - weight) + draws[i + 1] * weight

    return percentile(0.025), percentile(0.975)


def differences(scores, papers):
    print("Mean differences across the five reviewers")
    print("       Rating  Soundness  Presentation  Contribution")
    for x, y in ("AH", "CH", "CA"):
        pairs = [(scores[p, m, x], scores[p, m, y]) for p in papers for m in PANEL]
        delta = [sum(a[i] - b[i] for a, b in pairs) / len(pairs) for i in range(len(FIELDS))]
        print(f"{x}-{y}   {delta[0]:+.3f}  {delta[1]:+9.3f}  {delta[2]:+12.3f}  {delta[3]:+12.3f}")


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    scores = load()

    rng = random.Random(20260725)
    print("Original automated scores | 117 papers | 95% paper-bootstrap intervals")
    for version, seed in (("A", 20220724 + 7001), ("C", 20220724 + 7002)):
        # Keep the bootstrap draw order independent of the leaderboard order.
        keys = reviewer_keys(scores, version)
        rows = {}
        panel = "Five-model panel"
        for name in (*PANEL, panel, SPECIALIST):
            models = PANEL if name == panel else (name,)
            values, counts = win_rates(scores, PAPERS, models, version)
            special = name == SPECIALIST
            low, high = interval(values, random.Random(seed) if special else rng, special)
            rows[name] = (sum(values) / len(values), low, high, counts)

        label = "Mean |A-H|" if version == "A" else "Mean C-H"
        print(f"\nRank  Reviewer              {version}/H   {label:>11}     95% CI         Wins/Ties/Losses")
        for name in sorted(keys, key=keys.get):
            place = rank(keys[name], keys.values())
            gap = keys[name][1] / len(PAPERS)
            secondary = f"{gap:.3f}" if version == "A" else f"{gap:+.3f}"
            rate, low, high, counts = rows[name]
            print(f"{place:4}  {name:18}  {rate:5.1%}   {secondary:>11}     [{low:.1%}, {high:.1%}]    {counts}")
        rate, low, high, counts = rows[panel]
        print(f"   -  {panel:18}  {rate:5.1%}             -     [{low:.1%}, {high:.1%}]    {counts}")
    print()
    differences(scores, PAPERS)


if __name__ == "__main__":
    main()
