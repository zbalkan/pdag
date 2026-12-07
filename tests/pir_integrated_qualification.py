"""REG09 bounded integrated qualification and comparative measurements.

Keep unsupported rules, dialect differences and policy differences visible.
Corpus-generated examples are synthetic; do not describe them as real logs.
"""
import gc
import json
from pathlib import Path
from statistics import median
from time import perf_counter_ns
import tracemalloc
import unittest

from pir_compiled import capture_bindings, compile_rules, independent
from pir_ir import Lowerer
from pir_inventory import Unsupported, inventory, load
from grok_rule_compiler import GrokRuleCompiler
from reference_normalizer import CompleteRule
from rule_loader import RuleLoader
from search_budget import NormalizationResourceError
from test_production_family import family_cases
from test_zeek_family import ENTRYPOINTS

ROOT=Path(__file__).resolve().parents[1]


def key(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True)


def emit(label, result):
    print("PIR_"+label+" "+json.dumps(result,sort_keys=True),flush=True)


def compile_supported(definitions, names):
    supported, unsupported = {}, {}
    for name in sorted(names):
        try:
            supported[name] = compile_rules(definitions, (name,))
        except Unsupported as exc:
            unsupported[name] = str(exc)
    return supported, unsupported


def witness(op, variant=0, limit=4096):
    """Produce bounded syntactic examples, not an acceptance oracle."""
    kind=op.kind
    if kind in ("assert","look"):
        return b""
    if kind in ("set","scan"):
        mask=op.value if kind=="set" else op.value[0]
        lo,hi=(1,1) if kind=="set" else op.value[1:3]
        count=lo+variant if hi is None else min(hi,lo+variant)
        if count>limit:
            return None
        if not count:
            return b""
        chars=sorted(c for c in mask if 33<=c<=126) or sorted(mask)
        return bytes((chars[variant%len(chars)],))*count if chars else None
    if kind in ("capture","commit"):
        return witness(op.children[0],variant,limit)
    if kind=="choice":
        return witness(op.children[variant%len(op.children)],variant,limit)
    if kind=="repeat":
        lo,hi,_=op.value
        count=lo+variant if hi is None else min(hi,lo+variant)
        if count>limit:
            return None
        if not count:
            return b""
        child=witness(op.children[0],variant,limit)
        return child*count if child is not None and len(child)*count<=limit else None
    if kind=="sequence":
        parts=[]
        for child in op.children:
            value=witness(child,variant,limit)
            if value is None:
                return None
            limit-=len(value)
            parts.append(value)
        return b"".join(parts)
    raise AssertionError(kind)


def check_cases(definitions, names, cases, *, fixture=False):
    supported, unsupported=compile_supported(definitions,names)
    if not supported:
        return {"rules":len(names),"supported":[],"unsupported":unsupported,
                "cases":len(cases),"checked":0,"matched":0}
    graph=compile_rules(definitions,supported)
    local=compile_rules(definitions,supported,local=True)
    reverse=compile_rules(definitions,reversed(tuple(supported)),local=True)
    if local.nodes!=reverse.nodes:
        raise AssertionError("Entry-point load order changed graph")
    reference={n:Lowerer(definitions).rule(n) for n in supported}
    checked=matched=ambiguous=policy_differences=fixture_checks=0
    skipped=[]
    resource_failures=[]
    for case in cases:
        subject=case["subject"]
        if not subject.isascii():
            skipped.append(case["id"])
            continue
        text=subject.encode("ascii")
        try:
            expected={}
            for name,root in reference.items():
                value=independent(root,text)
                actual=supported[name].normalize(text)
                target=None if value is None else (name,value)
                if key(actual)!=key(target):
                    raise AssertionError((case["id"],name,actual,target))
                if value is not None:
                    expected[name]=value
            a,b=graph.normalize(text),local.normalize(text)
            for actual in (a,b):
                if actual is None:
                    if expected:
                        raise AssertionError((case["id"],"lost eligible rule",expected))
                elif actual[0] not in expected or key(actual[1])!=key(expected[actual[0]]):
                    raise AssertionError((case["id"],"changed selected record",actual,expected))
            if key(local.normalize(text,specialize=True))!=key(b):
                raise AssertionError((case["id"],"specialized result changed"))
            if key(reverse.normalize(text))!=key(b):
                raise AssertionError((case["id"],"order changed"))
        except NormalizationResourceError as exc:
            if fixture:
                raise
            resource_failures.append({"case":case["id"],"error":str(exc)})
            continue
        checked+=1
        matched+=bool(expected)
        ambiguous+=len(expected)>1
        policy_differences+=key(a)!=key(b)
        if fixture:
            eligible=set(case["eligible_rules"]) & supported.keys()
            if set(expected)!=eligible:
                raise AssertionError((case["id"],"fixture eligibility",set(expected),eligible))
            winner=case["expected_rule"]
            # The existing fixture specifies its winner under a different
            # ranking policy. Compare exact record when that rule is
            # supported, and the winner when no other eligible rule exists.
            if winner in supported:
                if key(expected[winner])!=key(case["expected_record"]):
                    raise AssertionError((case["id"],"fixture record",expected[winner]))
                if len(eligible)==1 and (a is None or a[0]!=winner):
                    raise AssertionError((case["id"],"fixture unique winner",a,winner))
                fixture_checks+=1
            elif not eligible and a is not None:
                raise AssertionError((case["id"],"unexpected supported match",a))
    return {"rules":len(names),"supported":sorted(supported),"unsupported":unsupported,
            "cases":len(cases),"checked":checked,"skipped_non_ascii":skipped,
            "resource_failures":resource_failures,
            "matched":matched,"ambiguous":ambiguous,"policy_differences":policy_differences,
            "fixture_record_checks":fixture_checks,"nodes":len(graph.nodes),
            "edges":sum(len(n.edges) for n in graph.nodes),
            "unique_edge_descriptors":len({id(e.motif) for n in graph.nodes for e in n.edges}),
            "specialized_edges":len(local.eligible),"local_pairs":local.local_pairs,
            "local_constraints":local.local_constraints}


def canonical():
    grammar=json.loads((ROOT/"tests/fixtures/canonical_pdag/normalization-grammar.json").read_text(encoding="utf-8"))
    results=[]
    for group in grammar["groups"]:
        defs=grammar["common_definitions"]|group["definitions"]|group["rules"]
        results.append({"group":group["id"],**check_cases(defs,tuple(group["rules"]),
                                                        group["cases"],fixture=True)})
    emit("CANONICAL_INTEGRATED",results)
    return results


def dependency_blockers(rows, unsupported, entrypoints):
    """Rank observed blockers by structural reach, not causal sufficiency."""
    blocked = set(unsupported)
    closures = {}
    for name in sorted(rows):
        reached = set()
        pending = list(rows[name]["references"])
        while pending:
            dep = pending.pop()
            if dep in reached:
                continue
            reached.add(dep)
            pending.extend(rows[dep]["references"])
        closures[name] = reached
    frontier = {name for name in blocked if not (closures[name] & blocked)}
    candidates = []
    for name in sorted(frontier):
        affected = sorted(n for n in blocked if n == name or name in closures[n])
        families = sorted(n for n in entrypoints if n in affected)
        candidates.append({"definition": name, "diagnostic": unsupported[name],
                           "source": rows[name]["source"], "affected": affected,
                           "entrypoints": families})
    candidates.sort(key=lambda x: (-len(x["entrypoints"]), -len(x["affected"]),
                                   x["definition"]))
    return {"unsupported": len(blocked),
            "diagnostic_counts": {reason: sum(v == reason for v in unsupported.values())
                                  for reason in sorted(set(unsupported.values()))},
            "frontier": candidates,
            "unparsed": sorted(n for n, row in rows.items() if not row["parsed"])}


def native_family(definitions, cases):
    """Compare extraction-valid records per entrypoint, not rule policy."""
    loader = RuleLoader(str(ROOT / "patterns"), False)
    base, complex_ = loader.load()
    if loader.errors:
        raise AssertionError(loader.errors)
    compiler = GrokRuleCompiler(base, complex_)
    supported, unsupported = compile_supported(definitions, ENTRYPOINTS)
    rows = {}
    mismatches = []
    exhausted = []
    skipped = [c["id"] for c in cases if not c["subject"].isascii()]
    for name in sorted(supported):
        compiled = compiler.compile_rule(name, jit=False)
        oracle = CompleteRule(compiled.source, compiled.captures, jit=False)
        row = {"compared": 0, "native_matches": 0, "procedural_matches": 0,
               "mismatches": 0, "resource_limited": 0}
        for case in cases:
            subject = case["subject"]
            if not subject.isascii():
                continue
            expected = oracle.first_valid_record(subject)
            try:
                actual = supported[name].normalize(subject.encode("ascii"))
            except NormalizationResourceError as exc:
                row["resource_limited"] += 1
                exhausted.append({"rule": name, "case": case["id"],
                                  "error": str(exc), "native_matched": expected is not None})
                continue
            target = None if expected is None else (name, expected)
            row["compared"] += 1
            row["native_matches"] += expected is not None
            row["procedural_matches"] += actual is not None
            if key(actual) != key(target):
                row["mismatches"] += 1
                mismatches.append({"rule": name, "case": case["id"],
                                   "native": target, "procedural": actual})
        rows[name] = row
    result = {"rules": rows, "unsupported": unsupported,
              "cases": len(cases), "skipped_non_ascii": skipped,
              "mismatches": mismatches, "resource_failures": exhausted}
    # This is an exploratory differential; report all incompatibilities.
    # Neither a completed workflow nor an empty comparison qualifies a rule.
    emit("FAMILY_NATIVE", result)
    return result


def family():
    defs,_=load(ROOT/"patterns")
    cases=[{"id":f"{n}:{i}:{label}","subject":subject}
           for i,(n,label,subject) in enumerate(family_cases())]
    result=check_cases(defs,ENTRYPOINTS,cases)
    emit("FAMILY_INTEGRATED",result)
    native_family(defs, cases)
    return result


def census():
    defs,_=load(ROOT/"patterns")
    supported,unsupported=compile_supported(defs,defs)
    comparisons=accepted=0
    resource_failures=[]
    for name,compiled in supported.items():
        root=Lowerer(defs).rule(name)
        samples={b"",b"!",b"123",b"\n"}
        for variant in range(3):
            text=witness(root,variant)
            if text is not None:
                samples.update((text,text+b"!"))
        for text in sorted(samples):
            try:
                value=independent(root,text)
                expected=None if value is None else (name,value)
                actual=compiled.normalize(text)
                if key(actual)!=key(expected) or key(compiled.normalize(text,specialize=True))!=key(actual):
                    raise AssertionError((name,text,actual,expected))
            except NormalizationResourceError as exc:
                resource_failures.append({"rule":name,"subject_hex":text.hex(),"error":str(exc)})
                continue
            comparisons+=1
            accepted+=actual is not None
    emit("CORPUS_INTEGRATED",{"definitions":len(defs),"supported":len(supported),
          "unsupported":unsupported,"synthetic_comparisons":comparisons,
          "synthetic_accepts":accepted,"resource_failures":resource_failures})
    emit("DEPENDENCY_BLOCKERS", dependency_blockers(
        inventory(ROOT/"patterns")["rows"], unsupported, ENTRYPOINTS))
    return supported,unsupported


def benchmark():
    # Selector-disjoint synthetic formats permit a fair whole-rule
    # sequential control without changing the graph precedence contract.
    for count in (8,128,512):
        defs={"D":"[0-9]+","W":"[^ ;]+"}
        names=tuple(f"R{i:04d}" for i in range(count))
        for i,name in enumerate(names):
            defs[name]=f"event {i:04d} "+r"%{D:port:int};%{W:user};%{D:id:int}"
        subjects=tuple(f"event {i:04d} {s}".encode("ascii")
                       for i in (0,count//2,count-1)
                       for s in ("42;alice;7","42;alice;bad"))+(b"event 9999 1;bob;2",)
        start=perf_counter_ns()
        refs={name:Lowerer(defs).rule(name) for name in names}
        ref_bindings={name:capture_bindings(root) for name,root in refs.items()}
        reference_build=(perf_counter_ns()-start)/1000
        start=perf_counter_ns()
        graph=compile_rules(defs,names)
        graph_build=(perf_counter_ns()-start)/1000
        def sequential(text):
            for name,root in refs.items():
                value=independent(root,text,ref_bindings[name])
                if value is not None:
                    return name,value
            return None
        runs={"independent_ir":sequential,"graph":graph.normalize,
              "specialized":lambda text:graph.normalize(text,specialize=True)}
        for text in subjects:
            expected=sequential(text)
            for run in runs.values():
                if key(run(text))!=key(expected):
                    raise AssertionError((count,text,run(text),expected))
        gc.collect()
        tracemalloc.start()
        try:
            measured=compile_rules(defs,names)
            retained,peak=tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        samples={name:[] for name in runs}
        for round_ in range(5):
            order=list(runs)
            order=order[round_%len(order):]+order[:round_%len(order)]
            for name in order:
                start=perf_counter_ns()
                for text in subjects:
                    runs[name](text)
                samples[name].append((perf_counter_ns()-start)/1000/len(subjects))
        emit("INTEGRATED_BENCH",{"rules":count,"subjects":len(subjects),
             "nodes":len(graph.nodes),"edges":sum(len(n.edges) for n in graph.nodes),
             "unique_edge_descriptors":len({id(e.motif) for n in graph.nodes for e in n.edges}),
             "specialized_edges":len(graph.eligible),"cached_base_variants":graph.cached_base_variants,
             "base_cache_hits":graph.base_cache_hits,"graph_retained_bytes":retained,
             "graph_peak_bytes":peak,"graph_build_us":graph_build,
             "reference_build_us":reference_build,
             "median_us":{n:median(v) for n,v in samples.items()},"samples_us":samples})
        del measured


class IntegratedQualificationTests(unittest.TestCase):
    def test_unexpected_compile_error_propagates(self):
        from unittest.mock import patch
        with patch(__name__+".compile_rules",side_effect=ValueError("compiler defect")):
            with self.assertRaisesRegex(ValueError,"compiler defect"):
                compile_supported({"R":"a"},("R",))
        supported,unsupported=compile_supported({"R":"%{D:bad field}","D":"a"},("R",))
        self.assertFalse(supported)
        self.assertIn("unsupported extraction field",unsupported["R"])

    def test_dependency_blockers(self):
        rows = {name: {"references": refs, "source": name, "parsed": True}
                for name, refs in {"A": [], "B": ["A"], "C": ["B"],
                                   "D": [], "E": ["D"]}.items()}
        result = dependency_blockers(rows, {"A": "a", "B": "a", "C": "a",
                                            "D": "d", "E": "e"}, ("C",))
        self.assertEqual([x["definition"] for x in result["frontier"]], ["A", "D"])
        self.assertEqual(result["frontier"][0]["affected"], ["A", "B", "C"])
        self.assertEqual(result["frontier"][0]["entrypoints"], ["C"])
        self.assertEqual(result["diagnostic_counts"], {"a": 3, "d": 1, "e": 1})

    def test_canonical(self):
        results=canonical()
        self.assertGreater(sum(x["fixture_record_checks"] for x in results if "fixture_record_checks" in x),0)
        self.assertGreater(sum(x["checked"] for x in results),0)


if __name__=="__main__":
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(IntegratedQualificationTests)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)
    family()
    census()
    benchmark()
