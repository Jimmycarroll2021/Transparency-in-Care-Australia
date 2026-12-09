from scrapers.build_site_data import project, simplify, suburb_key


def test_simplify_keeps_closed_ring():
    # A closed square ring starts and ends on one point; it must not collapse to two points.
    ring = [(0, 0), (5, 0.1), (10, 0), (10, 10), (0, 10), (0, 0)]
    out = simplify(ring, tol=1)
    assert len(out) >= 4
    assert out[0] == out[-1]


def test_project_orders_east_and_south():
    sx, sy = project(151.2, -33.9)  # Sydney
    px, py = project(115.9, -31.95)  # Perth
    hx, hy = project(147.3, -42.9)  # Hobart
    assert sx > px  # east is right
    assert hy > sy  # south is down


def test_suburb_key_matches_abs_names():
    assert suburb_key("Kingston (ACT)") == suburb_key("KINGSTON")
    assert suburb_key("St Kilda East") == suburb_key("Saint Kilda East")
    assert suburb_key("Mount Druitt") == suburb_key("MT DRUITT")
