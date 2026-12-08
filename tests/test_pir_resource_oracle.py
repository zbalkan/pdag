import json
import unittest

from pir_resource_oracle import compare_events, requests_for_cases


class ResourceOracleTests(unittest.TestCase):
    def test_outcome_accounting(self):
        requests = [{"name":"R", "subjects":["a"]} for _ in range(3)]
        expected = {0:{"status":"rejected","spans":None},
                    1:{"status":"resource","error":"IR work limit"},
                    2:{"status":"rejected","spans":None}}
        events = [{"probe_id":i,"gem":"0.11.5","jruby":"10.0.5.0",
                   "native_compiled":True,"results":[None]} for i in range(3)]
        events[2]["native_error"] = "reference error"
        report = compare_events(requests,expected,"\n".join(map(json.dumps,events)))
        self.assertEqual([r["agreement"] for r in report],[True,None,None])
        events[0]["results"] = [[0,1]]
        self.assertFalse(compare_events(requests,expected,"\n".join(map(json.dumps,events)))[0]["agreement"])
        with self.assertRaises(AssertionError):
            compare_events(requests,expected,json.dumps(events[0]))

    def test_transitive_dependencies_and_spans(self):
        definitions = {"R":"%{D:x}b","D":"%{A}","A":"a"}
        rows = {n:{"references":r} for n,r in {"R":["D"],"D":["A"],"A":[]}.items()}
        requests, expected = requests_for_cases(definitions,rows,[("R",b"ab")])
        self.assertEqual(requests[0]["definitions"],[["A","a"],["D","%{A}"]])
        self.assertEqual(expected[0],{"status":"accepted","spans":[0,2,0,1]})
