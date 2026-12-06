"""PIR06: independent full-match dialect probes, native Ruby/Onigmo and Joni.

Ruby's Onigmo is an Oniguruma derivative, not the native Oniguruma oracle.
Joni is tested separately using its public Java API and UTF-8 byte offsets.
Neither is a production dependency; no Grok integration equivalence claimed.
"""
import json
from pathlib import Path
import subprocess
import tempfile

CASES = (
    (r"\h{32}", "0123456789abcdef"*2, (0,32)),
    (r"\h{32}", " "*32, None),
    (r"(?m)a.b", "a\nb", (0,3)),
    (r"(?<x>[0-9]+)2", "12", (0,2,0,1)),
    (r"(?<x>a+?)a+", "aaa", (0,3,0,1)),
    (r"(?<x>a+)a", "aaa", (0,3,0,2)),
    (r"a++a", "aaa", None),
    (r"(?>a|ab)c", "abc", None),
    (r"(?:a|ab)c", "abc", (0,3)),
    (r"(?<x>a)?b", "b", (0,1,-1,-1)),
    (r"(?<x>a*)b", "b", (0,1,0,0)),
    (r"(?<x>é)🙂", "é🙂", (0,6,0,2)),
    (r"(?<x>a)+", "aaa", (0,3,2,3)),
    (r"a(?<=a)(?<x>b)", "ab", (0,2,1,2)),
    (r"(?=(?<x>a))a", "a", (0,1,0,1)),
    (r"[[[:alnum:]]_]+", "a_", (0,2)),
    (r"\A(?:a|aa)\z", "aa", (0,2)),
    (r"(?<x>\w+)", "é", (0,2,0,2)),
    (r"(?<x>\d+)", "١", (0,2,0,2)),
    (r"(?<x>\w+)\b", "a\u0301", (0,3,0,3)),
    (r"(?<x>\w+)", "a", (0,1,0,1)),
    (r"(?<x>\d+)", "1", (0,1,0,1)),
    (r"(?<x>\p{L}+)", "é", (0,2,0,2)),
    (r"(?<x>\p{Nd}+)", "١", (0,2,0,2)),
    (r"(?<x>\p{Word}+)\b", "a\u0301", (0,3,0,3)),
    (r"(?<x>[[:word:]]+)", "é", (0,2,0,2)),
    (r"(?<x>[[:digit:]]+)", "١", (0,2,0,2)),
)

RUBY = r'''
require "json"
STDIN.each_line do |line|
  pattern, subject = JSON.parse(line)
  begin
    m = Regexp.new("\\A(?:" + pattern + ")\\z").match(subject)
    if m
      spans = (0...m.length).flat_map do |i|
        a,b = m.offset(i)
        a.nil? ? [-1,-1] : [subject[0...a].bytesize,subject[0...b].bytesize]
      end
      puts JSON.generate(spans)
    else
      puts "null"
    end
  rescue RegexpError => e
    puts JSON.generate({"error"=>e.message})
  end
end
'''

# Hex transport avoids Java JSON libraries and newline/encoding ambiguity.
JAVA = r'''
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.HexFormat;
import org.joni.*;
import org.jcodings.specific.UTF8Encoding;
class PirOracle {
    public static void main(String[] args) throws Exception {
        var reader = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.US_ASCII));
        for (String line; (line=reader.readLine())!=null;) {
            var fields = line.split(" ",-1);
            try {
                byte[] p = HexFormat.of().parseHex(fields[0]);
                byte[] s = HexFormat.of().parseHex(fields[1]);
                Regex r = new Regex(p,0,p.length,Option.NONE,UTF8Encoding.INSTANCE,Syntax.RUBY);
                Matcher m = r.matcher(s);
                int result = m.match(0,s.length,Option.NONE);
                if (result < 0) { System.out.println("null"); continue; }
                Region region = m.getEagerRegion();
                StringBuilder out = new StringBuilder("[");
                out.append(m.getBegin()).append(",").append(m.getEnd());
                if (region != null) {
                    for (int i=1;i<region.getNumRegs();i++)
                        out.append(",").append(region.getBeg(i)).append(",").append(region.getEnd(i));
                }
                System.out.println(out.append("]"));
            } catch (RuntimeException e) {
                System.out.println("ERROR:" + e.getClass().getName() + ":" + e.getMessage());
            }
        }
    }
}
'''


def report(label, lines, version):
    if len(lines)!=len(CASES):
        raise AssertionError((label,len(lines),len(CASES)))
    rows=[]
    for (p,s,expected),line in zip(CASES,lines):
        actual = {"error":line} if line.startswith("ERROR:") else json.loads(line)
        rows.append({"pattern":p,"subject":s,"expected":expected,"actual":actual,
                     "equal":actual == (list(expected) if expected is not None else None)})
    print("PIR_ORACLE "+json.dumps({"engine":label,"version":version,"rows":rows},ensure_ascii=True),flush=True)
    # Dialect differences are research results, not hidden by CI success.
    # Basic controls establish that the oracle actually executed.
    if not all(rows[i]["equal"] for i in (0,1,3,6,7,8,9,10,11)):
        raise AssertionError((label,"basic oracle controls disagree"))


def ruby():
    proc = subprocess.run(["ruby","-e",RUBY],input="".join(json.dumps([p,s],ensure_ascii=True)+"\n"
                          for p,s,_ in CASES),encoding="utf-8",capture_output=True,check=True)
    version=subprocess.check_output(["ruby","--version"],text=True).strip()
    report("ruby-onigmo",proc.stdout.splitlines(),version)


def joni(classpath):
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"PirOracle.java"
        path.write_text(JAVA,encoding="utf-8")
        transport="".join((r"\A(?:"+p+r")\z").encode().hex()+" "+s.encode().hex()+"\n" for p,s,_ in CASES)
        proc=subprocess.run(["java","--class-path",classpath,str(path)],input=transport,
                            text=True,capture_output=True,check=True)
        version=subprocess.run(["java","-version"],text=True,capture_output=True,check=True).stderr.strip()
        report("joni-ruby-syntax",proc.stdout.splitlines(),version)


if __name__ == "__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--joni-classpath")
    args=parser.parse_args()
    ruby()
    if args.joni_classpath:
        joni(args.joni_classpath)
