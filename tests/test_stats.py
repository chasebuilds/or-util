import pytest

from or_util.stats import mean, median, percentile


@pytest.mark.parametrize("xs,q,want", [
    ([2, 3, 4, 5, 10], 50, 4), ([2, 3, 4, 5, 10], 90, 8), ([2, 3, 4, 5, 10], 0, 2),
    ([2, 3, 4, 5, 10], 100, 10), ([5], 90, 5), ([1, 2], 50, 1.5), ([4, 1, 3, 2], 50, 2.5),
    ([10, 20, 30, 40], 25, 17.5), ([10, 20, 30, 40], 75, 32.5), ([0, 100], 10, 10),
])
def test_percentile_values(xs, q, want):
    assert percentile(xs, q) == pytest.approx(want)


def test_percentile_empty_is_none():
    assert percentile([], 50) is None and median([]) is None and mean([]) is None


@pytest.mark.parametrize("q", [-1, 100.1, 101, -0.01])
def test_percentile_rejects_out_of_range(q):
    with pytest.raises(ValueError):
        percentile([1, 2, 3], q)


def test_percentile_does_not_mutate_input():
    xs = [3, 1, 2]
    percentile(xs, 50)
    assert xs == [3, 1, 2]


@pytest.mark.parametrize("xs,want", [([1, 2, 3], 2), ([1, 2, 3, 4], 2.5), ([7], 7), ([-1, 1], 0)])
def test_median(xs, want):
    assert median(xs) == want


@pytest.mark.parametrize("xs,want", [([1, 2, 3], 2), ([2], 2), ([0, 10], 5), ([-2, 2], 0)])
def test_mean(xs, want):
    assert mean(xs) == want
