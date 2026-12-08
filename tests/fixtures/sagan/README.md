# Sagan liblognorm v2 fixture

Original upstream source is preserved byte for byte, including its
redistribution notice, literal whitespace, comments, prefixes, and tags.
See manifest.json for the pinned commit, blob, rule count, and oracle.
The file carries its own three-clause BSD-style redistribution notice;
the upstream repository's general licence is distinct.

Primary oracle: liblognorm v2.0.9 (Ubuntu package revision 2.0.9-1),
classical PDAG. The version=2 header specifies the grammar generation,
not an exact release. No claim is made that Sagan historically required
2.0.9. The 2.1 series changes quoted-string extraction and adds TurboVM.

Run cross-platform discovery with the existing unittest command.
On Linux with the exact reference packages installed:

    PYTHONPATH=src python tests/sagan_fixture.py --output sagan-qualification.json

The native audit loads all 196 active rules individually with their
original prefix and tags; it separately probes the untouched combined
rulebase. Comment-derived candidate subjects are unlabelled, not goldens.
A narrow adapter compares the Phase I procedural pilot only for already
implemented single-endpoint primitives and explicit syntax. It is not a
general liblognorm importer or Grok conversion. Three authored OpenSSH
cases (including rejection) are strict checks against both engines.
The report distinguishes unsupported pilot features, native diagnostics,
positive recognition, resource errors, and discrepancies. A clean
negative-only sample set does not establish positive qualification.

Exclusions: initially none. Add a source line and evidence-backed reason
to manifest.json only after review. Explicit exclusions remain in the
original and isolated native audit; only the separate reviewed copy and
pilot differential omit them. Never delete or rewrite upstream content.
Lines 564 and 570 are suspected malformed parser declarations; no
exclusion is assumed before native diagnostics. No output is silently
relabelled as correct after a mismatch. The report is uploaded by CI
and will be used to select subsequent permanent golden cases.

Source-derived parser extension: char-sep, string-to (at least two
bytes), quoted-string (including quotes in 2.0.9), alpha, date-iso
(lexical ranges, not calendar validation), time-24hr and mac48.
Literal %% and rule tags are supported in the isolated adapter.
This is pending live oracle qualification, not evidence that these
constructs already passed differential tests. IPv6, unqualified escapes
and duplicate fields remain explicitly unsupported; they are not source
exclusions. Native diagnostics with complete output are retained for
inspection and never promoted to clean reference evidence. Golden
disagreements fail after writing the report so evidence survives CI.
