import unittest

from pir_inventory import Parser, Unsupported, visit, inventory, contextual_reference_offsets
from pathlib import Path


class InventoryTests(unittest.TestCase):
    def nodes(self, source, kind):
        return [n for n in visit(Parser(source).parse()) if n.kind == kind]

    def test_reference_quantifier_and_capture(self):
        source = r"(?:%{WORD:[a][b]:int})?%{INT}"
        refs = self.nodes(source,"reference_capture")
        self.assertEqual(len(refs),1)
        self.assertEqual(refs[0].children[0].value,"[a][b]")
        self.assertEqual(refs[0].children[1].value,"int")
        self.assertEqual(self.nodes(source,"repeat_greedy")[0].value,"?")
        self.assertEqual(self.nodes(source,"reference")[0].value,"INT")

    def test_lexical_islands(self):
        source = r"[%{X}|](?#%{Y})\(%{Z}"
        self.assertEqual([x.value for x in self.nodes(source,"reference")],["Z"])
        self.assertFalse(self.nodes(source,"choice"))
        self.assertEqual(contextual_reference_offsets(source, Parser(source).parse()),
                         (source.index("%{X}"), source.index("%{Y}")))
        self.assertEqual(len(self.nodes(r"[[[:alnum:]]_]+","posix_class")),1)

    def test_dialect_tokens(self):
        self.assertEqual(self.nodes(r"\h{32}","character_property")[0].value,r"\h")
        self.assertEqual(self.nodes("(?m)a.b","options")[0].value,"m")
        self.assertEqual(len(self.nodes(r"(?<![0-9])(?>a+?)","atomic")),1)
        self.assertEqual(len(self.nodes(r"a++","repeat_possessive")),1)
        self.assertEqual(len(self.nodes(r"(?<[a][b]>a)","named_capture")),1)

    def test_unknown_and_malformed(self):
        for source in ("(?R)","(abc","[abc","a)","%{"):
            with self.subTest(source=source), self.assertRaises(Unsupported):
                Parser(source).parse()

    def test_inventory_complete_accounting(self):
        result = inventory(Path(__file__).resolve().parents[1]/"patterns")
        self.assertGreater(result["definitions"],300)
        self.assertEqual(result["parsed"]+len(result["unparsed"]),result["definitions"])
        self.assertIn("atomic",result["rows"]["NUMBER"]["transitive"])
        self.assertIn("options",result["rows"]["RAILS3"]["transitive"])
        self.assertIn("character_property",result["rows"]["RUUID"]["direct"])


if __name__ == "__main__":
    unittest.main()
