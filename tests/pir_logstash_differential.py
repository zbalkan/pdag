"""REG02: raw spans from jls-grok inside pinned Logstash, not standalone Joni."""
import json
from pathlib import Path
import subprocess
import tempfile

from pir_ir import Lowerer
from pir_ir_differential import matrix, spans, capture_count
from pir_compiled import compile_rules
from pir_candidate_graph import fullmatch as graph_match
from pir_logstash_oracle import IMAGE

DEFINITIONS={"PIR_D":".","PIR_RESET":"(?-m).","PIR_NEST":"%{PIR_D}"}
OPTIONS=(
    "(?<x>.)", "(?<x>(?-m:.))", "(?-m)(?<x>.)",
    "(?-m:(?<x>.))(?<y>.)", "(?-m:(?<x>.)(?m:(?<y>.)))",
    "(?-m)(?<x>.)(?m)(?<y>.)", "(?:(?-m)(?<x>.))(?<y>.)",
    "(?-m:(?<x>.|a))(?<y>.)",
    "(?-m:%{PIR_D:x})%{PIR_D:y}",
    "%{PIR_RESET:x}%{PIR_D:y}",
    "(?-m:%{PIR_NEST:x})%{PIR_NEST:y}",
)

RUBY=r'''
require "grok-pure"
def register(params)
  @defs = params
end
def filter(event)
  grok = Grok.new
  @defs.each { |name, body| grok.add_pattern(name, body) }
  grok.compile("\\A(?:" + event.get("pattern") + ")\\z", true)
  results = event.get("subjects").map do |subject|
    match = grok.execute(subject)
    if match
      (0...match.length).flat_map do |i|
        a,b = match.offset(i)
        a.nil? ? [-1,-1] : [a,b]
      end
    else
      nil
    end
  end
  event.set("results",results)
  event.set("gem",Gem.loaded_specs.fetch("jls-grok").version.to_s)
  event.set("jruby",JRUBY_VERSION)
  event.remove("subjects")
  [event]
end
'''
CONFIG=r'''
input { stdin { codec => json_lines } }
filter {
  ruby {
    path => "/pir/matrix.rb"
    script_params => {
      "PIR_D" => "."
      "PIR_RESET" => "(?-m)."
      "PIR_NEST" => "%{PIR_D}"
    }
  }
}
output { stdout { codec => json_lines } }
'''

def run():
    sources,subjects=matrix()
    sources=sorted(set(sources)|set(OPTIONS))
    subjects=tuple(dict.fromkeys(subjects+(b"a\n",b"\na",b"\n\n")))
    expected={}
    requests=[]
    for i,source in enumerate(sources):
        op=Lowerer({**DEFINITIONS,"R":source}).rule("R")
        expected[i]=[spans(op,s) for s in subjects]
        compiled=compile_rules({**DEFINITIONS,"R":source},("R",))
        for s,e in zip(subjects,expected[i]):
            result=graph_match(compiled.nodes,s)
            actual=None
            if result is not None:
                actual=[0,len(s)]+[-1,-1]*capture_count(op)
                for (serial,_,_),start,end in result[1]:
                    actual[2+2*serial:4+2*serial]=[start,end]
            if actual!=e:
                raise AssertionError(("integrated raw spans",source,s,actual,e))
        requests.append({"probe_id":i,"pattern":source,
                         "subjects":[s.decode("ascii") for s in subjects]})
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        root.chmod(0o755)
        (root/"matrix.rb").write_text(RUBY,encoding="utf-8")
        (root/"matrix.conf").write_text(CONFIG,encoding="utf-8")
        proc=subprocess.run(["docker","run","--rm","-i","-e","LS_JAVA_OPTS=-Xms512m -Xmx512m",
                             "-v",f"{root}:/pir:ro",IMAGE,
                             "-f","/pir/matrix.conf","--pipeline.workers","1",
                             "--log.level","error"],
                            input="".join(json.dumps(x)+"\n" for x in requests),
                            text=True,encoding="utf-8",capture_output=True,timeout=300)
    if proc.returncode:
        raise RuntimeError((proc.returncode,proc.stdout[-6000:],proc.stderr[-6000:]))
    seen=set()
    mismatches=[]
    count=0
    for line in proc.stdout.splitlines():
        try:
            event=json.loads(line)
        except ValueError:
            continue
        if not isinstance(event,dict) or "probe_id" not in event:
            continue
        i=event["probe_id"]
        if i not in expected or i in seen:
            raise AssertionError(("unexpected event",event))
        seen.add(i)
        if event.get("gem")!="0.11.5" or event.get("jruby")!="10.0.5.0":
            raise AssertionError(("runtime pin or ruby filter failure",str(event)[:2000]))
        actual=event["results"]
        if len(actual)!=len(subjects):
            raise AssertionError(("missing results",i,len(actual)))
        for j,(a,e) in enumerate(zip(actual,expected[i])):
            if a!=e:
                count+=1
                if len(mismatches)<40:
                    mismatches.append({"source":sources[i],"subject_hex":subjects[j].hex(),
                                       "logstash":a,"ir":e})
    if seen!=expected.keys():
        raise AssertionError(("missing events",len(seen),len(expected),proc.stderr[-4000:]))
    print("PIR_LOGSTASH_DIFFERENTIAL "+json.dumps({
        "patterns":len(sources),"subjects":len(subjects),
        "comparisons":len(sources)*len(subjects),"gem":"0.11.5","jruby":"10.0.5.0",
        "mismatch_count":count,"examples":mismatches},sort_keys=True),flush=True)
    if count:
        raise AssertionError("Logstash raw capture differential disagreement")

if __name__=="__main__":
    run()
