"""PIR06.1 actual Logstash 9.4.0 filter integration; Linux Docker only."""
import json
from pathlib import Path
import subprocess
import tempfile

IMAGE = "docker.elastic.co/logstash/logstash:9.4.0"
CASES = (
    ("hex", r"(?<value>\h{32})", "f"*32),
    ("hex_space", r"(?<value>\h{32})", " "*32),
    ("dot_default", r"(?<value>a.b)", "a\nb"),
    ("dot_m", r"(?m)(?<value>a.b)", "a\nb"),
    ("dot_minus_m", r"(?-m:(?<value>a.b))", "a\nb"),
    ("word_unicode", r"(?<value>\w+)", "é"),
    ("digit_unicode", r"(?<value>\d+)", "١"),
    ("property_unicode", r"(?<value>\p{L}+)", "é"),
    ("combining", r"(?<value>\w+)\b", "a\u0301"),
    ("greedy", r"(?<value>[0-9]+)2", "12"),
    ("lazy", r"(?<value>a+?)a+", "aaa"),
    ("atomic", r"(?>a|ab)c", "abc"),
    ("empty", r"(?<value>a*)b", "b"),
    ("absent", r"(?<value>a)?b", "b"),
    ("repeat", r"(?<value>a)+", "aaa"),
    ("duplicate", r"(?<value>a)(?<value>b)", "ab"),
    ("integer", r"%{INT:value:int}", "-42"),
    ("coerce_prefix", r"%{PIR_ANY:value:int}", "12abc"),
    ("coerce_invalid", r"%{PIR_ANY:value:int}", "abc"),
    ("float", r"%{PIR_ANY:value:float}", "12.5x"),
    ("nested", r"%{INT:[a][b]:int}", "42"),
    ("bare", r"%{INT}", "42"),
    ("native", r"(?<value>é)🙂", "é🙂"),
)


def run():
    subprocess.run(["docker","pull",IMAGE],check=True)
    identity=subprocess.check_output(["docker","image","inspect","--format",
                                      "{{.Id}}",IMAGE],text=True).strip()
    version=subprocess.run(["docker","run","--rm","--entrypoint",
                            "/usr/share/logstash/bin/logstash-plugin",IMAGE,
                            "list","--verbose"],capture_output=True,text=True,check=True)
    pins=[line.strip() for line in version.stdout.splitlines()
          if line.startswith(("logstash-filter-grok ","logstash-patterns-core "))]
    if "logstash-filter-grok (4.4.4)" not in pins:
        raise AssertionError((pins,version.stdout[-2000:]))
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        root.chmod(0o755)
        patterns=root/"patterns"
        patterns.mkdir(mode=0o755)
        (patterns/"probe").write_text("PIR_ANY [a-z0-9.]+\n"+"\n".join(
            f"PIR_CASE_{i} {p}" for i,(_,p,_) in enumerate(CASES))+"\n",encoding="utf-8")
        config=['input { stdin { codec => json_lines } }','filter {']
        for i,(name,_,_) in enumerate(CASES):
            config.append(('if' if i==0 else 'else if')+
                f' [probe_id] == "{name}" {{ grok {{ ecs_compatibility => "v1" '
                'patterns_dir => ["/pir/patterns"] named_captures_only => true '
                'keep_empty_captures => true '
                f'match => {{ "message" => "\\A%{{PIR_CASE_{i}}}\\z" }} '
                'tag_on_failure => ["pir_no_match"] } }')
        config+=['}','output { stdout { codec => json_lines } }']
        (root/"probe.conf").write_text("\n".join(config)+"\n",encoding="utf-8")
        transport="".join(json.dumps({"probe_id":name,"message":s},
                                      ensure_ascii=True)+"\n" for name,_,s in CASES)
        proc=subprocess.run(["docker","run","--rm","-i","-e","LS_JAVA_OPTS=-Xms512m -Xmx512m",
                             "-v",f"{root}:/pir:ro",IMAGE,
                             "-f","/pir/probe.conf","--pipeline.workers","1",
                             "--log.level","error"],input=transport,text=True,
                            encoding="utf-8",capture_output=True,timeout=300)
        if proc.returncode:
            raise RuntimeError((proc.returncode,proc.stdout[-6000:],proc.stderr[-6000:]))
    rows={}
    for line in proc.stdout.splitlines():
        try:
            event=json.loads(line)
        except ValueError:
            continue
        if not isinstance(event,dict) or "probe_id" not in event:
            continue
        name=event.pop("probe_id")
        if name in rows:
            raise AssertionError(("duplicate event",name))
        tags=event.pop("tags",[])
        # Preserve event payload other than known transport metadata.
        for key in ("message","@timestamp","@version","host","event"):
            event.pop(key,None)
        rows[name]={"matched":"pir_no_match" not in tags,"fields":event,"tags":tags}
    print("PIR_LOGSTASH "+json.dumps({"image":IMAGE,"image_id":identity,"plugins":pins,
                                     "rows":rows},ensure_ascii=True,sort_keys=True),flush=True)
    if set(rows)!={name for name,_,_ in CASES}:
        raise AssertionError(("missing events",proc.stdout[-6000:],proc.stderr[-6000:]))
    for name,value in (("hex","f"*32),("greedy","1"),("lazy","a"),("integer",-42)):
        if not rows[name]["matched"] or rows[name]["fields"].get("value")!=value:
            raise AssertionError((name,rows[name]))
    for name in ("hex_space","atomic"):
        if rows[name]["matched"]:
            raise AssertionError((name,rows[name]))


if __name__=="__main__":
    run()
