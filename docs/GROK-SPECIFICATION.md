# Logstash Grok source-language profile

Status: selected normative reference for PIR research; not a claim of full
compatibility or a change to the accepted production ADR-0001.

## Versioned reference

- [Logstash 9.4.0](https://github.com/elastic/logstash/tree/82c080f17671f45ac1ec6235529ac54bd7edeab7)
- [Grok filter 4.4.4](https://github.com/logstash-plugins/logstash-filter-grok/tree/0ab23d47aa39d3d12a8e825a02215f3d1b5ee2b5)
- [Release lockfile](https://github.com/elastic/logstash/blob/v9.4.0/Gemfile.jruby-3.4.lock.release):
  jls-grok 0.11.5, logstash-patterns-core 4.3.4, filter 4.4.4.
- [Runtime versions](https://github.com/elastic/logstash/blob/v9.4.0/versions.yml):
  JRuby 10.0.5.0, bundled JDK 21.0.10.
- [JRuby core POM](https://github.com/jruby/jruby/blob/10.0.5.0/core/pom.xml):
  Joni 2.2.6. [RubyRegexp](https://github.com/jruby/jruby/blob/10.0.5.0/core/src/main/java/org/jruby/RubyRegexp.java)
  passes Syntax.DEFAULT, calculated regexp options and encoding to Joni.
- [Versioned plugin docs](https://www.elastic.co/docs/reference/logstash/versioned-plugins/filter-grok-index);
  [Oniguruma syntax reference](https://github.com/kkos/oniguruma/blob/master/doc/RE).

The filter invokes Grok.new, adds patterns, calls compile(pattern,
named_captures_only), then execute/capture. It depends on jls-grok, not
Elasticsearch's Java Grok library. The historical ruby-grok master source
uses Regexp.new(expanded_pattern, Regexp::MULTILINE); verify the released
0.11.5 gem inside the actual distribution before treating this as normative.
In particular, dot/newline behaviour may differ from Option.NONE direct
Joni experiments, even where their ASCII differential is exact.

## Source language

Initial documented subset (not the complete implementation grammar):

    reference = "%{" identifier [ ":" field [ ":" conversion ] ] "}"
    conversion = "int" | "float"
    definition = identifier whitespace expression

Expressions contain references interleaved with Ruby-dialect regex syntax.
Named native captures are supported. Grouping and reference expansion must
preserve scope and ordered alternatives. Exact identifier alphabet, inline
definitions, escaping, duplicate definitions, conversion suffixes, capture
names, unnamed captures and malformed inputs require released-gem tests.
Project explicit string conversion remains a separate extension until verified.

Both ECS and legacy pattern sets exist; select ECS v1 explicitly for the
first corpus comparison, not a combination of namespaces. Do not silently
replace the repository corpus: compare it with the pinned pattern set first.

## Distinguish source semantics from normalization policy

| Concern | Logstash | Research target |
|---|---|---|
| Match boundary | Search by default | Explicit full-subject anchoring |
| Multiple rules | Filter pattern order / break_on_match | Local PDAG precedence; independently qualified |
| Empty captures | keep_empty_captures false by default | Preserve participating empty vs absent |
| Unnamed captures | named_captures_only true by default | Explicit named fields |
| Duplicate extraction | Filter handle may promote existing string to array, append arrays or retain existing non-string | Existing project conflict rejection; not equivalent |
| Conversion | int/float supported; actual coercion behavior to measure | Strict project conversion currently separate |
| Event fields | Event mutation, target, overwrite, tags | Standalone normalization record |

Filter-level comparisons must use a fresh event and account for the configured
options. Compare raw recognition/capture before project conversion or
precedence. Do not change project conflict/resource semantics by implication.

## Qualification

PIR05.1 pin above release tuple; PIR05.2 verify installed gems and JRuby,
actual regexp options and encoding; PIR05.3 reconstruct grammar from
released gem and upstream tests; PIR05.4 compare full parser corpus;
PIR06.1 actual filter integration probes; PIR06.2 Unicode and default
dot semantics; PIR06.3 captures, field paths and coercion. Existing
standalone Joni and Ruby tests are comparative controls only.

The first integration experiment runs the pinned Logstash container on
Linux CI, checks the filter plugin version and records pattern plugin version, uses ECS v1, named captures only,
keep_empty_captures true and anchored patterns against fresh JSON events.
The harness reports observed outputs and asserts simple integrity controls.
A mismatch with a prior oracle is research evidence; no blanket
equivalence claim. The container tag is version-pinned but not digest-pinned;
record the pulled image ID. No production dependency is introduced.

## Executed integration evidence

[Run 47737480980](https://github.com/zbalkan/pdag/actions/runs/47737480980) passed the 23 filter probes. Default dot matches newline; scoped -m rejects newline. The tested Unicode shorthand word/digit expressions reject their non-ASCII subjects, explicit letter property accepts. With keep_empty_captures true, absent capture emits null and participating empty emits an empty string. Duplicate named string captures emit an array. Integer conversion of 12abc yields 12, abc yields 0; float conversion of 12.5x yields 12.5. Nested fields and unnamed references behave as expected. Actual installed jls-grok and JRuby version/encoding inspection and complete lexical qualification remain outstanding. Image ID sha256:b2f98a97cac7105b5f70c0f9de975325ebb6857047400537962dac20f2cd2a74 is recorded, not a manifest digest.

## Procedural compiler qualification extension

The research IR now investigates bounded compound repetition, ASCII
assertions and atomic commitment. Exact-count braced '?' and braced '+'
suffixes are explicitly unqualified rather than treated as PCRE modifiers.
The released-gem corpus audit records actual named capture spans for
lowerable bundled definitions and explicit native errors/differences.
It also probes lexical grammar and options. Its results must be assessed
before claiming wider Logstash compatibility; only the separately gated
matrix establishes tested-fragment equivalence. Unicode, full grammar
and repeated capture history remain outstanding.
