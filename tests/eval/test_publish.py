from b3tx.eval.publish import diff_published, write_results


def test_same_numbers_have_no_diff(tmp_path):
    data = {"runs": {"bm25": {"hit_at_5": {"value": 0.5, "ci_low": 0.4}}}, "n": 70}
    write_results(tmp_path, "busca", "# x\n", data)
    assert diff_published(tmp_path / "busca.json", data) == []
    assert (tmp_path / "busca.md").read_text(encoding="utf-8") == "# x\n"


def test_changed_number_or_missing_key_is_reported(tmp_path):
    write_results(tmp_path, "busca", "", {"runs": {"bm25": {"v": 0.5}}, "n": 70})
    assert diff_published(tmp_path / "busca.json", {"runs": {"bm25": {"v": 0.6}}, "n": 70}) == ["runs.bm25.v: 0.5 -> 0.6"]
    assert diff_published(tmp_path / "busca.json", {"runs": {}, "n": 70}) == ["runs.bm25: published but not recomputed"]


def test_missing_published_file_is_a_diff(tmp_path):
    assert diff_published(tmp_path / "none.json", {"n": 1}) == [f"{tmp_path / 'none.json'}: not published"]
