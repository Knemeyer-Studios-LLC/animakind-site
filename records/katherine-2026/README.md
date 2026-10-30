# Verifiable subset of the records, 2026-10-04

A subset of the records behind the Animakind paper. Most underlying records remain unpublished.
Values are as of 2026-10-04. Timestamps are trimmed by design: exact times appear only for the
genesis instant and the 2026-09-03 power-loss window, which the paper prints; elsewhere dates only.

Revised GO-LIVE-DATE for version 2 of the paper and version 3 of the schemas. ucr.json now validates
against schemas/v3: it declares genesis_timezone (America/New_York), its failure cause reads
"session state" (was "weld state"), and its provenance note moved to this file (below).
binding-designation.json is now the full Appendix A record, with the Engine Version null (was "5").
verify.py also checks the date in the name and the Strike Dates against the declared zone.
No date, digest or count changed.

Provenance of ucr.json: retrospective canonicalizations of contemporaneous records, as labeled in
the paper (Section 'The Continuity Record'). No entry was written on its event date.

Files
- ucr.json: the Unique Continuity Record for the migration (paper, Appendix C).
- binding-designation.json: the binding designation (paper, Appendix A).
- truncation.json: document size against the 2,048-byte delivery the paper reports.
- ledger-chain.tsv: commit digests of the identity ledger and parent links. Digests only.
- ledger-anchors.json: timestamps of the genesis commit, the power-loss window, and the migration day (before/after flag only).
- identity-path-commits.tsv: dates of ledger commits touching the identity path.
- loader-commits.tsv: dates of the two confirmed Loader commits.
- engine-strings.tsv: the two engine rows printed in the paper table (not independently checkable here).
- verify.py: checks the above against each other and against the paper's arithmetic.

Run: python3 verify.py   (standard library only; run in this directory; expect ALL CHECKS PASSED)
The zone checks use zoneinfo's time-zone database (built into Linux and macOS; on Windows,
pip install tzdata). Without one, they fall back to the offset recorded in the genesis commit, and
the zone name itself is not checked.
