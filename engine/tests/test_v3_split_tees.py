"""v3.0: T-junction splitting is linear-time and gives exactly what the original quadratic splitter gave.
The original restarted its scan after every split (edges x nodes per split): on the held-out drawing's full network
the validator never finished."""
import networkx as nx
from hypothesis import given, settings, strategies as st, HealthCheck
from medgas_architect.generate.router import _split_tees


def _reference(G, tol=1e-6):
    """The original algorithm (v1.0-v3.0 before this fix), kept as the oracle."""
    nodes = list(G.nodes)
    changed = True
    while changed:
        changed = False
        for (a, b, data) in list(G.edges(data=True)):
            ax, ay = a; bx, by = b
            for n in nodes:
                if n in (a, b):
                    continue
                nx_, ny_ = n
                if min(ax, bx) - tol <= nx_ <= max(ax, bx) + tol and min(ay, by) - tol <= ny_ <= max(ay, by) + tol:
                    cross = (bx - ax) * (ny_ - ay) - (by - ay) * (nx_ - ax)
                    if abs(cross) <= tol * max(1.0, abs(bx - ax) + abs(by - ay)):
                        G.remove_edge(a, b)
                        G.add_edge(a, n, **data); G.add_edge(n, b, **data)
                        changed = True
                        break
            if changed:
                break


coord = st.integers(min_value=0, max_value=12).map(float)
seg = st.tuples(coord, coord, coord, coord).filter(lambda s: (s[0] == s[2]) != (s[1] == s[3]))   # axis-parallel


@settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much])
@given(st.lists(seg, min_size=1, max_size=12))
def test_split_tees_matches_the_original_splitter(segs):
    def graph():
        G = nx.Graph()
        for i, (x0, y0, x1, y1) in enumerate(segs):
            G.add_edge((x0, y0), (x1, y1), zone=f"Z{i % 3}")
        return G
    a, b = graph(), graph()
    _reference(a)
    _split_tees(b)
    edges = lambda G: {frozenset(e) for e in G.edges}
    assert edges(b) == edges(a) and set(b.nodes) == set(a.nodes)


def test_split_tees_handles_a_large_network_quickly():
    import time
    G = nx.Graph()
    for k in range(400):                       # a comb: one long trunk, 400 branches teeing into it
        G.add_edge((float(k), 0.0), (float(k), 5.0))
    G.add_edge((-1.0, 0.0), (400.0, 0.0))
    t = time.time()
    _split_tees(G)
    assert time.time() - t < 5.0 and G.number_of_edges() == 400 + 401
