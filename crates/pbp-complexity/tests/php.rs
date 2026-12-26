//! `pbp-complexity php` against the probe fixture in parity/fixtures and hand-written sources.

use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::process::Command;

use serde_json::Value;

/// (cognitive, cyclomatic) keyed by (name, line); cognitive is None where the scorer leaves it out.
type Scores = BTreeMap<(String, u64), (Option<u64>, u64)>;

fn run(path: &Path) -> Value {
    let output = Command::new(env!("CARGO_BIN_EXE_pbp-complexity"))
        .arg("php")
        .arg(path)
        .output()
        .expect("run pbp-complexity");
    let report: Value = serde_json::from_slice(&output.stdout).expect("JSON report");
    report[path.to_str().unwrap()].clone()
}

/// Write `source` to a scratch file named for the test, and report on it.
fn analyze(test: &str, source: &str) -> Value {
    let directory = std::env::temp_dir().join(format!("pbp-php-{}", std::process::id()));
    std::fs::create_dir_all(&directory).unwrap();
    let path = directory.join(format!("{test}.php"));
    std::fs::write(&path, source).unwrap();
    run(&path)
}

fn scores(report: &Value) -> Scores {
    let functions = report
        .as_array()
        .unwrap_or_else(|| panic!("not rejected: {report}"));
    functions
        .iter()
        .map(|function| {
            let key = (
                function["name"].as_str().unwrap().to_owned(),
                function["line"].as_u64().unwrap(),
            );
            let value = (
                function["cognitive"].as_u64(),
                function["cyclomatic"].as_u64().unwrap(),
            );
            (key, value)
        })
        .collect()
}

fn expected(rows: &[(&str, u64, Option<u64>, u64)]) -> Scores {
    rows.iter()
        .map(|&(name, line, cognitive, cyclomatic)| {
            ((name.to_owned(), line), (cognitive, cyclomatic))
        })
        .collect()
}

fn error(report: &Value) -> &str {
    report["error"]
        .as_str()
        .unwrap_or_else(|| panic!("not rejected: {report}"))
}

#[test]
fn probe_fixture_scores() {
    let fixture: PathBuf = [
        env!("CARGO_MANIFEST_DIR"),
        "../../parity/fixtures/probe.php",
    ]
    .iter()
    .collect();
    assert_eq!(
        scores(&run(&fixture)),
        expected(&[
            ("pick", 2, Some(14), 10),
            ("a8", 14, Some(3), 4),
            ("a9", 15, Some(4), 1),
            ("<arrow>", 15, None, 2),
            ("<closure>", 15, None, 2),
            ("a10", 16, Some(1), 3),
            ("a12", 17, Some(0), 3),
            ("a13", 18, Some(2), 2),
            ("a15", 19, Some(3), 5),
            ("a16", 20, Some(10), 6),
            ("K::m", 23, Some(2), 2),
            ("K::s", 24, Some(2), 2),
        ])
    );
}

#[test]
fn keywords_used_as_names_stay_names() {
    let source = "<?php
class K {
    function list($a) { if ($a) { return $this->list($a - 1); } }
    function print() { return self::class; }
}
function f($o) { return $o->class && $o->default; }
";
    assert_eq!(
        scores(&analyze("names", source)),
        expected(&[
            ("K::list", 3, Some(2), 2),
            ("K::print", 4, Some(0), 1),
            ("f", 6, Some(1), 2),
        ])
    );
}

#[test]
fn by_reference_functions_keep_their_names() {
    let source = "<?php
function &r($a) { if ($a) { return r($a); } }
class K { function & get($a) { return $this->get($a); } }
";
    assert_eq!(
        scores(&analyze("reference", source)),
        expected(&[("r", 2, Some(2), 2), ("K::get", 3, Some(1), 1)])
    );
}

#[test]
fn break_levels_read_every_integer_literal() {
    let source = "<?php
function b($a) { while ($a) { while ($a) { break 0b10; } } }
function u($a) { while ($a) { while ($a) { continue 1_0; } } }
function o($a) { while ($a) { while ($a) { break 02; } } }
function one($a) { while ($a) { while ($a) { break 1; } } }
function g($a) { while ($a) { while ($a) { break (2); } } }
";
    assert_eq!(
        scores(&analyze("breaks", source)),
        expected(&[
            ("b", 2, Some(4), 3),
            ("u", 3, Some(4), 3),
            ("o", 4, Some(4), 3),
            ("one", 5, Some(3), 3),
            ("g", 6, Some(4), 3),
        ])
    );
}

#[test]
fn only_grouping_parentheses_continue_a_boolean_chain() {
    let cases = [
        ("grouped", "$a && ($b && $c) && $d", 1),
        ("mixed", "$a && ($b || $c) && $d", 3),
        ("compared", "($a && $b) == ($c && $d)", 2),
        ("concatenated", "($a && $b) . ($c && $d)", 2),
        ("negated", "!($a && $b) && $c", 2),
        ("cast", "(bool) ($a && $b) && $c", 2),
        ("assigned", "$a && ($x = $b && $c)", 2),
        ("argument", "$a && f($b && $c) && $d", 2),
        ("coalesced", "$a && $b ?? $c && $d", 2),
        ("spelled", "$a && ($b and $c)", 1),
    ];
    for (test, expression, cognitive) in cases {
        let source = format!("<?php\nfunction g($a, $b, $c, $d) {{ return {expression}; }}\n");
        let report = analyze(test, &source);
        assert_eq!(report[0]["cognitive"], cognitive, "{test}");
    }
}

#[test]
fn a_label_does_not_hide_the_statement_after_it() {
    let source = "<?php
function f($a) {
    again:
    if ($a) { goto again; }
}
";
    assert_eq!(
        scores(&analyze("label", source)),
        expected(&[("f", 2, Some(2), 2)])
    );
}

#[test]
fn a_trailing_comma_adds_no_match_condition() {
    let source = "<?php
function f($a) { return match ($a) { 1, 2, => 'low', default, => 'high' }; }
";
    assert_eq!(
        scores(&analyze("match_comma", source)),
        expected(&[("f", 2, Some(1), 3)])
    );
}

#[test]
fn anonymous_classes_name_their_methods_and_score_their_arguments() {
    let source = "<?php
$a = new readonly class { function in($a) { if ($a) {} } };
$b = new #[Pure] class { function in() {} };
function f($a, $b) {
    return new class($a && $b, fn () => $a ?: $b) { function in() {} };
}
";
    assert_eq!(
        scores(&analyze("anonymous", source)),
        expected(&[
            ("class@anonymous::in", 2, Some(1), 2),
            ("class@anonymous::in", 3, Some(0), 1),
            ("f", 4, Some(1), 2),
            ("<arrow>", 5, None, 2),
            ("class@anonymous::in", 5, None, 1),
        ])
    );
}

#[test]
fn a_grouped_function_import_is_not_a_closure() {
    let source = "<?php
use A\\{C, function b};
class D { function in() {} }
";
    let report = analyze("group_use", source);
    // `scores` keys by name and line, so only the raw rows show a function reported twice.
    assert_eq!(report.as_array().map(Vec::len), Some(1), "{report}");
    assert_eq!(scores(&report), expected(&[("D::in", 3, Some(0), 1)]));
}

#[test]
fn heredoc_lines_inside_an_interpolation_need_no_indentation() {
    let source = "<?php
function f($a) {
    return <<<EOT
        x {$a[
0]}
        EOT;
}
";
    assert_eq!(
        scores(&analyze("heredoc_interpolation", source)),
        expected(&[("f", 2, Some(0), 1)])
    );
}

#[test]
fn a_close_tag_swallows_its_newline_without_shifting_lines() {
    let report = analyze(
        "close_tag",
        "<?php ?>\n<p>\n<?php\nfunction t($a) { if ($a) {} }\n",
    );
    assert_eq!(scores(&report), expected(&[("t", 4, Some(1), 2)]));
}

#[test]
fn interpolation_braces_and_yield_from_leave_scoring_intact() {
    let source = "<?php
function s($a) { $x = \"{$a->b} ${a}\"; if ($a) { return $x; } }
function g($a) { yield from ($a && $a); }
";
    assert_eq!(
        scores(&analyze("strings", source)),
        expected(&[("s", 2, Some(1), 2), ("g", 3, Some(1), 2)])
    );
}

#[test]
fn files_php_cannot_parse_are_rejected() {
    let cases = [
        ("syntax", "<?php\nfunction e( {\n", 2),
        ("heredoc", "<?php\n$a = <<<EOT\n  x\n    EOT;\n", 3),
        ("assign", "<?php\n$a = ['k' = 1];\n", 2),
        ("modifier", "<?php\nstatic class A {}\n", 2),
        ("keyword_constant", "<?php\n$a = [readonly];\n", 2),
        ("syntax_returns", "<?php\r\rfunction e( {\r", 3),
        (
            "heredoc_returns",
            "<?php\r\r$a = <<<EOT\n  x\n    EOT;\n",
            4,
        ),
        ("syntax_crlf", "<?php\r\n\r\nfunction e( {\r\n", 3),
    ];
    for (test, source, line) in cases {
        let report = analyze(test, source);
        let message = error(&report);
        assert!(message.starts_with("ParseError: "), "{test}: {message}");
        assert!(
            message.ends_with(&format!("on line {line}")),
            "{test}: {message}"
        );
    }
}

#[test]
fn else_if_chains_score_by_how_they_are_spelled() {
    let cases = [
        (
            "elseif",
            "if ($a) { return 1; } elseif ($b) { return 2; } return 3;",
            2,
        ),
        (
            "else_if",
            "if ($a) { return 1; } else if ($b) { return 2; } return 3;",
            2,
        ),
        (
            "else_brace_if",
            "if ($a) { return 1; } else { if ($b) { return 2; } } return 3;",
            4,
        ),
    ];
    for (test, body, cognitive) in cases {
        let source = format!("<?php\nfunction f($a, $b) {{ {body} }}\n");
        let report = analyze(test, &source);
        assert_eq!(
            scores(&report),
            expected(&[("f", 2, Some(cognitive), 3)]),
            "{test}"
        );
    }
}

#[test]
fn brace_and_alternative_loops_score_alike_inside_an_if() {
    let cases = [
        ("for_brace", "for ($i = 0; $i < $n; $i++) { echo $i; }"),
        ("for_alt", "for ($i = 0; $i < $n; $i++): echo $i; endfor;"),
        ("while_brace", "while ($n) { $n--; }"),
        ("while_alt", "while ($n): $n--; endwhile;"),
        ("foreach_brace", "foreach ($n as $x) { echo $x; }"),
        ("foreach_alt", "foreach ($n as $x): echo $x; endforeach;"),
    ];
    for (test, loop_source) in cases {
        let source = format!(
            "<?php\nfunction f($a, $n) {{ if ($a) {{ {loop_source} if ($n) {{ echo 1; }} }} }}\n"
        );
        let report = analyze(test, &source);
        assert_eq!(scores(&report), expected(&[("f", 2, Some(5), 4)]), "{test}");
    }
}

#[test]
fn null_coalescing_and_short_ternary_add_no_cognitive_cost() {
    let cases = [
        ("coalesce", "return $a ?? $b;"),
        ("coalesce_assign", "$a ??= $b; return $a;"),
        ("short_ternary", "return $a ?: $b;"),
        ("short_ternary_spaced", "return $a ? : $b;"),
    ];
    for (test, body) in cases {
        let source = format!("<?php\nfunction f($a, $b) {{ {body} }}\n");
        let report = analyze(test, &source);
        assert_eq!(scores(&report), expected(&[("f", 2, Some(0), 2)]), "{test}");
    }
}

#[test]
fn recursion_follows_the_binding_a_call_resolves_to() {
    let source = "<?php
function Walk($n) { return WALK($n); }
function caller() { return walk(1); }
$fact = function ($n) use (&$fact) { return $fact($n); };
$copy = function () use ($copy) { return $copy(); };
$arrow = fn () => $arrow();
$other = static function () use (&$fact) { return $fact(); };
function qualified() { return \\qualified(); }
";
    assert_eq!(
        scores(&analyze("bindings", source)),
        expected(&[
            ("Walk", 2, Some(1), 1),
            ("caller", 3, Some(0), 1),
            ("<closure>", 4, Some(1), 1),
            ("<closure>", 5, Some(0), 1),
            ("<arrow>", 6, Some(0), 1),
            ("<closure>", 7, Some(0), 1),
            ("qualified", 8, Some(1), 1),
        ])
    );
}

#[test]
fn namespaced_calls_resolve_against_the_namespace() {
    let source = "<?php
namespace App\\Util;
function walk() { return \\App\\Util\\walk(); }
function relative() { return namespace\\relative(); }
function other() { return \\other(); }
";
    assert_eq!(
        scores(&analyze("namespaced", source)),
        expected(&[
            ("walk", 3, Some(1), 1),
            ("relative", 4, Some(1), 1),
            ("other", 5, Some(0), 1),
        ])
    );
}

#[test]
fn methods_recurse_through_this_and_their_class() {
    let source = "<?php
class Tree {
    public function depth() { return $this->DEPTH(); }
    public static function make() { return tree::make(); }
    public function viaSelf() { return self::viaSelf(); }
    public function other($o) { return $o->other(); }
    public function bare() { return bare(); }
    public function __construct() { new Tree(); }
    public function fresh() { return new static(); }
}
";
    assert_eq!(
        scores(&analyze("methods", source)),
        expected(&[
            ("Tree::depth", 3, Some(1), 1),
            ("Tree::make", 4, Some(1), 1),
            ("Tree::viaSelf", 5, Some(1), 1),
            ("Tree::other", 6, Some(0), 1),
            ("Tree::bare", 7, Some(0), 1),
            ("Tree::__construct", 8, Some(1), 1),
            ("Tree::fresh", 9, Some(0), 1),
        ])
    );
}

#[test]
fn invocation_and_symbol_spelling() {
    let source = r"<?php
namespace App;
class A {function __construct(){new self;} }
class B {function __construct(){new \App\B();} }
class C {function __construct(){new static();} }
class D {function __construct(){new D;} }
class E {
function f($THIS){$THIS->f();}
static function g(){\App\E::g();}
static function h(){namespace\E::h();}
}
function Ä(){ä();}
function factory(){return factory(...);}
$f = function () use (&$f) {return $f(...);};
$g = function () use (&$g) {return $g(...$args);};
$p = (function () use (&$p) {return $p();});
$i = function &() use (&$i) {return $i();};
$a = #[Attr([1])] function () use (&$a) {return $a();};
";
    assert_eq!(
        scores(&analyze("invocation", source)),
        expected(&[
            ("A::__construct", 3, Some(1), 1),
            ("B::__construct", 4, Some(1), 1),
            ("C::__construct", 5, Some(0), 1),
            ("D::__construct", 6, Some(1), 1),
            ("E::f", 8, Some(0), 1),
            ("E::g", 9, Some(1), 1),
            ("E::h", 10, Some(1), 1),
            ("Ä", 12, Some(0), 1),
            ("factory", 13, Some(0), 1),
            ("<closure>", 14, Some(0), 1),
            ("<closure>", 15, Some(1), 1),
            ("<closure>", 16, Some(1), 1),
            ("<closure>", 17, Some(1), 1),
            ("<closure>", 18, Some(1), 1)
        ])
    );
}

#[test]
fn dynamic_construction_and_invoked_closures_do_not_recurse() {
    let source = r#"<?php
class A { static $target = B::class; function __construct(){ new self::$target(); } }
$f = strlen(...);
$f = (function () use (&$f) { return $f("abc"); })();
$f = strlen(...);
$f = (function () use (&$f) { return $f("abc"); })->__invoke();
"#;
    assert_eq!(
        scores(&analyze("dynamic", source)),
        expected(&[
            ("A::__construct", 2, Some(0), 1),
            ("<closure>", 4, Some(0), 1),
            ("<closure>", 6, Some(0), 1)
        ])
    );
}

#[test]
fn property_hooks_are_functions_and_end_their_property() {
    let source = r#"<?php
class A {
    public string $x { get => $this->x ? 1 : 2; }
    public function after($a) { if ($a) { return 1; } }
    public array $y = [1, 2] {
        #[Pure] final get { if ($this->y) { return [1]; } return $this->y; }
        set(array $value) {
            if ($value && $this->y) { $this->y = $value; }
        }
    }
    public $z { &get { return $this->x; } }
    public function last($a) { if ($a) { return 1; } }
    const F = static function () { return 1; };
    public function afterClosure($a) { if ($a) { return 1; } }
}
interface I {
    public string $x { get; set; }
    public function f();
}
function nested() {
    return new class { public int $x { get => 1; } function in($a) { if ($a) {} } };
}
"#;
    assert_eq!(
        scores(&analyze("property_hooks", source)),
        expected(&[
            ("A::$x::get", 3, Some(1), 2),
            ("A::after", 4, Some(1), 2),
            ("A::$y::get", 6, Some(1), 2),
            ("A::$y::set", 7, Some(2), 3),
            ("A::$z::get", 11, Some(0), 1),
            ("A::last", 12, Some(1), 2),
            ("A::afterClosure", 14, Some(1), 2),
            ("nested", 20, Some(2), 1),
            ("class@anonymous::$x::get", 21, None, 1),
            ("class@anonymous::in", 21, None, 2),
        ])
    );
}

#[test]
fn promoted_parameter_hooks_are_functions() {
    let source = r#"<?php
class A {
    public function __construct(
        public ?string $x = null { get => $this->x ? 1 : 2; },
        $f = static function () { return 1; },
        public int $y = 0 { set { if ($value) { $this->y = $value; } } },
    ) { if ($f) {} }
    public function after($a) { if ($a) { return 1; } }
}
"#;
    assert_eq!(
        scores(&analyze("promoted_hooks", source)),
        expected(&[
            ("A::$x::get", 4, Some(1), 2),
            ("A::$y::set", 6, Some(1), 2),
            ("A::__construct", 3, Some(1), 2),
            ("A::after", 8, Some(1), 2),
        ])
    );
}

#[test]
fn a_hook_ends_at_its_closing_brace() {
    let report = analyze(
        "hook_lines",
        "<?php\nclass A {\n  public int $x {\n    get {\n      return 1;\n    }\n    set =>\n      $value;\n  }\n}\n",
    );
    let lines: Vec<_> = report
        .as_array()
        .unwrap()
        .iter()
        .map(|hook| (hook["line"].as_u64(), hook["end_line"].as_u64()))
        .collect();
    assert_eq!(lines, [(Some(4), Some(6)), (Some(7), Some(8))]);
}

#[test]
fn grouping_parentheses_keep_a_recursive_call() {
    let source = "<?php
$f = function () use (&$f) { return ($f)(); };
class Tree {
    public function depth() { return ($this)->depth(); }
    public function safe() { return (($this))?->safe(); }
    public static function make() { return (Tree)::make(); }
    public function __construct() { new (Tree)(); }
}
";
    // A parenthesized class name is a constant holding the class name, so it is not this class.
    assert_eq!(
        scores(&analyze("grouped_calls", source)),
        expected(&[
            ("<closure>", 2, Some(1), 1),
            ("Tree::depth", 4, Some(1), 1),
            ("Tree::safe", 5, Some(1), 1),
            ("Tree::make", 6, Some(0), 1),
            ("Tree::__construct", 7, Some(0), 1),
        ])
    );
}

#[test]
fn a_brace_if_leaves_the_alternative_endif_to_its_parent() {
    let source = "<?php
function u($a) {
    if ($a):
        if ($a) {}
    endif;
}
function after($a) { if ($a) {} }
";
    let report = analyze("endif", source);
    assert_eq!(report.as_array().map(Vec::len), Some(2), "{report}");
    assert_eq!(
        scores(&report),
        expected(&[("u", 2, Some(3), 3), ("after", 7, Some(1), 2)])
    );
}

#[test]
fn partial_application_placeholders_are_not_ternaries() {
    let source = "<?php
function half($a) { return add(?, $a); }
function pair() { return add(?, ?); }
";
    assert_eq!(
        scores(&analyze("partial", source)),
        expected(&[("half", 2, Some(0), 1), ("pair", 3, Some(0), 1)])
    );
}

#[test]
fn for_header_clauses_keep_their_boolean_chains_apart() {
    let source = "<?php
function f($a, $b, $c, $d) { for ($i = $a && $b; $c && $d; $i++) {} }
";
    assert_eq!(
        scores(&analyze("for_clauses", source)),
        expected(&[("f", 2, Some(3), 4)])
    );
}
