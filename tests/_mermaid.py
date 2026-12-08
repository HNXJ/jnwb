"""Shared Mermaid block extraction and edge/label parser for documentation contract tests."""
from __future__ import annotations

import re

MERMAID_FENCE = re.compile(r"^```mermaid[ \t]*\n(.*?)^```[ \t]*$", re.M | re.S)
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_ARROWS = ("<-->", "-.->", "==>", "-->", "---", "--x", "--o")
_CLOSERS = {"[": "]", "(": ")", "{": "}"}
_SKIP = ("graph", "flowchart", "subgraph", "end", "%%", "classdef", "style", "click", "linkstyle", "direction")


def mermaid_blocks(text: str) -> list[str]:
    """Return every fenced ```mermaid``` block body in ``text``."""
    return MERMAID_FENCE.findall(text)


def tokenize_mermaid_line(line: str) -> list[tuple] | None:
    """Tokenize one Mermaid line into node/arrow/edge_label tokens, or ``None`` on parse failure."""
    tokens: list[tuple] = []
    i, n = 0, len(line)
    while i < n:
        if line[i].isspace():
            i += 1
            continue
        arrow = next((a for a in _ARROWS if line.startswith(a, i)), None)
        if arrow is not None:
            tokens.append(("arrow", arrow))
            i += len(arrow)
            continue
        if line[i] == "|":
            close = line.find("|", i + 1)
            if close < 0:
                return None
            tokens.append(("edge_label", line[i + 1 : close]))
            i = close + 1
            continue
        match = _IDENT.match(line, i)
        if match is None:
            return None
        node_id, i = match.group(0), match.end()
        label = None
        if i < n and line[i] in _CLOSERS:
            closer, depth, j = _CLOSERS[line[i]], 0, i
            while j < n:
                if line[j] in _CLOSERS and _CLOSERS[line[j]] == closer:
                    depth += 1
                elif line[j] == closer:
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            else:
                return None
            label, i = line[i + 1 : j], j + 1
        tokens.append(("node", node_id, label))
    return tokens


def parse_mermaid_edges(body: str) -> tuple[list[tuple[str, str]], dict[str, str], list[str], list[tuple[str, str, str | None]]]:
    """Parse one Mermaid block into ``(edges, labels, unparsed, labeled_edges)``.

    ``<-->`` yields both ``(a, b)`` and ``(b, a)``; ``labeled_edges`` carries ``(src, dst, label)``.
    """
    lines, unparsed = [], []
    for raw in body.splitlines():
        line = raw.strip()
        if not line or line.casefold().startswith(_SKIP):
            continue
        tokens = tokenize_mermaid_line(line)
        if tokens is None:
            unparsed.append(line)
            continue
        lines.append(tokens)

    labels: dict[str, str] = {}
    for tokens in lines:
        for tok in tokens:
            if tok[0] == "node":
                _, nid, lbl = tok
                if lbl is not None or nid not in labels:
                    labels[nid] = lbl if lbl is not None else nid

    edges: list[tuple[str, str]] = []
    labeled_edges: list[tuple[str, str, str | None]] = []
    for tokens in lines:
        idx = 0
        while idx < len(tokens) - 2:
            if tokens[idx][0] == "node" and tokens[idx + 1][0] == "arrow":
                arrow = tokens[idx + 1][1]
                edge_lbl = None
                nxt = idx + 2
                if nxt < len(tokens) and tokens[nxt][0] == "edge_label":
                    edge_lbl = tokens[nxt][1]
                    nxt += 1
                if nxt < len(tokens) and tokens[nxt][0] == "node":
                    src, dst = tokens[idx][1], tokens[nxt][1]
                    edges.append((src, dst))
                    labeled_edges.append((src, dst, edge_lbl))
                    if arrow == "<-->":
                        edges.append((dst, src))
                        labeled_edges.append((dst, src, edge_lbl))
                    idx = nxt
                    continue
            idx += 1
    return edges, labels, unparsed, labeled_edges
