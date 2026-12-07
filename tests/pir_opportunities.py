"""PIR08: estimate marginal structural coverage without implementing features.

Report all transitive blockers rather than only the first lowering error.
The model is deliberately conservative, does not claim semantic support,
and separates grouped repetition from simple scanner repetition.
"""
from collections import Counter
from graphlib import TopologicalSorter
from itertools import combinations
import json
from pathlib import Path

from pir_inventory import load, Parser, Unsupported
from pir_ir import character


def inspect(node, blockers, deps):
    kind=node.kind
    if kind in ("reference","reference_capture"):
        deps.add(node.value)
        return
    if kind in ("repeat_greedy","repeat_lazy","repeat_possessive"):
        child=node.children[0]
        if kind=="repeat_possessive":
            blockers.add("commitment")
        if child.kind not in ("literal","escaped_literal","character_class",
                              "character_property","control_escape","hex_escape","dot"):
            blockers.add("compound_repeat")
        inspect(child,blockers,deps)
        return
    if kind in ("literal","escaped_literal","character_class","character_property",
                "control_escape","hex_escape","dot"):
        try:
            character(node)
        except Unsupported as exc:
            reason=str(exc)
            blockers.add("character_semantics:"+reason)
        return
    if kind=="assertion":
        blockers.add("assertion")
    elif kind in ("lookahead","negative_lookahead","lookbehind","negative_lookbehind"):
        blockers.add("lookaround")
    elif kind=="atomic":
        blockers.add("commitment")
    elif kind in ("options","scoped_options"):
        if node.value not in ("m","-m") or kind=="options":
            # Unscoped options are conservatively counted as a blocker in
            # this structural estimate; executable coverage is authoritative.
            blockers.add("options")
    elif kind not in ("sequence","choice","group","unnamed_capture","named_capture","comment"):
        blockers.add("other:"+kind)
    for child in node.children:
        inspect(child,blockers,deps)


def run():
    defs,_=load(Path(__file__).resolve().parents[1]/"patterns")
    direct,deps={},{}
    for name,source in defs.items():
        blockers,refs=set(),set()
        try:
            inspect(Parser(source).parse(),blockers,refs)
        except Unsupported:
            blockers.add("unparsed")
        direct[name],deps[name]=blockers,refs
    if any(ref-defs.keys() for ref in deps.values()):
        raise ValueError("Unresolved references")
    all_blockers={}
    for name in TopologicalSorter(deps).static_order():
        all_blockers[name]=direct[name].union(*(all_blockers[d] for d in deps[name]))
    base=sum(not b for b in all_blockers.values())
    features=sorted(set().union(*all_blockers.values()))
    opportunities=[]
    for size in (1,2,3):
        for chosen in combinations(features,size):
            covered=sum(b<=set(chosen) for b in all_blockers.values())
            opportunities.append({"features":chosen,"candidate_definitions":covered,
                                  "increment":covered-base})
    print("PIR_OPPORTUNITIES "+json.dumps({"definitions":len(defs),
          "model":"legacy_narrow_fragment","structural_base":base,"blockers":dict(Counter(x for b in all_blockers.values() for x in b)),
          "single":sorted((o for o in opportunities if len(o["features"])==1),
                          key=lambda o:-o["increment"]),
          "top_pairs":sorted((o for o in opportunities if len(o["features"])==2),
                             key=lambda o:-o["increment"])[:10],
          "top_triples":sorted((o for o in opportunities if len(o["features"])==3),
                               key=lambda o:-o["increment"])[:10]},sort_keys=True),flush=True)


if __name__=="__main__":
    run()
