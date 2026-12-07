"""REG02/09: released-gem source and bundled corpus dialect audit.

The generated supported-fragment matrix remains a strict differential gate.
This audit deliberately includes unqualified bundled syntax and lexical
probes: record native compile errors and mismatches, never count them as
qualified. Raw named spans, not Logstash event conversion or rule policy.
"""
import json
from pathlib import Path
import subprocess
import tempfile

from pir_inventory import load, inventory, Unsupported
from pir_ir import Lowerer
from pir_ir_differential import spans
from pir_integrated_qualification import witness
from search_budget import NormalizationResourceError
from pir_logstash_oracle import IMAGE

ROOT=Path(__file__).resolve().parents[1]
LEXICAL=(
    ("inline", "%{PIR_TMP=abc}", {}, ["abc","x"]),
    ("inline_named", "%{PIR_TMP:x=abc}", {}, ["abc","x"]),
    ("escaped_ref", r"\%{PIR_D}", {"PIR_D":"."}, ["%{PIR_D}","a","%a"]),
    ("class_ref", "[%{PIR_D}]", {"PIR_D":"a"}, ["a","D","(",")","%","{","}"]),
    ("class_capture_ref", "[%{PIR_D:x}]", {"PIR_D":"a"}, ["a","D","x",":"]),
    ("comment_ref", "(?#%{PIR_D})a", {"PIR_D":"b"}, ["a","ba","b"]),
    ("escaped_class_ref", r"[\%{PIR_D}]", {"PIR_D":"a"}, ["a","D","%"]),
    ("double_escape_ref", r"\\%{PIR_D}", {"PIR_D":"a"}, ["\\a","a","%"]),
    ("underscore", "%{PIR_A_B:x}", {"PIR_A_B":"a"}, ["a"]),
    ("hyphen", "%{PIR-A:x}", {"PIR-A":"a"}, ["a"]),
    ("native_python", "(?P<x>a)", {}, ["a"]),
    ("native_quoted", "(?'x'a)", {}, ["a"]),
    ("conversion_unknown", "%{PIR_D:x:unknown}", {"PIR_D":"."}, ["a"]),
    ("duplicate_fields", "%{PIR_D:x}%{PIR_D:x}", {"PIR_D":"."}, ["ab"]),
    ("repeated_capture", "(?<x>[ab])+", {}, ["ab","ba","aba"]),
    ("braced_question", "a{2}?", {}, ["","a","aa","aaa"]),
    ("braced_plus", "a{1,2}+", {}, ["","a","aa","aaa"]),
    ("class_backspace", r"[\b]", {}, ["\b","b"]),
    ("hex_braced", r"\x{61}", {}, ["a","x{61}"]),
    ("unicode_shorthand", r"(?<x>\w+)", {}, ["a","é","a\u0301"]),
    ("unicode_property", r"(?<x>\p{L}+)", {}, ["é","a","1"]),
    ("default_dot", r"(?<x>.)", {}, ["\n","a"]),
)

RUBY=r'''
require "grok-pure"
def filter(event)
  event.set("gem",Gem.loaded_specs.fetch("jls-grok").version.to_s)
  event.set("jruby",JRUBY_VERSION)
  if event.get("probe_id") == 0
    event.set("compile_source",Grok.instance_method(:compile).source_location)
    if Grok.const_defined?(:PATTERN_RE,false)
      value=Grok.const_get(:PATTERN_RE)
      event.set("reference_regexp",value.source) if value.is_a?(Regexp)
    end
  end
  begin
    grok=Grok.new
    event.get("definitions").each { |name,body| grok.add_pattern(name,body) }
    grok.compile("\\A(?:" + event.get("pattern") + ")\\z", true)
    event.set("native_compiled",true)
    profiles=[]
    results=event.get("subjects").map do |subject|
      match=grok.execute(subject)
      if match
        regexp=match.regexp
        profiles << [regexp.options,regexp.encoding.name]
        slots=[0]+regexp.named_captures.values.flatten.sort
        slots.flat_map do |i|
          a,b=match.offset(i)
          a.nil? ? [-1,-1] : [a,b]
        end
      else
        nil
      end
    end
    event.set("results",results)
    event.set("profiles",profiles.uniq)
  rescue StandardError => e
    event.set("native_error",e.class.to_s+": "+e.message)
  end
  event.remove("definitions")
  event.remove("subjects")
  [event]
end
'''
CONFIG=r'''
input { stdin { codec => json_lines } }
filter { ruby { path => "/pir/audit.rb" } }
output { stdout { codec => json_lines } }
'''


def classify_agreements(coverage):
    # A clean rule must have actually been compared. A positive match
    # and an all-negative sample set establish different evidence.
    clean={name: row for name,row in coverage.items()
           if row["compared"] and not row["mismatches"]}
    positive=sorted(name for name,row in clean.items() if row["positive_agreements"])
    negative_only=sorted(name for name,row in clean.items()
                         if not row["positive_agreements"] and row["negative_agreements"])
    return positive,negative_only


def run():
    defs,_=load(ROOT/"patterns")
    rows=inventory(ROOT/"patterns")["rows"]
    requests=[]
    expected={}
    skipped={}
    resource_limited={}
    for name in sorted(defs):
        try:
            op=Lowerer(defs).rule(name)
        except Unsupported as exc:
            skipped[name]=str(exc)
            continue
        deps=set()
        pending=list(rows[name]["references"])
        while pending:
            dep=pending.pop()
            if dep in deps:
                continue
            deps.add(dep)
            pending.extend(rows[dep]["references"])
        samples={b"",b"123",b"\n",b"!"}
        for variant in range(3):
            text=witness(op,variant)
            if text is not None:
                samples.update((text,text+b"!"))
        samples=sorted(samples)
        i=len(requests)
        try:
            expected[i]=[spans(op,s) for s in samples]
        except NormalizationResourceError as exc:
            resource_limited[name]=str(exc)
            continue
        requests.append({"probe_id":i,"name":name,"pattern":defs[name],
                         "definitions":[[d,defs[d]] for d in sorted(deps)],
                         "subjects":[s.decode("ascii") for s in samples]})
    for name,pattern,definitions,subjects in LEXICAL:
        requests.append({"probe_id":len(requests),"name":name,"pattern":pattern,
                         "definitions":list(definitions.items()),"subjects":subjects})
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        root.chmod(0o755)
        (root/"audit.rb").write_text(RUBY,encoding="utf-8")
        (root/"audit.conf").write_text(CONFIG,encoding="utf-8")
        proc=subprocess.run(["docker","run","--rm","-i","-e","LS_JAVA_OPTS=-Xms512m -Xmx512m",
                             "-v",f"{root}:/pir:ro",IMAGE,
                             "-f","/pir/audit.conf","--pipeline.workers","1",
                             "--log.level","error"],
                            input="".join(json.dumps(x)+"\n" for x in requests),
                            text=True,encoding="utf-8",capture_output=True,timeout=300)
    if proc.returncode:
        raise RuntimeError((proc.returncode,proc.stdout[-6000:],proc.stderr[-6000:]))
    seen=set()
    errors={}
    mismatch_count=0
    mismatched_rules=set()
    examples=[]
    lexical=[]
    compared=0
    native_compiled=set()
    coverage={}
    metadata={}
    for line in proc.stdout.splitlines():
        try:
            event=json.loads(line)
        except ValueError:
            continue
        if not isinstance(event,dict) or "probe_id" not in event:
            continue
        i=event["probe_id"]
        if type(i) is not int or not 0<=i<len(requests) or i in seen:
            raise AssertionError(("unexpected event",event))
        seen.add(i)
        if event.get("gem")!="0.11.5" or event.get("jruby")!="10.0.5.0":
            raise AssertionError(("runtime pin or filter failure",str(event)[:2000]))
        if i==0:
            metadata={k:event.get(k) for k in ("gem","jruby","compile_source","reference_regexp")}
        req=requests[i]
        if i not in expected:
            lexical.append({"name":req["name"],"pattern":req["pattern"],
                            "subjects":req["subjects"],"results":event.get("results"),
                            "error":event.get("native_error"),"profiles":event.get("profiles")})
            continue
        if event.get("native_compiled") is True:
            native_compiled.add(req["name"])
        if "native_error" in event:
            errors[req["name"]]=event["native_error"][:500]
            continue
        if req["name"] not in native_compiled:
            raise AssertionError(("missing compile confirmation",req["name"]))
        actual=event["results"]
        if len(actual)!=len(expected[i]):
            raise AssertionError(("missing results",i,len(actual)))
        row={"compared":len(actual),"positive_agreements":0,
             "negative_agreements":0,"mismatches":0}
        coverage[req["name"]]=row
        for j,(a,e) in enumerate(zip(actual,expected[i])):
            compared+=1
            if a==e:
                row["positive_agreements" if a is not None else "negative_agreements"]+=1
            else:
                row["mismatches"]+=1
                mismatch_count+=1
                mismatched_rules.add(req["name"])
                if len(examples)<40:
                    examples.append({"name":req["name"],
                                     "subject_hex":req["subjects"][j].encode("ascii").hex(),
                                     "native":a,"ir":e})
    if len(seen)!=len(requests):
        raise AssertionError(("missing events",len(seen),len(requests),proc.stderr[-4000:]))
    positive,negative_only=classify_agreements(coverage)
    print("PIR_NATIVE_CORPUS "+json.dumps({
        "definitions":len(defs),"lowered":len(expected)+len(resource_limited),
        "not_lowered":len(skipped),"resource_limited":resource_limited,
        "native_errors":errors,"compared":compared,"mismatch_count":mismatch_count,
        "mismatched_rules":sorted(mismatched_rules),"examples":examples,
        "native_compiled_rules":len(native_compiled),
        "zero_observed_discrepancy_rules":len(positive)+len(negative_only),
        "positive_agreement_rules":len(positive),
        "negative_only_agreement_rules":len(negative_only),
        "negative_only_definitions":negative_only,"per_rule_coverage":coverage,
        "runtime":metadata,"lexical":sorted(lexical,key=lambda x:x["name"])},
        ensure_ascii=True,sort_keys=True),flush=True)
    # This corpus and lexical audit includes unqualified syntax. Its
    # differences are blockers/evidence, not a passed equivalence gate.
    # The generated supported-fragment matrix separately fails on mismatch.

if __name__=="__main__":
    run()
