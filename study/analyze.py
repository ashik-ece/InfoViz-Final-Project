"""Score the user-study result files and write a summary table and figure.

Run: python -m study.analyze                     (reads study/results/*.csv, writes summary.md and figure there)

Raw result files stay out of git; only aggregated numbers should go into the report.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from src.config import ROOT

ENCODINGS = ["count", "rate", "surprise"]
LABELS = {"count": "Raw count", "rate": "Rate per 100k", "surprise": "Bayesian surprise"}
COLUMNS = ["participant", "section", "block", "encoding", "set", "item", "answer", "time_ms", "tab_hidden"]


def load(results: Path) -> pd.DataFrame:
    frames = []
    for path in sorted(results.glob("*.csv")):
        df = pd.read_csv(path, dtype=str, keep_default_na=False)
        if list(df.columns) != COLUMNS:
            raise ValueError(f"{path.name}: not a study result file (unexpected columns)")
        frames.append(df.assign(file=path.name))
    if not frames:
        raise FileNotFoundError(f"no result files (*.csv) in {results}")
    data = pd.concat(frames, ignore_index=True)
    clash = data.groupby("participant").file.nunique()
    if (clash > 1).any():
        raise ValueError(f"participant number(s) {sorted(clash[clash > 1].index)} appear in more than one file")
    return data


def sus_score(answers: dict[int, int]) -> float:
    """System Usability Scale (Brooke, 1996): odd items count answer-1, even items 5-answer, sum times 2.5."""
    if sorted(answers) != list(range(1, 11)):
        raise ValueError("SUS needs answers to all ten items")
    return 2.5 * sum((v - 1) if i % 2 else (5 - v) for i, v in answers.items())


def score(data: pd.DataFrame, key: dict) -> pd.DataFrame:
    """Rows of the timed sections with correctness; times from trials where the tab was hidden are blanked."""
    trials = data[data.section.isin(["map", "dashboard"])].copy()
    trials["correct"] = [a == key[i]["answer"] for a, i in zip(trials.answer, trials["item"])]
    trials["cant_tell"] = trials.answer == "Can't tell"
    trials["cue"] = [key[i].get("count_cue", "") for i in trials["item"]]
    trials["seconds"] = pd.to_numeric(trials.time_ms) / 1000
    trials.loc[(trials.section == "map") & (trials.tab_hidden == "1"), "seconds"] = float("nan")
    return trials


def per_participant(trials: pd.DataFrame) -> pd.DataFrame:
    maps = trials[trials.section == "map"]
    return maps.groupby(["participant", "encoding"]).agg(
        error=("correct", lambda s: 1 - s.mean()), cant_tell=("cant_tell", "mean"), seconds=("seconds", "median")).reset_index()


def friedman(table: pd.DataFrame, value: str) -> str:
    from scipy.stats import friedmanchisquare

    wide = table.pivot(index="participant", columns="encoding", values=value).dropna()
    if len(wide) < 5 or (wide.nunique(axis=1) == 1).all():
        return "not computed (too few participants or no differences)"
    stat, p = friedmanchisquare(*(wide[e] for e in ENCODINGS))
    return f"chi-square(2) = {stat:.2f}, p = {p:.3f}, n = {len(wide)}"


def summarize(data: pd.DataFrame, key: dict) -> str:
    trials = score(data, key)
    pp = per_participant(trials)
    maps = trials[trials.section == "map"]
    n = data.participant.nunique()
    lines = [f"# User study results (n = {n})", "",
             "## Map questions by encoding", "",
             "| Encoding | Error rate, mean (min to max) | \"Can't tell\" | Median time per question, s (min to max) |",
             "|---|---|---|---|"]
    for enc in ENCODINGS:
        g = pp[pp.encoding == enc]
        lines.append(f"| {LABELS[enc]} | {g.error.mean():.0%} ({g.error.min():.0%} to {g.error.max():.0%}) | {g.cant_tell.mean():.0%} "
                     f"| {g.seconds.mean():.1f} ({g.seconds.min():.1f} to {g.seconds.max():.1f}) |")
    lines += ["", "Times are the mean over participants of each participant's median.", "",
              "## Error rate by whether raw counts point the right way", "",
              "| Encoding | Counts agree | Counts mislead |", "|---|---|---|"]
    for enc in ENCODINGS:
        cells = []
        for cue in ("agrees", "misleads"):
            g = maps[(maps.encoding == enc) & (maps.cue == cue)]
            cells.append(f"{1 - g.correct.mean():.0%} ({int((~g.correct).sum())} of {len(g)})" if len(g) else "n/a")
        lines.append(f"| {LABELS[enc]} | {cells[0]} | {cells[1]} |")
    lines += ["", "Friedman test across the three encodings (exploratory; the sample is small):", "",
              f"* error rate: {friedman(pp, 'error')}", f"* time: {friedman(pp, 'seconds')}"]

    dash = trials[trials.section == "dashboard"]
    lines += ["", "## Dashboard tasks", "", "| Task | Correct | Median time, s |", "|---|---|---|"]
    for item, g in dash.groupby("item"):
        lines.append(f"| {item} | {int(g.correct.sum())} of {len(g)} | {g.seconds.median():.0f} |")

    values = _sus_by_participant(data)
    lines += ["", "## System Usability Scale", ""]
    if len(values):
        spread = f", SD {values.std():.1f}" if len(values) > 1 else ""
        lines.append(f"Mean {values.mean():.1f}{spread}, range {values.min():.1f} to {values.max():.1f} (n = {len(values)}).")

    hidden = int(((data.section == "map") & (data.tab_hidden == "1")).sum())
    meta = data[data.section == "meta"]
    lines += ["", "## Sample and data quality", "",
              f"* Colour-vision deficiency: {meta[meta['item'] == 'colour_vision'].answer.value_counts().to_dict()}",
              f"* Reads maps or charts: {meta[meta['item'] == 'map_experience'].answer.value_counts().to_dict()}",
              f"* Map trials left out of timing because the tab was hidden: {hidden}"]
    comments = [c for c in data[data.section == "comment"].answer if c]
    if comments:
        lines += ["", "## Comments", ""] + [f"* {' '.join(c.split())}" for c in comments]
    return "\n".join(lines) + "\n"


def _sus_by_participant(data: pd.DataFrame) -> pd.Series:
    return pd.Series({p: sus_score({int(i[3:]): int(a) for i, a in zip(g["item"], g.answer)})
                      for p, g in data[data.section == "sus"].groupby("participant")}, dtype=float)


def latex(data: pd.DataFrame, key: dict, figure_name: str) -> str:
    """The results as a LaTeX fragment (tables and figure only; the interpretation is written by hand)."""
    trials = score(data, key)
    pp = per_participant(trials)
    maps, dash = trials[trials.section == "map"], trials[trials.section == "dashboard"]

    def errors(enc, cue):
        g = maps[(maps.encoding == enc) & (maps.cue == cue)]
        return f"{int((~g.correct).sum())}/{len(g)}" if len(g) else "n/a"

    rows = []
    for enc in ENCODINGS:
        g = pp[pp.encoding == enc]
        rows.append(f"{LABELS[enc]} & {100 * g.error.mean():.0f}\\% & {errors(enc, 'agrees')} & {errors(enc, 'misleads')} "
                    f"& {100 * g.cant_tell.mean():.0f}\\% & {g.seconds.mean():.1f} ({g.seconds.min():.1f}--{g.seconds.max():.1f}) \\\\")
    sus = _sus_by_participant(data)
    tasks = ", ".join(f"{item}: {int(g.correct.sum())} of {len(g)}" for item, g in dash.groupby("item"))
    n = data.participant.nunique()
    text = [r"\textbf{Results} ($n = %d$). Table~\ref{tab:study} and Figure~\ref{fig:study} summarise the map questions." % n,
            f"Friedman test across encodings (exploratory): error rate, {friedman(pp, 'error')}; time, {friedman(pp, 'seconds')}.",
            f"Dashboard tasks answered correctly: {tasks}."]
    if len(sus):
        spread = f", SD {sus.std():.1f}" if len(sus) > 1 else ""
        text.append(f"System Usability Scale: mean {sus.mean():.1f}{spread}, range {sus.min():.1f}--{sus.max():.1f}.")
    out = [*text, "",
           r"\begin{table}[htbp]\centering\small",
           r"\caption{Map questions by encoding. Errors are split by whether the raw count points the right way; time is the "
           r"mean (range) over participants of each participant's median seconds per question.}\label{tab:study}",
           r"\begin{tabular}{@{}lccccc@{}}\toprule",
           r"Encoding & Error rate & Errors, counts agree & Errors, counts mislead & Can't tell & Time (s) \\ \midrule",
           *rows, r"\bottomrule\end{tabular}\end{table}",
           r"\begin{figure}[htbp]\centering",
           r"\includegraphics[width=0.85\linewidth]{%s}" % figure_name,
           r"\caption{Each participant's error rate and median time; the bar marks the mean.}\label{fig:study}\end{figure}"]
    return "\n".join(out) + "\n"


def figure(data: pd.DataFrame, key: dict, path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    pp = per_participant(score(data, key))
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.4))
    for ax, value, title in zip(axes, ["error", "seconds"], ["Error rate", "Median time per question (s)"]):
        for x, enc in enumerate(ENCODINGS):
            vals = pp[pp.encoding == enc][value].dropna()
            ties = vals.groupby(vals).cumcount() - (vals.groupby(vals).transform("size") - 1) / 2      # spread equal values
            ax.scatter(x + 0.07 * ties, vals, s=28, facecolors="none", edgecolors="#595959", label="participant" if x == 0 else None)
            ax.hlines(vals.mean(), x - 0.28, x + 0.28, colors="#54278F", linewidth=3, label="mean" if x == 0 else None)
        ax.set_xticks(range(3), [LABELS[e].replace(" ", "\n", 1) for e in ENCODINGS])
        ax.set_title(title, fontsize=11)
        ax.set_ylim(bottom=-0.03 if value == "error" else 0)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    axes[0].legend(frameon=False, fontsize=9)
    fig.tight_layout()
    fig.savefig(path, dpi=200)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--results", type=Path, default=ROOT / "study" / "results")
    parser.add_argument("--tex", type=Path, help="also write a LaTeX fragment (and its figure) for the report")
    args = parser.parse_args()
    key = json.loads((ROOT / "study" / "answer_key.json").read_text())
    data = load(args.results)
    report = summarize(data, key)
    (args.results / "summary.md").write_text(report)
    figure(data, key, args.results / "study_results.png")
    print(report)
    print(f"written to {args.results}/summary.md and study_results.png")
    if args.tex:
        figure(data, key, args.tex.with_suffix(".png"))
        args.tex.write_text(latex(data, key, args.tex.with_suffix(".png").name))
        print(f"written to {args.tex}")


if __name__ == "__main__":
    main()
