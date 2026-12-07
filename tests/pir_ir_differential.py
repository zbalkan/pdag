"""PIR07.2: executable ASCII IR vs independent Joni full-match semantics.

Generated patterns intentionally stay inside the declared narrow fragment.
Compare all capture occurrences (including absent slots), not just Boolean
recognition. No Python regex matching or PCRE2 reference is used.
"""
from itertools import product
import json
from pathlib import Path
import subprocess
import tempfile

from pir_dialect_oracle import JAVA
from pir_ir import Lowerer, fullmatch
from pir_inventory import Unsupported


def matrix():
    atoms=("a","b","[ab]","[^a]","[a-c]",".",r"\d",r"\D",r"\w",
           r"\W",r"\s",r"\S",r"\h",r"\H",r"\t",r"\x61")
    quants=("","?","*","+","{1,2}","*?","+?","{0,2}?")
    sources={f"(?<x>{atom}{q}){tail}" for atom in atoms for q in quants
             for tail in ("","a","b","(?<y>a*)")}
    sources.update(("(?<x>a|ab)c","(?<x>ab|a)c","(?<x>a)|(?<y>b)",
                    "(?<x>(?<y>a*)b)","(?<x>a*)(?<y>a*)",
                    "(?<x>a*?)(?<y>a*)","(?<x>a*)(?<y>a*?)",
                    "(?<x>a|)(?<y>b*)","(?<x>[ab]+)2",
                    r"(?<x>[\dA-F]+)",r"(?<x>[^a-z]+)",
                    r"(?<x>[[:alnum:]]+)",r"(?<x>[[[:alnum:]]_%!$@:.,+~-]+)",
                    r"(?<x>[\b])",r"(?<x>[^\b])",
                    r"(?<x>(/[[[:alnum:]]_%!$@:.,+~-]*)+)",
                    "(?:ab)*c","(?:a|ab)+c","(?<x>a|ab)?c",
                    "(?<x>a)?b","(?<x>a?)?","(?<x>a?)??",
                    "(?:ab)*?c","(?:a|ab){1,2}?c","(?:a|ab){1,2}c",
                    "(?>a|ab)c","a++a","(?:a|ab)++c",
                    r"\A(?<x>\w+)\b\z",r"(?<x>a)\B",
                    r"(?<x>a)$\n^b",r"(?<x>a)\Z\n",r"(?<x>a)\n^",
                    r"\B",r"^$",
                    "a(?<=a)(?<x>b)", "a(?<!a)b","(?<!a)b","(?<=a)b",
                    "ab(?<=ab)c","ab(?<!ab)c","(?=ab)a.",
                    "(?!ab)a.","a(?=b)b","a(?!b)b",
                    "a(?<=a|b)b","a(?<!a|b)b"))
    subjects=tuple(bytes(chars) for n in range(4)
                   for chars in product(b"ab1 ",repeat=n))
    subjects+= (b"\n",b"\t",b"\r",b"\v",b"\f",b"\0",b"F",b"z",b"_",
                b"aaab",b"aaac",b"ab2",b"12",b"a\nb",b"\t1",
                b"\x08",b"/var/log",b"/A_1-2",b"/bad path",b"-",b"%")
    return sorted(sources),subjects


def capture_count(op):
    return int(op.kind=="capture")+sum(capture_count(c) for c in op.children)


def spans(op,subject):
    result=fullmatch(op,subject)
    if result is None:
        return None
    out=[0,len(subject)]+[-1,-1]*capture_count(op)
    for (serial,_,_),start,end in result:
        out[2+2*serial:4+2*serial]=[start,end]
    return out


def execute(classpath):
    sources,subjects=matrix()
    requests=[]
    for source in sources:
        op=Lowerer({"R":source},multiline=False).rule("R")
        for subject in subjects:
            requests.append((source,subject,spans(op,subject)))
    # Batch the Java process once. The Java runner recompiles the pattern
    # per request; this is correctness testing, not a timing benchmark.
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"PirOracle.java"
        path.write_text(JAVA,encoding="utf-8")
        transport="".join((r"\A(?:"+p+r")\z").encode().hex()+" "+s.hex()+"\n"
                          for p,s,_ in requests)
        proc=subprocess.run(["java","--class-path",classpath,str(path)],
                            input=transport,text=True,capture_output=True,check=True)
    lines=proc.stdout.splitlines()
    if len(lines)!=len(requests):
        raise AssertionError((len(lines),len(requests),proc.stderr[-2000:]))
    mismatches=[]
    accepted=0
    for (source,subject,expected),line in zip(requests,lines):
        actual={"error":line} if line.startswith("ERROR:") else json.loads(line)
        accepted+=expected is not None
        if actual!=expected:
            mismatches.append({"source":source,"subject_hex":subject.hex(),
                               "ir":expected,"joni":actual})
    report={"patterns":len(sources),"subjects_per_pattern":len(subjects),
            "comparisons":len(requests),"ir_accepts":accepted,
            "mismatch_count":len(mismatches),"examples":mismatches[:40]}
    print("PIR_IR_DIFFERENTIAL "+json.dumps(report,sort_keys=True),flush=True)
    if mismatches:
        raise AssertionError("IR/Joni differential disagreement")


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--joni-classpath",required=True)
    execute(parser.parse_args().joni_classpath)
