"""Functions' complexity scores, the limits they are held to, and each changed file's one outcome."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import Enum

DEFAULT_LIMITS = {"cognitive": 8, "cyclomatic": 16}
# NavHur-owned repositories get 6/18; every other owner (DCA work repos, PedroNavHur, the t3code fork) keeps 8/16.
# Cyclomatic 18 (6 x 3) keeps a long flat switch or match legal while cognitive 6 catches nesting.
OWNER_LIMITS = {"navhur": {"cognitive": 6, "cyclomatic": 18}}

# The coverage tag (and note) for a function the repository's lint could not be consulted for.
LINT_UNCHECKED = "[not lint-checked]"


def pedro_limits(owner: str | None) -> dict[str, int]:
    """Pedro's limits for a repository owned by `owner` (None: no GitHub origin)."""
    return dict(OWNER_LIMITS.get((owner or "").lower(), DEFAULT_LIMITS))


@dataclass
class Function:
    path: str
    name: str
    line: int
    end_line: int
    cognitive: int | None = None
    cyclomatic: int | None = None
    # metric -> (severity, repository max) for metrics the repository's own lint flags;
    # None when no repository lint was consulted.
    lint: dict[str, tuple[str, int | None]] | None = None
    limits: dict[str, int] = field(default_factory=lambda: dict(DEFAULT_LIMITS))
    # Where it is in the file, in bytes. Only JS functions have it, to match the repository's lint to them.
    offset: int = 0
    end_offset: int = 0

    def score(self, metric: str) -> int | None:
        return self.cognitive if metric == "cognitive" else self.cyclomatic

    def excess(self) -> dict[str, int]:
        """metric -> the limit it exceeds (the stricter of Pedro's and the repository's)."""
        over = {}
        for metric, limit in self.limits.items():
            threshold = self.exceeded_limit(metric, limit)
            if threshold is not None:
                over[metric] = threshold
        return over

    def exceeded_limit(self, metric: str, limit: int) -> int | None:
        flagged = (self.lint or {}).get(metric)
        if flagged and flagged[1] is not None:
            limit = min(limit, flagged[1])
        score = self.score(metric)
        return limit if flagged or (score is not None and score > limit) else None

    def over(self) -> list[str]:
        return [self.excess_text(metric, limit) for metric, limit in self.excess().items()]

    def excess_text(self, metric: str, limit: int) -> str:
        score = self.score(metric)
        if score is None:
            return f"{metric} not scored, but the repository's own {metric} rule rejects it"
        if score > limit:
            return f"{metric} {score} > {limit}"
        # The repository's rule counts another way, such as sonarjs, so its limit is not one on this score.
        return f"{metric} {score}, but the repository's own {metric} rule rejects it"

    def lint_tag(self, metrics: Iterable[str] | None = None) -> str:
        """The lint tag of `metrics` (default: every metric over its limit)."""
        if self.lint is None:
            return f" {LINT_UNCHECKED}"
        severities = {self.lint[m][0] for m in (self.excess() if metrics is None else metrics) if m in self.lint}
        if "error" in severities:
            return " [lint: error]"
        return " [lint: warning]" if severities else " [lint passes]"


class Outcome(Enum):
    """What the check concluded about one changed file; GLOSSARY.md in NavHur/actions defines each."""
    SCORED = "scored"
    UNSCORED = "unscored"
    UNPARSED = "unparsed"
    UNMEASURED = "unmeasured"


@dataclass(frozen=True)
class FileOutcome:
    path: str
    outcome: Outcome
    # Why an unparsed or unmeasured file is one. Files that share a reason share a coverage note.
    reason: str = ""

    def __post_init__(self) -> None:
        if bool(self.reason) != (self.outcome in (Outcome.UNPARSED, Outcome.UNMEASURED)):
            raise ValueError(f"only an unparsed or unmeasured file has a reason, and it must: {self}")


def read_outcomes(paths: Iterable[str], functions: Iterable[Function]) -> list[FileOutcome]:
    """The outcomes of files read without problems: scored where one of `functions` is, else unscored."""
    scored = {function.path for function in functions}
    return [FileOutcome(path, Outcome.SCORED if path in scored else Outcome.UNSCORED) for path in paths]


def unmeasured_outcomes(paths: Iterable[str], reason: str) -> list[FileOutcome]:
    return [FileOutcome(path, Outcome.UNMEASURED, reason) for path in paths]


@dataclass
class Analysis:
    """An analyzer's answer about the files it was given: one outcome each, and the functions it scored."""
    outcomes: list[FileOutcome]
    functions: list[Function] = field(default_factory=list)


@dataclass
class Measurement:
    """The changed source files of a range, the outcome of each, and the functions measured in them."""
    by_language: dict[str, list[str]]
    functions: list[Function] = field(default_factory=list)
    changed: list[Function] = field(default_factory=list)
    outcomes: list[FileOutcome] = field(default_factory=list)
    # Coverage notes about configuration and limits rather than one file's outcome.
    config_notes: list[str] = field(default_factory=list)
    analyzers: list[str] = field(default_factory=list)

    def add(self, files: list[str], analysis: Analysis) -> None:
        """Record an analyzer's answer about `files`; a file it says nothing about is unmeasured."""
        answered = Counter(outcome.path for outcome in analysis.outcomes)
        given = set(files)
        invalid = sorted(path for path, count in answered.items() if count > 1 or path not in given)
        if invalid:
            raise ValueError(f"an analyzer must give each of its files one outcome: {', '.join(invalid)}")
        missing = [path for path in files if path not in answered]
        self.outcomes += analysis.outcomes
        self.outcomes += unmeasured_outcomes(missing, f"the analyzer's answer left out {', '.join(missing)}")
        self.functions += analysis.functions

    def unmeasure_scored(self, paths: list[str], reason: str) -> None:
        """The repository's lint could not check `paths` after scoring: their scores stay, as information only."""
        self.outcomes = [FileOutcome(o.path, Outcome.UNMEASURED, reason)
                         if o.outcome is Outcome.SCORED and o.path in paths else o for o in self.outcomes]

    def paths(self, outcome: Outcome) -> list[str]:
        return sorted(o.path for o in self.outcomes if o.outcome is outcome)

    # NavHur/fleet's loop_audit.py reads these three, and finds reasons by the words "not measured" and
    # "does not parse" in the notes.
    @property
    def unmeasured(self) -> list[str]:
        return self.paths(Outcome.UNMEASURED)

    @property
    def unparsed(self) -> list[str]:
        return self.paths(Outcome.UNPARSED)

    @property
    def notes(self) -> list[str]:
        """Every coverage note: the configuration's, then one per reason a file was not scored."""
        reasons = Counter((o.outcome, o.reason) for o in self.outcomes if o.reason)
        return self.config_notes + [
            f"{reason}; {count} file(s) not measured" if outcome is Outcome.UNMEASURED else f"{reason}; not measured"
            for (outcome, reason), count in reasons.items()]

    def outcome_lines(self) -> list[str]:
        """The report's line for each outcome that is not a score, naming its files."""
        endings = {
            Outcome.UNMEASURED: ("INCOMPLETE", "not measured", "see the coverage notes."),
            Outcome.UNPARSED: ("UNPARSED", "do not parse", "the repository's own compiler or linter owns syntax, "
                               "so --check does not fail them."),
            Outcome.UNSCORED: ("UNSCORED", "got no scores", "they hold no functions, so --check does not fail "
                               "them."),
        }
        return [f"{label}: {len(paths)} changed file(s) {what} ({', '.join(paths)}); {ending}"
                for outcome, (label, what, ending) in endings.items() if (paths := self.paths(outcome))]

    def fails(self) -> bool:
        """Whether --check fails: a changed function is over a limit, or a file is unmeasured."""
        return bool(self.unmeasured) or any(function.over() for function in self.changed)
