import pytest

from b3tx.eval.stats import bootstrap_mean, paired_mean_difference


def test_bootstrap_mean_of_constant_has_no_spread():
    s = bootstrap_mean([1.0] * 20, "x")
    assert (s.metric, s.value, s.ci_low, s.ci_high) == ("x", 1.0, 1.0, 1.0)


def test_bootstrap_mean_interval_contains_the_mean():
    s = bootstrap_mean([0.0, 1.0] * 20, "x")
    assert s.value == 0.5 and s.ci_low < 0.5 < s.ci_high


def test_bootstrap_mean_of_nothing_is_zero_not_a_crash():
    assert bootstrap_mean([], "x").value == 0.0


def test_paired_difference_uses_only_common_keys():
    s = paired_mean_difference({"a": 0.0, "b": 1.0}, {"a": 1.0, "c": 0.0}, "m")
    assert s.metric == "m_difference" and s.value == pytest.approx(1.0)


def test_paired_difference_is_seeded():
    a, b = {str(i): float(i % 2) for i in range(30)}, {str(i): float(i % 3 == 0) for i in range(30)}
    assert paired_mean_difference(a, b, "m") == paired_mean_difference(a, b, "m")
