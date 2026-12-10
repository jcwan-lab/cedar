"""Dialogue graph contract v1: validation, canonical digest, diff, and JSONL/package codecs (G1-G5)."""

from dataclasses import dataclass
from enum import StrEnum
import hashlib
import json
from typing import Any

SUPPORTED_DIALOGUE_SCHEMA_VERSION = 1
EXCHANGE_PACKAGE_FORMAT = "cedar-exchange-v1"
VALID_ROLES = frozenset({"system", "user", "assistant", "tool"})
VALID_EDGE_KINDS = frozenset({"next", "lateral"})


class DialogueErrorCode(StrEnum):
    UNSUPPORTED_SCHEMA_VERSION = "dialogue.unsupported_schema_version"
    INVALID_GRAPH_SHAPE = "dialogue.invalid_graph_shape"
    DUPLICATE_NODE_ID = "dialogue.duplicate_node_id"
    DUPLICATE_EDGE_ID = "dialogue.duplicate_edge_id"
    UNKNOWN_ROOT = "dialogue.unknown_root"
    DUPLICATE_ROOT = "dialogue.duplicate_root"
    EMPTY_ROOTS = "dialogue.empty_roots"
    UNKNOWN_ENDPOINT = "dialogue.unknown_endpoint"
    INVALID_PORT = "dialogue.invalid_port"
    INVALID_PORT_DIRECTION = "dialogue.invalid_port_direction"
    DUPLICATE_EDGE_ORDER = "dialogue.duplicate_edge_order"
    INVALID_ROLE = "dialogue.invalid_role"
    INVALID_EDGE_KIND = "dialogue.invalid_edge_kind"
    NEXT_GRAPH_CYCLE = "dialogue.next_graph_cycle"
    UNMATCHED_TOOL_CALL_ID = "dialogue.unmatched_tool_call_id"


@dataclass(frozen=True)
class DialogueValidationIssue:
    path: str
    code: DialogueErrorCode
    message: str
    source_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "path": self.path,
            "code": self.code.value,
            "message": self.message,
        }
        if self.source_id is not None:
            data["source_id"] = self.source_id
        return data


def _is_out_port(port: str) -> bool:
    return port == "out" or port.startswith("out:")


def _is_in_port(port: str) -> bool:
    return port == "in" or port.startswith("in:")


def validate_dialogue_graph(graph: Any) -> list[DialogueValidationIssue]:
    """Validate a Dialogue graph snapshot; returns deterministic issues pointing to JSON paths."""
    issues: list[DialogueValidationIssue] = []
    if not isinstance(graph, dict):
        return [
            DialogueValidationIssue(
                path="$",
                code=DialogueErrorCode.INVALID_GRAPH_SHAPE,
                message="Graph must be a JSON object",
            )
        ]

    schema_version = graph.get("schema_version")
    if schema_version != SUPPORTED_DIALOGUE_SCHEMA_VERSION:
        issues.append(
            DialogueValidationIssue(
                path="schema_version",
                code=DialogueErrorCode.UNSUPPORTED_SCHEMA_VERSION,
                message=f"Unsupported dialogue schema_version: {schema_version!r}",
            )
        )
        return issues

    raw_nodes = graph.get("nodes")
    raw_edges = graph.get("edges")
    raw_roots = graph.get("roots")
    if not isinstance(raw_nodes, list):
        issues.append(
            DialogueValidationIssue(
                path="nodes",
                code=DialogueErrorCode.INVALID_GRAPH_SHAPE,
                message="nodes must be a list",
            )
        )
        return issues
    if not isinstance(raw_edges, list):
        issues.append(
            DialogueValidationIssue(
                path="edges",
                code=DialogueErrorCode.INVALID_GRAPH_SHAPE,
                message="edges must be a list",
            )
        )
        return issues
    if not isinstance(raw_roots, list) or len(raw_roots) == 0:
        issues.append(
            DialogueValidationIssue(
                path="roots",
                code=DialogueErrorCode.EMPTY_ROOTS,
                message="roots must be a non-empty list of node IDs",
            )
        )
        return issues

    node_map: dict[str, dict[str, Any]] = {}
    node_ports: dict[str, set[str]] = {}
    declared_tool_call_ids: set[str] = set()

    for idx, node in enumerate(raw_nodes):
        npath = f"nodes[{idx}]"
        if not isinstance(node, dict):
            issues.append(
                DialogueValidationIssue(
                    path=npath,
                    code=DialogueErrorCode.INVALID_GRAPH_SHAPE,
                    message="Node must be an object",
                )
            )
            continue

        nid = node.get("id")
        if not isinstance(nid, str) or not nid:
            issues.append(
                DialogueValidationIssue(
                    path=f"{npath}.id",
                    code=DialogueErrorCode.INVALID_GRAPH_SHAPE,
                    message="Node id must be a non-empty string",
                )
            )
            continue

        if nid in node_map:
            issues.append(
                DialogueValidationIssue(
                    path=f"{npath}.id",
                    code=DialogueErrorCode.DUPLICATE_NODE_ID,
                    message=f"Duplicate node id '{nid}'",
                    source_id=nid,
                )
            )
            continue

        role = node.get("role")
        if role not in VALID_ROLES:
            issues.append(
                DialogueValidationIssue(
                    path=f"{npath}.role",
                    code=DialogueErrorCode.INVALID_ROLE,
                    message=f"Invalid role '{role}'",
                    source_id=nid,
                )
            )

        ports = node.get("ports")
        if not isinstance(ports, list) or not all(isinstance(p, str) and p for p in ports):
            issues.append(
                DialogueValidationIssue(
                    path=f"{npath}.ports",
                    code=DialogueErrorCode.INVALID_PORT,
                    message="Node ports must be a list of non-empty strings",
                    source_id=nid,
                )
            )
            ports_set: set[str] = set()
        else:
            ports_set = set(ports)

        pos = node.get("position")
        if (
            not isinstance(pos, dict)
            or not isinstance(pos.get("x"), (int, float))
            or not isinstance(pos.get("y"), (int, float))
        ):
            issues.append(
                DialogueValidationIssue(
                    path=f"{npath}.position",
                    code=DialogueErrorCode.INVALID_GRAPH_SHAPE,
                    message="Node position must contain numeric x and y",
                    source_id=nid,
                )
            )

        tool_calls = node.get("tool_calls")
        if isinstance(tool_calls, list):
            for tc in tool_calls:
                if isinstance(tc, dict) and isinstance(tc.get("id"), str) and tc["id"]:
                    declared_tool_call_ids.add(tc["id"])

        node_map[nid] = node
        node_ports[nid] = ports_set

    # Verify tool_call_id links
    for idx, node in enumerate(raw_nodes):
        if isinstance(node, dict) and node.get("role") == "tool":
            tcid = node.get("tool_call_id")
            if not isinstance(tcid, str) or (declared_tool_call_ids and tcid not in declared_tool_call_ids):
                issues.append(
                    DialogueValidationIssue(
                        path=f"nodes[{idx}].tool_call_id",
                        code=DialogueErrorCode.UNMATCHED_TOOL_CALL_ID,
                        message=f"Tool node references unknown tool_call_id '{tcid}'",
                        source_id=str(node.get("id", "")),
                    )
                )

    seen_roots: set[str] = set()
    for idx, root_id in enumerate(raw_roots):
        if not isinstance(root_id, str) or root_id not in node_map:
            issues.append(
                DialogueValidationIssue(
                    path=f"roots[{idx}]",
                    code=DialogueErrorCode.UNKNOWN_ROOT,
                    message=f"Root node '{root_id}' does not exist in nodes",
                )
            )
        elif root_id in seen_roots:
            issues.append(
                DialogueValidationIssue(
                    path=f"roots[{idx}]",
                    code=DialogueErrorCode.DUPLICATE_ROOT,
                    message=f"Duplicate root '{root_id}'",
                    source_id=root_id,
                )
            )
        else:
            seen_roots.add(root_id)

    seen_edge_ids: set[str] = set()
    seen_order_keys: set[tuple[str, str, int]] = set()
    next_adj: dict[str, list[str]] = {nid: [] for nid in node_map}

    for idx, edge in enumerate(raw_edges):
        epath = f"edges[{idx}]"
        if not isinstance(edge, dict):
            issues.append(
                DialogueValidationIssue(
                    path=epath,
                    code=DialogueErrorCode.INVALID_GRAPH_SHAPE,
                    message="Edge must be an object",
                )
            )
            continue

        eid = edge.get("id")
        if not isinstance(eid, str) or not eid:
            issues.append(
                DialogueValidationIssue(
                    path=f"{epath}.id",
                    code=DialogueErrorCode.INVALID_GRAPH_SHAPE,
                    message="Edge id must be a non-empty string",
                )
            )
            continue

        if eid in seen_edge_ids:
            issues.append(
                DialogueValidationIssue(
                    path=f"{epath}.id",
                    code=DialogueErrorCode.DUPLICATE_EDGE_ID,
                    message=f"Duplicate edge id '{eid}'",
                    source_id=eid,
                )
            )
            continue
        seen_edge_ids.add(eid)

        src = edge.get("source")
        tgt = edge.get("target")
        src_port = edge.get("source_port")
        tgt_port = edge.get("target_port")
        kind = edge.get("kind")
        order = edge.get("order")

        if not isinstance(src, str) or src not in node_map:
            issues.append(
                DialogueValidationIssue(
                    path=f"{epath}.source",
                    code=DialogueErrorCode.UNKNOWN_ENDPOINT,
                    message=f"Unknown source node '{src}'",
                    source_id=eid,
                )
            )
        else:
            if not isinstance(src_port, str) or src_port not in node_ports[src]:
                issues.append(
                    DialogueValidationIssue(
                        path=f"{epath}.source_port",
                        code=DialogueErrorCode.INVALID_PORT,
                        message=f"Port '{src_port}' does not exist on node '{src}'",
                        source_id=eid,
                    )
                )
            elif not _is_out_port(src_port):
                issues.append(
                    DialogueValidationIssue(
                        path=f"{epath}.source_port",
                        code=DialogueErrorCode.INVALID_PORT_DIRECTION,
                        message=f"Source port '{src_port}' must be an outgoing port",
                        source_id=eid,
                    )
                )

        if not isinstance(tgt, str) or tgt not in node_map:
            issues.append(
                DialogueValidationIssue(
                    path=f"{epath}.target",
                    code=DialogueErrorCode.UNKNOWN_ENDPOINT,
                    message=f"Unknown target node '{tgt}'",
                    source_id=eid,
                )
            )
        else:
            if not isinstance(tgt_port, str) or tgt_port not in node_ports[tgt]:
                issues.append(
                    DialogueValidationIssue(
                        path=f"{epath}.target_port",
                        code=DialogueErrorCode.INVALID_PORT,
                        message=f"Port '{tgt_port}' does not exist on node '{tgt}'",
                        source_id=eid,
                    )
                )
            elif not _is_in_port(tgt_port):
                issues.append(
                    DialogueValidationIssue(
                        path=f"{epath}.target_port",
                        code=DialogueErrorCode.INVALID_PORT_DIRECTION,
                        message=f"Target port '{tgt_port}' must be an incoming port",
                        source_id=eid,
                    )
                )

        if kind not in VALID_EDGE_KINDS:
            issues.append(
                DialogueValidationIssue(
                    path=f"{epath}.kind",
                    code=DialogueErrorCode.INVALID_EDGE_KIND,
                    message=f"Invalid edge kind '{kind}'",
                    source_id=eid,
                )
            )

        if not isinstance(order, int) or isinstance(order, bool) or order < 0:
            issues.append(
                DialogueValidationIssue(
                    path=f"{epath}.order",
                    code=DialogueErrorCode.INVALID_GRAPH_SHAPE,
                    message="Edge order must be a non-negative integer",
                    source_id=eid,
                )
            )
        elif isinstance(src, str) and isinstance(kind, str):
            order_key = (src, kind, order)
            if order_key in seen_order_keys:
                issues.append(
                    DialogueValidationIssue(
                        path=f"{epath}.order",
                        code=DialogueErrorCode.DUPLICATE_EDGE_ORDER,
                        message=f"Duplicate order {order} for source '{src}' and kind '{kind}'",
                        source_id=eid,
                    )
                )
            seen_order_keys.add(order_key)

        if kind == "next" and isinstance(src, str) and isinstance(tgt, str) and src in next_adj and tgt in node_map:
            next_adj[src].append(tgt)

    # Check acyclicity on 'next' subgraph (lateral edges may cross branches)
    visit_state: dict[str, int] = {}

    def _has_cycle(node_id: str) -> bool:
        visit_state[node_id] = 1
        for nxt in next_adj.get(node_id, ()):
            st = visit_state.get(nxt, 0)
            if st == 1:
                return True
            if st == 0 and _has_cycle(nxt):
                return True
        visit_state[node_id] = 2
        return False

    for nid in sorted(next_adj):
        if visit_state.get(nid, 0) == 0 and _has_cycle(nid):
            issues.append(
                DialogueValidationIssue(
                    path="edges",
                    code=DialogueErrorCode.NEXT_GRAPH_CYCLE,
                    message=f"Cycle detected in 'next' subgraph involving node '{nid}'",
                    source_id=nid,
                )
            )
            break

    return issues


def canonicalize_dialogue_graph(graph: dict[str, Any]) -> dict[str, Any]:
    """Return a canonical copy with nodes and edges sorted by id while preserving ordered roots and ports."""
    canonical = dict(graph)
    canonical["nodes"] = sorted(
        (dict(n) for n in graph.get("nodes", [])),
        key=lambda n: str(n.get("id", "")),
    )
    canonical["edges"] = sorted(
        (dict(e) for e in graph.get("edges", [])),
        key=lambda e: str(e.get("id", "")),
    )
    canonical["roots"] = list(graph.get("roots", []))
    canonical["extensions"] = dict(graph.get("extensions", {}))
    return canonical


def compute_graph_digest(graph: dict[str, Any]) -> str:
    canonical = canonicalize_dialogue_graph(graph)
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def diff_dialogue_graphs(left: dict[str, Any], right: dict[str, Any]) -> list[str]:
    """Compare two Dialogue graphs across edges, ports, order, positions, roots, nodes, and extensions (G2)."""
    diffs: list[str] = []
    c_left = canonicalize_dialogue_graph(left)
    c_right = canonicalize_dialogue_graph(right)

    if c_left["roots"] != c_right["roots"]:
        diffs.append(f"roots differ: {c_left['roots']} != {c_right['roots']}")
    if c_left.get("extensions", {}) != c_right.get("extensions", {}):
        diffs.append("extensions differ")
    if c_left.get("tools") != c_right.get("tools"):
        diffs.append("tools differ")
    if c_left.get("parallel_tool_calls") != c_right.get("parallel_tool_calls"):
        diffs.append("parallel_tool_calls differ")

    left_nodes = {n["id"]: n for n in c_left["nodes"]}
    right_nodes = {n["id"]: n for n in c_right["nodes"]}
    for nid in sorted(set(left_nodes) | set(right_nodes)):
        if nid not in left_nodes:
            diffs.append(f"node added: {nid}")
        elif nid not in right_nodes:
            diffs.append(f"node removed: {nid}")
        elif left_nodes[nid] != right_nodes[nid]:
            diffs.append(f"node changed: {nid}")

    left_edges = {e["id"]: e for e in c_left["edges"]}
    right_edges = {e["id"]: e for e in c_right["edges"]}
    for eid in sorted(set(left_edges) | set(right_edges)):
        if eid not in left_edges:
            diffs.append(f"edge added: {eid}")
        elif eid not in right_edges:
            diffs.append(f"edge removed: {eid}")
        elif left_edges[eid] != right_edges[eid]:
            diffs.append(f"edge changed: {eid}")

    return diffs


def _node_to_openai_message(node: dict[str, Any]) -> dict[str, Any]:
    msg: dict[str, Any] = {"role": node["role"]}
    if "tool_call_id" in node and node["tool_call_id"] is not None:
        msg["tool_call_id"] = node["tool_call_id"]
    if "tool_calls" in node and node["tool_calls"] is not None:
        msg["tool_calls"] = node["tool_calls"]
    if "text" in node and node["text"] is not None:
        msg["content"] = node["text"]
    if "weight" in node and node["weight"] is not None:
        msg["weight"] = node["weight"]
    return msg


def expand_dialogue_paths(graph: dict[str, Any]) -> list[list[str]]:
    """Expand all ordered root-to-leaf paths along 'next' edges (ignoring lateral edges)."""
    next_edges_by_src: dict[str, list[dict[str, Any]]] = {}
    for edge in graph.get("edges", []):
        if edge.get("kind") == "next":
            next_edges_by_src.setdefault(edge["source"], []).append(edge)
    for edge_list in next_edges_by_src.values():
        edge_list.sort(key=lambda e: (int(e["order"]), str(e["id"])))

    paths: list[list[str]] = []

    def dfs(curr: str, trail: list[str]) -> None:
        outgoing = next_edges_by_src.get(curr, [])
        if not outgoing:
            paths.append(list(trail))
            return
        for edge in outgoing:
            nxt = edge["target"]
            trail.append(nxt)
            dfs(nxt, trail)
            trail.pop()

    for root_id in graph.get("roots", []):
        dfs(root_id, [root_id])
    return paths


def export_dialogue_exchange_package(
    samples: list[tuple[str, dict[str, Any], dict[str, Any]]],
) -> dict[str, Any]:
    """Build full cedar-exchange-v1 package: samples.jsonl, conversations.jsonl, and manifest.json.

    Each tuple in samples is (sample_key, input_payload, graph_dict).
    """
    sample_lines: list[str] = []
    conv_lines: list[str] = []
    manifest_paths: list[dict[str, Any]] = []

    for sample_key, input_payload, graph in samples:
        sample_record = {
            "sample_key": sample_key,
            "template_id": graph.get("template_id", "builtin.dialogue"),
            "template_version": str(graph.get("template_version", "1")),
            "input": input_payload,
            "annotation": {"graph": graph},
        }
        sample_lines.append(json.dumps(sample_record, separators=(",", ":"), ensure_ascii=False))

        node_map = {n["id"]: n for n in graph.get("nodes", [])}
        for node_ids in expand_dialogue_paths(graph):
            conv_record: dict[str, Any] = {
                "messages": [_node_to_openai_message(node_map[nid]) for nid in node_ids],
            }
            if "tools" in graph and graph["tools"] is not None:
                conv_record["tools"] = graph["tools"]
            if "parallel_tool_calls" in graph and graph["parallel_tool_calls"] is not None:
                conv_record["parallel_tool_calls"] = graph["parallel_tool_calls"]
            conv_lines.append(json.dumps(conv_record, separators=(",", ":"), ensure_ascii=False))
            manifest_paths.append(
                {
                    "line": len(conv_lines),
                    "sample_key": sample_key,
                    "node_ids": node_ids,
                }
            )

    samples_jsonl = "\n".join(sample_lines) + ("\n" if sample_lines else "")
    conversations_jsonl = "\n".join(conv_lines) + ("\n" if conv_lines else "")
    manifest = {
        "format": EXCHANGE_PACKAGE_FORMAT,
        "files": {
            "samples.jsonl": hashlib.sha256(samples_jsonl.encode("utf-8")).hexdigest(),
            "conversations.jsonl": hashlib.sha256(conversations_jsonl.encode("utf-8")).hexdigest(),
        },
        "paths": manifest_paths,
        "assets": [],
    }
    return {
        "manifest": manifest,
        "samples_jsonl": samples_jsonl,
        "conversations_jsonl": conversations_jsonl,
    }


def parse_openai_jsonl_to_dialogue_graphs(conversations_jsonl: str) -> list[tuple[str, dict[str, Any]]]:
    """Convert standard OpenAI conversations.jsonl into linear Dialogue graph snapshots."""
    results: list[tuple[str, dict[str, Any]]] = []
    for line_no, raw in enumerate(conversations_jsonl.splitlines(), start=1):
        stripped = raw.strip()
        if not stripped:
            continue
        record = json.loads(stripped)
        messages = record.get("messages", [])
        nodes: list[dict[str, Any]] = []
        edges: list[dict[str, Any]] = []
        for idx, msg in enumerate(messages):
            nid = f"m{idx + 1}"
            ports: list[str] = []
            if idx > 0:
                ports.append("in")
            if idx < len(messages) - 1:
                ports.append("out")
            node: dict[str, Any] = {
                "id": nid,
                "role": msg["role"],
                "position": {"x": 0, "y": idx * 120},
                "ports": ports or ["out"],
            }
            if "content" in msg and msg["content"] is not None:
                node["text"] = msg["content"]
            if "tool_calls" in msg and msg["tool_calls"] is not None:
                node["tool_calls"] = msg["tool_calls"]
            if "tool_call_id" in msg and msg["tool_call_id"] is not None:
                node["tool_call_id"] = msg["tool_call_id"]
            if "weight" in msg and msg["weight"] is not None:
                node["weight"] = msg["weight"]
            nodes.append(node)
            if idx > 0:
                edges.append(
                    {
                        "id": f"e{idx}",
                        "source": f"m{idx}",
                        "source_port": "out",
                        "target": nid,
                        "target_port": "in",
                        "kind": "next",
                        "order": 0,
                    }
                )
        graph: dict[str, Any] = {
            "schema_version": SUPPORTED_DIALOGUE_SCHEMA_VERSION,
            "template_id": "builtin.dialogue",
            "template_version": "1",
            "roots": [nodes[0]["id"]] if nodes else [],
            "nodes": nodes,
            "edges": edges,
            "extensions": {},
        }
        if "tools" in record:
            graph["tools"] = record["tools"]
        if "parallel_tool_calls" in record:
            graph["parallel_tool_calls"] = record["parallel_tool_calls"]
        results.append((f"line-{line_no}", graph))
    return results
