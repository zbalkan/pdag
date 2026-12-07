"""REG03 structural and behavioural controls; no native matcher dependency."""
from itertools import product
import json
from pathlib import Path
import unittest

from pir_inventory import load, Unsupported
from pir_ir import Lowerer, candidates, fullmatch, Budget
from pir_registry import InterningLowerer, structure
from pir_ir_differential import matrix


class SharedDescriptorTests(unittest.TestCase):
    def test_shared_parser_distinct_bindings(self):
        definitions={"D":"[0-9]+","R":"%{D:a:int};%{D:b}"}
        op=InterningLowerer(definitions).rule("R")
        a,_,b=op.children
        self.assertIs(a.children[0],b.children[0])
        self.assertNotEqual(a.value,b.value)
        self.assertEqual(fullmatch(op,b"12;3"),(
            ((0,"a","int"),0,2),((1,"b","string"),3,4)))
        self.assertIsNone(fullmatch(op,b"12;x"))
        self.assertEqual(fullmatch(op,b"4;5"),(
            ((0,"a","int"),0,1),((1,"b","string"),2,3)))

    def test_equal_predicates_distinct_order_and_scope(self):
        definitions={"D":".","R":r"[0-9]+[0123456789]+[0-9]+?%{D}(?-m:%{D})%{D}"}
        op=InterningLowerer(definitions).rule("R")
        a,b,lazy,dot,restricted,dot2=op.children
        self.assertIs(a,b)
        self.assertIsNot(a,lazy)
        self.assertIs(dot,dot2)
        self.assertIsNot(dot,restricted)
        self.assertEqual(fullmatch(restricted,b"a"),())
        self.assertIsNone(fullmatch(restricted,b"\n"))
        self.assertEqual(fullmatch(dot,b"\n"),())

    def test_shared_diamond(self):
        definitions={"A":"[0-9]","B":"%{A}%{A}","C":"%{B}%{B}",
                     "D":"%{C}%{C}"}
        ordinary=Lowerer(definitions).rule("D")
        lowerer=InterningLowerer(definitions)
        shared=lowerer.rule("D")
        self.assertEqual(ordinary,shared)
        self.assertIs(shared.children[0],shared.children[1])
        self.assertEqual(structure(ordinary),(23,23))
        self.assertEqual(structure(shared),(23,5))
        self.assertEqual(set(lowerer._trees),set(definitions))
        self.assertEqual(fullmatch(shared,b"12345678"),())
        self.assertIsNone(fullmatch(shared,b"1234567x"))

    def test_capture_occurrences_in_reusable_complex(self):
        defs={"C":"(?<x>a|ab)","R":"%{C}c%{C}"}
        shared=InterningLowerer(defs).rule("R")
        baseline=Lowerer(defs).rule("R")
        for size in range(7):
            for chars in product(b"abc",repeat=size):
                subject=bytes(chars)
                self.assertEqual(list(candidates(shared,subject,0,Budget())),
                                 list(candidates(baseline,subject,0,Budget())))
        self.assertEqual(fullmatch(shared,b"abcab"),(
            ((0,"x","string"),0,2),((1,"x","string"),3,5)))

    def test_cached_capture_free_reference_options_and_budget(self):
        defs={"D":".","C":"(?<x>a)","A":"%{D}%{D}","R":"%{A}(?-m:%{D})%{C}%{C}"}
        reference=Lowerer(defs)
        lowerer=InterningLowerer(defs)
        baseline=reference.rule("R")
        op=lowerer.rule("R")
        self.assertEqual(op,baseline)
        self.assertEqual(lowerer.remaining,reference.remaining)
        self.assertEqual(lowerer.serial,2)
        self.assertGreater(lowerer.cache_hits,0)
        self.assertIn(("D",True),lowerer._compiled_base)
        self.assertIn(("D",False),lowerer._compiled_base)
        self.assertNotIn(("C",True),lowerer._compiled_base)
        self.assertEqual(fullmatch(op,b"\n\naaa"),fullmatch(baseline,b"\n\naaa"))
        lowerer.remaining=0
        with self.assertRaises(Unsupported):
            lowerer.rule("A")

    def test_cached_reference_still_checks_depth(self):
        defs={"D64":"a"}
        defs.update({f"D{i}":f"%{{D{i+1}}}" for i in range(64)})
        lowerer=InterningLowerer(defs)
        lowerer.rule("D1")  # 64 definitions, including D64
        with self.assertRaises(Unsupported):
            lowerer.rule("D0")  # 65 definitions even if D1 is cached

    def test_cached_combined_depth_limit(self):
        defs={"R":"(?:"*40+"%{D}"+")"*40,
              "D":"(?:"*40+"a"+")"*40,"A":"a"}
        lowerer=InterningLowerer(defs)
        lowerer.rule("D")
        self.assertIn(("D",True),lowerer._compiled_base)
        with self.assertRaisesRegex(Unsupported,"combined lowering depth"):
            lowerer.rule("R")
        self.assertEqual(lowerer.active,[])
        self.assertEqual(lowerer._lower_depth,0)
        self.assertEqual(fullmatch(lowerer.rule("A"),b"a"),())

    def test_commit_wrapper_interns_generated_child(self):
        lowerer=InterningLowerer({"R":"a++a++"})
        root=lowerer.rule("R")
        self.assertIs(root.children[0],root.children[1])
        commit=root.children[0]
        self.assertEqual(commit.kind,"commit")
        self.assertEqual(commit.children[0].kind,"scan")
        self.assertTrue(any(op is commit.children[0] for op in lowerer.pool.freeze()))
        self.assertIsNone(fullmatch(root,b"aaa"))

    def test_reject_invalid_reference(self):
        for defs in ({"R":"%{R}"},{"R":"%{MISSING}"},{"R":"(?i)a"}):
            with self.subTest(defs=defs), self.assertRaises(Unsupported):
                InterningLowerer(defs).rule("R")

    def test_differential(self):
        sources,subjects=matrix()
        for source in sources:
            defs={"R":source}
            ordinary=Lowerer(defs).rule("R")
            shared=InterningLowerer(defs).rule("R")
            for subject in subjects:
                self.assertEqual(fullmatch(shared,subject),fullmatch(ordinary,subject),
                                 (source,subject))


def coverage():
    defs,_=load(Path(__file__).resolve().parents[1]/"patterns")
    logical=owned=shared=pool=qualified=0
    per_role={"base":{"lowered":0,"owned":0,"shared":0},
              "complex":{"lowered":0,"owned":0,"shared":0}}
    from pir_inventory import inventory
    rows=inventory(Path(__file__).resolve().parents[1]/"patterns")["rows"]
    for name in sorted(defs):
        try:
            baseline=Lowerer(defs).rule(name)
        except Unsupported:
            try:
                InterningLowerer(defs).rule(name)
            except Unsupported:
                continue
            raise AssertionError(("unsupported definition accepted",name))
        lowerer=InterningLowerer(defs)
        compiled=lowerer.rule(name)
        if compiled!=baseline:
            raise AssertionError(("structure changed",name))
        a,b=structure(baseline)
        c,d=structure(compiled)
        if a!=c or d>b:
            raise AssertionError(("invalid sharing",name,a,b,c,d))
        logical+=a
        owned+=b
        shared+=d
        pool+=len(lowerer.pool.freeze())
        qualified+=1
        role="complex" if set(rows[name]["transitive"]) & {"named_capture","reference_capture"} else "base"
        per_role[role]["lowered"]+=1
        per_role[role]["owned"]+=b
        per_role[role]["shared"]+=d
    print("PIR_REGISTRY "+json.dumps({"definitions":len(defs),"lowered":qualified,
          "logical_operations":logical,"owned_objects":owned,"shared_objects":shared,
          "pool_entries_including_unreachable":pool,"roles":per_role},sort_keys=True),flush=True)


if __name__=="__main__":
    coverage()
