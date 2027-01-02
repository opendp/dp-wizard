def round_2(number) -> float:
    """
    >>> round_2(1234)
    1200.0
    >>> round_2(0.001234)
    0.0012
    """
    return float(f"{number:.2g}")


def make_cut_points(
    lower_bound: float, upper_bound: float, bin_count: int
) -> list[float]:
    """
    Space cut points evenly from lower_bound to upper_bound.
    Keep integer grids exact so distinct years do not round to the same value.

    >>> make_cut_points(0, 10, 2)
    [0.0, 5.0, 10.0]
    >>> make_cut_points(-1, 1, 4)
    [-1.0, -0.5, 0.0, 0.5, 1.0]

    >>> make_cut_points(2015, 2025, 2)
    [2015.0, 2020.0, 2025.0]

    Otherwise, round to two significant digits. This can leave fewer
    distinct cut points than requested.

    >>> make_cut_points(1, 1.01, 4)
    [1.0]
    """
    bin_width = (upper_bound - lower_bound) / bin_count
    points = (lower_bound + i * bin_width for i in range(bin_count + 1))
    # Duplicate values would cause an error in Polars.
    if float(lower_bound).is_integer() and bin_width.is_integer():
        return sorted(set(points))
    return sorted({round_2(point) for point in points})
