"""TEST-ONLY dummy plugin whose domain inputs are unavailable (degree, inverse degree; isolates undefined)."""
import _dummy_common as C

METHOD_ID = "dummy_domainfail"
PLUGIN_VERSION = "1.0.0"
UNIT_LEVEL = "node"
DOMAIN = C.DOMAIN
PARAMETERS = {"formula": "degree and 1/degree", "undefined": None}
SOURCE = C.SOURCE
OUTPUT_COLUMNS = ["node_id", "degree", "inverse_degree", "undefined_reason"]


def domain_check(graph):
    return ["DOMAIN_INPUT_NOT_AVAILABLE:shared_patent_count"]


def compute_chunk(graph, ego_indices, parameters):
    C.behaviour_hooks()
    return C.degree_rows(graph, ego_indices)


def graph_level(graph, parameters):
    return None


def oracle(graph, rows, parameters, *, sample_seed=20261208):
    return C.degree_oracle(graph, rows)


def estimate_work(graph):
    return C.estimate(graph)
