"""Design Knowledge Graph: components, nets and blocks (pins are edge attributes). Persisted per version."""
import networkx as nx
from sqlalchemy import delete, select

from app.core.models import GraphEdge, GraphNode

GROUND = {"GND"}


def build(components, pins, nets, blocks):
    """components [{ref,...}], pins [{ref,pin,name,net}], nets [{name, is_rail}], blocks [{key, refs, interfaces}]."""
    g = nx.Graph()
    for b in blocks:
        g.add_node(f"block:{b['key']}", kind="block")
    for c in components:
        g.add_node(f"comp:{c['ref']}", kind="comp")
        if c.get("block_key"):
            g.add_edge(f"comp:{c['ref']}", f"block:{c['block_key']}", kind="in")
    for n in nets:
        g.add_node(f"net:{n['name']}", kind="net", rail=n["is_rail"])
    for p in pins:
        u, v = f"comp:{p['ref']}", f"net:{p['net']}"
        if g.has_edge(u, v):
            g.edges[u, v]["pins"].append(p["pin"])
        else:
            g.add_edge(u, v, kind="on", pins=[p["pin"]])
    for b in blocks:
        for other, ns in b["interfaces"].items():
            g.add_edge(f"block:{b['key']}", f"block:{other}", kind="iface", nets=ns)
    return g


def persist(s, version_id, g):
    s.execute(delete(GraphEdge).where(GraphEdge.version_id == version_id))
    s.execute(delete(GraphNode).where(GraphNode.version_id == version_id))
    s.add_all(GraphNode(version_id=version_id, key=k, kind=a["kind"], attrs={x: y for x, y in a.items() if x != "kind"})
              for k, a in g.nodes(data=True))
    s.add_all(GraphEdge(version_id=version_id, src=u, dst=v, kind=a["kind"])
              for u, v, a in g.edges(data=True))
    # edge attributes (pins, iface nets) are rebuilt from pin/block rows on load; edges keep kind only
    s.flush()


def load(s, version_id, pins, blocks):
    g = nx.Graph()
    for n in s.scalars(select(GraphNode).where(GraphNode.version_id == version_id)):
        g.add_node(n.key, kind=n.kind, **n.attrs)
    for e in s.scalars(select(GraphEdge).where(GraphEdge.version_id == version_id)):
        g.add_edge(e.src, e.dst, kind=e.kind)
    for p in pins:
        e = g.edges.get((f"comp:{p['ref']}", f"net:{p['net']}"))
        if e is not None:
            e.setdefault("pins", []).append(p["pin"])
    for b in blocks:
        for other, ns in b["interfaces"].items():
            g.edges[f"block:{b['key']}", f"block:{other}"]["nets"] = ns
    return g


def trace(g, a, b, via_rails=False):
    """Shortest comp/net path between two refdes or nets. Skips GND and (unless via_rails) power rails."""
    def node(x):
        return x if x.startswith(("comp:", "net:")) else (f"comp:{x}" if f"comp:{x}" in g else f"net:{x}")

    src, dst = node(a), node(b)
    for n in (src, dst):
        if n not in g:
            raise KeyError(n.split(":", 1)[1])
    keep = {src, dst}

    def ok(n):
        if n in keep:
            return True
        a = g.nodes[n]
        if a["kind"] == "block":
            return False
        if a["kind"] == "net" and (n[4:] in GROUND or (a.get("rail") and not via_rails)):
            return False
        return True

    sub = nx.subgraph_view(g, filter_node=ok)
    return nx.shortest_path(sub, src, dst)
