"""PIR07/08: narrow IR reference evaluator and lowering coverage."""
import json
from pathlib import Path
import unittest
from itertools import product

from pir_inventory import load, Unsupported
from pir_ir import Lowerer, fullmatch, candidates, Budget
from search_budget import NormalizationResourceError


def compile_one(source):
    return Lowerer({"R":source}).rule("R")


class IRTests(unittest.TestCase):
    def test_single_character_progress(self):
        for source in ('a', '[ab]', r'\d', '.', r'\x61'):
            with self.subTest(source=source):
                subject = b'1' if source == r'\d' else b'a'
                op = compile_one(source)
                self.assertEqual(list(candidates(op,subject,0,Budget())),[(1,())])
                self.assertEqual(list(candidates(op,b'!'+subject,1,Budget())),[(2,())])
                self.assertEqual(list(candidates(op,subject,1,Budget())),[])
                self.assertEqual(fullmatch(op,subject),())
                self.assertIsNone(fullmatch(op,subject+subject))

    def test_ascii_posix_and_class_backspace(self):
        for source, expected in (
            ("[[:alnum:]]", frozenset(b"0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz")),
            ("[[[:alnum:]]_%!$@:.,+~-]", frozenset(b"0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_%!$@:.,+~-")),
            (r"[\b]", frozenset((8,))),
            (r"[^\b]", frozenset(range(128))-{8}),
        ):
            op = compile_one(source)
            for n in range(128):
                self.assertEqual(fullmatch(op,bytes((n,))) is not None, n in expected, (source,n))
        op = compile_one(r"(/[[[:alnum:]]_%!$@:.,+~-]*)+")
        for text in (b"/",b"/var/log",b"/A_1-2"):
            self.assertEqual(fullmatch(op,text),())
        self.assertIsNone(fullmatch(op,b"/bad path"))
        for source in (r"\x{61}", "(?P<x>a)", "[[:alpha:]]"):
            with self.subTest(source=source), self.assertRaises(Unsupported):
                compile_one(source)

    def test_contextual_grok_references_rejected(self):
        from pir_registry import InterningLowerer
        for cls in (Lowerer, InterningLowerer):
            for source in ("[%{D}]", "[%{D:x}]", "(?#%{D})a",
                           r"\%{D}", r"[\%{D}]"):
                with self.subTest(lowerer=cls.__name__, source=source):
                    lowerer = cls({"D":"a","R":source,"S":"%{R}","A":"%{D}"})
                    for name in ("R", "S", "R"):
                        with self.assertRaisesRegex(Unsupported, "Grok reference in unsupported context"):
                            lowerer.rule(name)
                    self.assertEqual(lowerer.active, [])
                    self.assertEqual(fullmatch(lowerer.rule("A"), b"a"), ())

    def test_combined_depth_and_recovery(self):
        defs={"R":"(?:"*40+"%{D}"+")"*40,
              "D":"(?:"*40+"a"+")"*40,"A":"a"}
        lowerer=Lowerer(defs)
        with self.assertRaisesRegex(Unsupported,"combined lowering depth"):
            lowerer.rule("R")
        self.assertEqual(lowerer.active,[])
        self.assertEqual(lowerer._lower_depth,0)
        self.assertEqual(fullmatch(lowerer.rule("A"),b"a"),())

    def test_capture_sequence_rollback(self):
        op=compile_one("(?<x>a|ab)(?<y>b|c)")
        self.assertEqual(list(candidates(op,b"abc",0,Budget())),[
            (2,(((0,"x","string"),0,1),((1,"y","string"),1,2))),
            (3,(((0,"x","string"),0,2),((1,"y","string"),2,3)))])
        self.assertEqual(fullmatch(op,b"abc"),(
            ((0,"x","string"),0,2),((1,"y","string"),2,3)))

    def test_scanner_continuations(self):
        for source,text,expected in (
            (r"(?<x>[0-9]+)2",b"12",(0,1)),
            (r"(?<x>a+?)a+",b"aaa",(0,1)),
            (r"(?<x>a+)a",b"aaa",(0,2)),
            (r"(?<x>a|ab)c",b"abc",(0,2)),
            (r"(?<x>a*)b",b"b",(0,0)),
        ):
            with self.subTest(source=source):
                result=fullmatch(compile_one(source),text)
                self.assertEqual(result,(((0,"x","string"),*expected),))

    def test_ordered_candidates(self):
        for source,ends in (("a+",[3,2,1]),("a+?",[1,2,3]),("a{1,2}",[2,1])):
            self.assertEqual([end for end,_ in candidates(compile_one(source),b"aaa",0,Budget())],ends)
        self.assertEqual(list(candidates(compile_one("a{4,5}"),b"aaa",0,Budget())),[])

    def test_dialect_and_reference(self):
        self.assertEqual(fullmatch(compile_one(r"\h{32}"),b"f"*32),())
        self.assertIsNone(fullmatch(compile_one(r"\h{32}"),b" "*32))
        op=Lowerer({"D":"[0-9]+","R":"%{D:[a][b]:int};%{D:z}"}).rule("R")
        self.assertEqual(fullmatch(op,b"12;3"),(((0,"[a][b]","int"),0,2),((1,"z","string"),3,4)))

    def test_reject_unsupported(self):
        for source in ("(?i)a.b","(?x:a b)","a(?-m)b|c.d","(?<=a+)b","(?=(?<x>a))a","(?:a?)*","(?<x>a)+","a{2}?","a{1,2}+"):
            with self.subTest(source=source),self.assertRaises(Unsupported):
                compile_one(source)

    def test_logstash_multiline_scope(self):
        for source,subject,expected in (
            (".",b"\n",True),
            ("(?-m).",b"\n",False),
            ("(?-m:.)",b"\n",False),
            ("(?-m:.) .",b"a \n",True),
            ("(?-m:.(?m:.))",b"a\n",True),
            ("(?-m).(?m).",b"a\n",True),
            ("(?-m:.|a).",b"a\n",True),
            ("(?:(?-m).).",b"a\n",True),
        ):
            with self.subTest(source=source):
                self.assertEqual(fullmatch(compile_one(source),subject) is not None,expected)
        defs={"D":".","R":"(?-m:%{D})%{D}"}
        op=Lowerer(defs).rule("R")
        self.assertEqual(fullmatch(op,b"a\n"),())
        self.assertIsNone(fullmatch(op,b"\n\n"))
        defs={"D":"(?-m).","R":"%{D}%{D}"}
        self.assertEqual(fullmatch(Lowerer(defs).rule("R"),b"aa"),())
        self.assertIsNone(fullmatch(Lowerer(defs).rule("R"),b"a\n"))
        self.assertIsNone(fullmatch(Lowerer({"R":"."},multiline=False).rule("R"),b"\n"))

    def test_bounded_repetition_assertions_commitment(self):
        for source,text,expected in (
            ("(?:ab)*c",b"ababc",()),
            ("(?:a|ab)+c",b"abc",()),
            ("(?<x>a|ab)?c",b"abc",(((0,"x","string"),0,2),)),
            ("(?<x>a)?b",b"b",()),
            ("(?<x>a?)?",b"",(((0,"x","string"),0,0),)),
            (r"\A(?<x>\w+)\b\z",b"a1",(((0,"x","string"),0,2),)),
            ("a$\n^b",b"a\nb",()),
            (r"a\Z\n",b"a\n",()),
            (r"a\B",b"a",None),
            ("(?>a|ab)c",b"abc",None),
            ("a++a",b"aaa",None),
            ("a(?<=a)(?<x>b)",b"ab",(((0,"x","string"),1,2),)),
            ("a(?<!b)b",b"ab",()),
            ("a(?<!a)b",b"ab",None),
            ("(?<!a)b",b"b",()),
            ("(?<=a)b",b"b",None),
            ("(?=ab)a.",b"ab",()),
            ("(?!ab)a.",b"ac",()),
            ("(?!ab)a.",b"ab",None),
            ("(?:ab)*?c",b"ababc",()),
        ):
            with self.subTest(source=source,text=text):
                self.assertEqual(fullmatch(compile_one(source),text),expected)

    def test_runtime_recursion_is_resource_error(self):
        # Directly constructed IR can bypass the compiler depth bound.
        # Lower the host limit temporarily to make the probe bounded.
        import sys
        from pir_ir import Op
        op=Op("set",frozenset(b"a"))
        for _ in range(500):
            op=Op("choice",children=(op,))
        previous=sys.getrecursionlimit()
        try:
            sys.setrecursionlimit(300)
            with self.assertRaisesRegex(NormalizationResourceError,"IR recursion limit"):
                fullmatch(op,b"a")
        finally:
            sys.setrecursionlimit(previous)
        self.assertEqual(fullmatch(compile_one("a"),b"a"),())

    def test_bounds_and_recovery(self):
        op=compile_one("a+")
        with self.assertRaises(NormalizationResourceError):
            fullmatch(op,b"aaaa",Budget(2))
        self.assertEqual(fullmatch(op,b"aaaa"),())
        # Lazy scan must not consume the entire input before first candidate.
        self.assertEqual(next(candidates(compile_one("a*?"),b"a"*1000,0,Budget(3))),(0,()))

    def test_exhaustive_simple_language(self):
        op=compile_one(r"[ab]{1,3}c")
        for size in range(6):
            for chars in product(b"abc",repeat=size):
                text=bytes(chars)
                expected=2<=len(text)<=4 and text[-1:]==b"c" and all(c in b"ab" for c in text[:-1])
                self.assertEqual(fullmatch(op,text) is not None,expected)


def coverage():
    defs,locations=load(Path(__file__).resolve().parents[1]/"patterns")
    from pir_inventory import inventory
    rows=inventory(Path(__file__).resolve().parents[1]/"patterns")["rows"]
    roles={role:{"total":0,"lowered":0} for role in ("base","complex")}
    supported=[]
    deferred={}
    for name in sorted(defs):
        role="complex" if set(rows[name]["transitive"]) & {"named_capture","reference_capture"} else "base"
        roles[role]["total"]+=1
        try:
            Lowerer(defs).rule(name)
        except Unsupported as exc:
            deferred[name]={"reason":str(exc),"source":locations[name]}
        else:
            supported.append(name)
            roles[role]["lowered"]+=1
    print("PIR_LOWERING "+json.dumps({"definitions":len(defs),"supported":supported,
                                     "deferred":deferred,"roles":roles},sort_keys=True),flush=True)


if __name__=="__main__":
    suite=unittest.defaultTestLoader.loadTestsFromTestCase(IRTests)
    if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)
    coverage()
