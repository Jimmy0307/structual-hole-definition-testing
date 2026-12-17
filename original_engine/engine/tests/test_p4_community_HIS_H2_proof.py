"""RESEARCHER_DECISIONS_P4 round 5 A7-H2: independent test that a connected component holding a single community
(including every isolate) can carry NO cross-community bridging score, so HIS = 0.0 there is the exact value of
Lou & Tang 2013 Definition 2 / Eq.(2)-(3) with the Eq.(4) initialisation -- not a null coerced to zero.

Code path: pure Python (dicts, floats, itertools); it does NOT import diffusion/his_core.py, numpy or scipy for the
iteration.  The plugin is used only as the object under test.

Proof checked here (induction over the Algorithm 1 iterations, for ANY non-negative authority r):
  Let K be a connected component whose nodes all belong to community C_j.
  (t = 0, Eq.4)  I_0(v, C_i) = r(v) if v in C_i else 0, so I_0(v, C_i) = 0 for every v in K and every i != j.
  (t -> t+1)     Eq.(2): I_{t+1}(v, C_i) = max(I_t(v, C_i), max_{u in N(v)} P_t(u, C_i)).  N(v) is inside K (component).
                 P_t(u, C_i) = alpha_i I_t(u, C_i) + max_{S containing C_i} beta_S H_t(u, S), and by Eq.(3)
                 H_t(u, S) = min_{C_q in S} I_t(u, C_q) <= I_t(u, C_i) = 0.  Hence P_t(u, C_i) = 0 and
                 I_{t+1}(v, C_i) = 0 for i != j.
  (score)        every S with |S| >= 2 contains some C_i != C_j, so H(v, S) = 0 and max_{|S|>=2} beta_S H(v, S) = 0.0.
The same induction gives COMPONENT INDEPENDENCE in general: supp I_t(v, .) is contained in the communities of v's
component at every t.  The tests (1) iterate Eq.(2)-(3) literally and assert both invariants at EVERY iteration,
(2) assert the final degenerate score is exactly 0.0 and that the plugin emits 0.0 with the degeneracy status and a
null maximizing_subset_size (nulls elsewhere untouched), and (3) run a negative control: adding one edge that bridges
two single-community components makes the score of the bridge endpoints strictly positive, so the test can fail.
"""
import itertools
import random
import sys
from pathlib import Path


def _root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "harness" / "shb_plugin.py").is_file():
            return parent
    raise RuntimeError("supervisor root not found")


S = _root()
for _p in (S / "tests", S / "methods", S / "harness"):
    if str(_p) not in sys.path:
        sys.path.append(str(_p))

import _p4_c1b_testutil as U  # noqa: E402
import shb_plugin as plug  # noqa: E402

HIS = plug.load_plugin(S / "methods" / "HIS.py", S / "methods")
ALPHA = 0.3
DEGENERATE = {"ZERO_BY_DEFINITION_SINGLE_COMMUNITY_COMPONENT", "ZERO_BY_DEFINITION_ISOLATE_SINGLETON_COMMUNITY"}


# ------------------------------------------------------------------------------------- pure-Python reference

def beta(q):
    return 0.5 - 0.5 ** q


def components_py(adj):
    comp, cid = {}, 0
    for s in sorted(adj):
        if s in comp:
            continue
        stack = [s]
        comp[s] = cid
        while stack:
            x = stack.pop()
            for y in adj[x]:
                if y not in comp:
                    comp[y] = cid
                    stack.append(y)
        cid += 1
    return comp


def eq23_with_invariants(adj, label, authority, max_iter=4000):
    """Literal Eq.(4) init + Eq.(2)-(3) iteration over ALL subsets of ALL communities of the graph; asserts the
    component-independence invariant at every iteration and returns (score, iterations)."""
    comms = sorted(set(label.values()))
    comp = components_py(adj)
    comp_comms = {}
    for v, c in comp.items():
        comp_comms.setdefault(c, set()).add(label[v])
    subsets = [s for q in range(2, len(comms) + 1) for s in itertools.combinations(comms, q)]
    I = {v: {c: (authority[v] if label[v] == c else 0.0) for c in comms} for v in adj}

    def check(state):
        for v in adj:
            allowed = comp_comms[comp[v]]
            for c in comms:
                if c not in allowed:
                    assert state[v][c] == 0.0, (v, c)      # component independence (exact zero)

    check(I)
    for it in range(1, max_iter + 1):
        P = {}
        for u in adj:
            best = {c: 0.0 for c in comms}
            for s in subsets:
                h = beta(len(s)) * min(I[u][c] for c in s)
                for c in s:
                    if h > best[c]:
                        best[c] = h
            P[u] = {c: ALPHA * I[u][c] + best[c] for c in comms}
        nxt = {v: {c: max([I[v][c]] + [P[u][c] for u in adj[v]]) for c in comms} for v in adj}
        check(nxt)
        delta = max((nxt[v][c] - I[v][c] for v in adj for c in comms), default=0.0)
        I = nxt
        if delta <= 1e-15:
            break
    else:
        raise AssertionError("not converged")
    score = {v: max([0.0] + [beta(len(s)) * min(I[v][c] for c in s) for s in subsets]) for v in adj}
    return score, it, comp, comp_comms


def set_partitions(items):
    if not items:
        yield []
        return
    first, rest = items[0], items[1:]
    for part in set_partitions(rest):
        for k in range(len(part)):
            yield part[:k] + [[first] + part[k]] + part[k + 1:]
        yield [[first]] + part


def all_graphs(n):
    pairs = list(itertools.combinations(range(n), 2))
    for mask in range(1 << len(pairs)):
        adj = {i: set() for i in range(n)}
        for b, (u, v) in enumerate(pairs):
            if mask >> b & 1:
                adj[u].add(v)
                adj[v].add(u)
        yield adj


def assert_degenerate_zero(adj, label, authority):
    score, _, comp, comp_comms = eq23_with_invariants(adj, label, authority)
    single = [v for v in adj if len(comp_comms[comp[v]]) == 1]
    assert all(score[v] == 0.0 for v in single)                    # exact zero, no tolerance
    return score, single


# ------------------------------------------------------------------------------------- tests

def test_exhaustive_n_le_4_all_component_respecting_partitions_any_authority():
    """Every graph on <= 4 nodes x every disjoint partition whose blocks lie inside components x 2 authorities."""
    rng = random.Random(20261209)
    cases = degenerate_nodes = 0
    for n in range(1, 5):
        for adj in all_graphs(n):
            comp = components_py(adj)
            for part in set_partitions(list(range(n))):
                if any(len({comp[v] for v in block}) > 1 for block in part):
                    continue
                label = {v: k for k, block in enumerate(part) for v in block}
                for authority in ({v: 1.0 / n for v in adj}, {v: rng.uniform(0.01, 1.0) for v in adj}):
                    _, single = assert_degenerate_zero(adj, label, authority)
                    degenerate_nodes += len(single)
                    cases += 1
    assert cases > 1000 and degenerate_nodes > 0


def test_random_disconnected_graphs_with_mixed_components():
    rng = random.Random(7)
    for _ in range(40):
        adj, base, label, nxt = {}, 0, {}, 0
        for _ in range(rng.randint(2, 4)):
            size = rng.randint(1, 6)
            sub = U.random_adj(size, rng.choice([.4, .8]), rng)
            k = 1 if rng.random() < .5 else rng.randint(1, min(3, size))
            for i, nb in sub.items():
                adj[base + i] = {base + j for j in nb}
                label[base + i] = nxt + rng.randrange(k)
            base += size
            nxt += k
        assert_degenerate_zero(adj, label, {v: rng.uniform(0.01, 1.0) for v in adj})


def test_negative_control_bridging_edge_creates_positive_score():
    """Two single-community components (scores 0.0); one bridging edge -> 2-community component -> positive score."""
    left = {0: {1, 2}, 1: {0, 2}, 2: {0, 1}}
    right = {3: {4, 5}, 4: {3, 5}, 5: {3, 4}}
    adj = {**left, **right}
    label = {0: 0, 1: 0, 2: 0, 3: 1, 4: 1, 5: 1}
    auth = {v: 1 / 6 for v in adj}
    score, single = assert_degenerate_zero(adj, label, auth)
    assert len(single) == 6 and all(s == 0.0 for s in score.values())
    bridged = {v: set(nb) for v, nb in adj.items()}
    bridged[2].add(3)
    bridged[3].add(2)
    score2, single2 = assert_degenerate_zero(bridged, label, auth)
    assert single2 == [] and score2[2] > 0.0 and score2[3] > 0.0


def test_plugin_emits_exact_zero_with_degeneracy_status_and_keeps_nulls():
    """The plugin (native path) vs the pure-Python reference: exact 0.0 + degeneracy status on single-community
    components; computed rows agree within 1e-10; maximizing_subset_size is null ONLY on degenerate rows."""
    import networkx as nx

    seen_degenerate = seen_computed = 0
    for n in range(1, 6):
        for adj in all_graphs(n):
            g = U.one_mode_graph(adj)
            rows = HIS.compute_chunk(g, list(range(n)), HIS.PARAMETERS)
            label = {i: r["community_id"] for i, r in enumerate(rows)}
            full = nx.Graph()
            full.add_nodes_from(range(n))
            full.add_edges_from((u, v) for u in adj for v in adj[u])
            authority = nx.pagerank(full, alpha=.85, tol=1e-15, max_iter=10000, weight=None)
            score, _, comp, comp_comms = eq23_with_invariants(adj, label, authority)
            for v, row in enumerate(rows):
                if len(comp_comms[comp[v]]) == 1:
                    assert row["HIS_score"] == 0.0 and row["his_domain_status"] in DEGENERATE
                    assert row["maximizing_subset_size"] is None
                    seen_degenerate += 1
                else:
                    assert row["his_domain_status"] not in DEGENERATE
                    assert isinstance(row["maximizing_subset_size"], int)
                    assert abs(row["HIS_score"] - score[v]) <= 1e-10
                    seen_computed += 1
    assert seen_degenerate > 0 and seen_computed > 0
