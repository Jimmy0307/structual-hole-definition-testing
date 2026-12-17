"""TEST-ONLY P3 layer plugin (one_mode_undirected on: assignee_projection,inventor_projection,CPC_group_projection)."""
import _dummy_common as C

METHOD_ID = "dummy_layer_und"
PLUGIN_VERSION = "1.0.0"
UNIT_LEVEL = "node"
DOMAIN = C.layer_domain(["assignee_projection", "inventor_projection", "CPC_group_projection"], "one_mode_undirected")
PARAMETERS = {"formula": "degree and graph-type secondary count"}
SOURCE = C.SOURCE
OUTPUT_COLUMNS = C.LAYER_OUTPUT_COLUMNS


def domain_check(graph):
    return []


def compute_chunk(graph, ego_indices, parameters):
    C.behaviour_hooks()
    return C.layer_rows(graph, ego_indices)


def graph_level(graph, parameters):
    return None


def oracle(graph, rows, parameters, *, sample_seed=20261208):
    return C.layer_oracle(graph, rows)


def estimate_work(graph):
    return C.estimate(graph)
