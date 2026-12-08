"""User-study material: stimuli match the data, the design is balanced, and the scoring is right."""
import json
from collections import Counter

import pytest

from src.config import ROOT
from study import analyze, build

STIMULI = json.loads((ROOT / "site" / "study" / "stimuli.json").read_text())
KEY = json.loads((ROOT / "study" / "answer_key.json").read_text())


def test_committed_material_matches_a_rebuild(tmp_path, monkeypatch):
    monkeypatch.setattr(build, "STIMULI", tmp_path / "stimuli.json")
    monkeypatch.setattr(build, "ANSWER_KEY", tmp_path / "answer_key.json")
    build.main()
    fresh = json.loads((tmp_path / "stimuli.json").read_text())
    assert json.loads((tmp_path / "answer_key.json").read_text()) == KEY
    for part in ("sets", "dashboard", "schedule", "maps"):
        assert fresh[part] == STIMULI[part], part


def test_page_data_is_complete_and_holds_no_answers():
    n = len(STIMULI["tracts"])
    assert len(STIMULI["maps"]) == 9
    assert all(len(m["fills"]) == n for m in STIMULI["maps"].values())
    for info in STIMULI["sets"].values():
        for trial in [info["practice"], *info["trials"]]:
            assert set(trial) == {"id", "areas", "question", "options"}
            assert all(a in STIMULI["outlines"] for a in trial["areas"])


@pytest.mark.parametrize("participants", [6, 12])
def test_counterbalancing(participants):
    rows = STIMULI["schedule"][:participants]
    orders = Counter(tuple(b["encoding"] for b in blocks) for blocks in rows)
    pairs = Counter((b["encoding"], b["set"]) for blocks in rows for b in blocks)
    assert len(orders) == 6 and set(orders.values()) == {participants // 6}
    assert len(pairs) == 9 and set(pairs.values()) == {participants // 3}


def test_each_set_is_balanced():
    for set_id in "ABC":
        keys = [KEY[f"{set_id}-{i}"] for i in range(1, 7)]
        assert Counter(k["count_cue"] for k in keys) == {"agrees": 3, "misleads": 3}
        assert Counter(k["answer"] for k in keys[:4]) == {"Area A": 2, "Area B": 2}


def test_sus_scoring():
    assert analyze.sus_score({i: 3 for i in range(1, 11)}) == 50
    assert analyze.sus_score({i: 5 if i % 2 else 1 for i in range(1, 11)}) == 100
    with pytest.raises(ValueError):
        analyze.sus_score({1: 3})


def _result_file(path, participant, wrong_item):
    lines = [",".join(analyze.COLUMNS), f"{participant},meta,,,,colour_vision,no,,"]
    for block, (enc, set_id) in enumerate(zip(analyze.ENCODINGS, "ABC"), 1):
        for i in range(1, 7):
            item = f"{set_id}-{i}"
            answer = "Can't tell" if item == wrong_item else KEY[item]["answer"]
            lines.append(f"{participant},map,{block},{enc},{set_id},{item},{answer},{1000 * block},0")
    lines += [f"{participant},dashboard,,,,{d},{KEY[d]['answer']},5000," for d in ("D1", "D2", "D3")]
    lines += [f"{participant},sus,,,,sus{i},{4 if i % 2 else 2},," for i in range(1, 11)]
    path.write_text("\n".join(lines) + "\n")


def test_analysis_end_to_end(tmp_path):
    _result_file(tmp_path / "p01.csv", 1, "A-3")
    _result_file(tmp_path / "p02.csv", 2, "A-3")
    data = analyze.load(tmp_path)
    per = analyze.per_participant(analyze.score(data, KEY)).set_index(["participant", "encoding"])
    assert per.loc[("1", "count"), "error"] == pytest.approx(1 / 6)
    assert per.loc[("1", "rate"), "error"] == 0
    assert per.loc[("2", "surprise"), "seconds"] == 3
    report = analyze.summarize(data, KEY)
    assert "n = 2" in report and "Mean 75.0" in report and "| D1 | 2 of 2 | 5 |" in report
    fragment = analyze.latex(data, KEY, "study_results.png")
    assert "$n = 2$" in fragment and "D1: 2 of 2" in fragment and "mean 75.0" in fragment
    assert "Raw count & 17\\%" in fragment and "{study_results.png}" in fragment


def test_duplicate_participant_numbers_are_rejected(tmp_path):
    _result_file(tmp_path / "p01.csv", 1, "A-3")
    _result_file(tmp_path / "again.csv", 1, "A-3")
    with pytest.raises(ValueError):
        analyze.load(tmp_path)
