# actions

The shared checks and lint tooling that NavHur's repositories run on their code.

## Complexity check

**File outcome**:
What the complexity check concluded about one changed file: **Scored**, **Unscored**, **Unparsed** or **Unmeasured**. Every changed source file that is not **Exempt** has exactly one.
_Avoid_: status, coverage note

**Scored**:
The **File outcome** of a file whose functions got scores that the check could hold to every limit that applies.
_Avoid_: measured, passed

**Unscored**:
The **File outcome** of a file that was read without problems but in which no function got a score, such as a file of constants.
_Avoid_: skipped, unmeasured

**Unparsed**:
The **File outcome** of a file the analyzer cannot read as its language. The repository's own compiler or linter is responsible for reporting it.
_Avoid_: invalid file, unmeasured

**Unmeasured**:
The **File outcome** of a file the check could not reach a conclusion about, because an analyzer was missing, failed, or left the file out of its answer. Its functions may still have scores, as information only.
_Avoid_: skipped, incomplete, unscored

**Exempt**:
Marked `complexity-exempt` in the measured commit's Git attributes, the only way to leave a file out of the complexity check.
_Avoid_: ignored, disabled, excluded
