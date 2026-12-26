//! `pbp-complexity php` against the probe fixture in parity/fixtures and hand-written sources.

mod php_common;

use std::path::PathBuf;

use php_common::{analyze, expected, run, scores};
use serde_json::Value;

fn error(report: &Value) -> &str {
    report["error"]
        .as_str()
        .unwrap_or_else(|| panic!("not rejected: {report}"))
}

/// Each function's name, first line and last line, in the report's order.
fn spans(report: &Value) -> Vec<(&str, u64, u64)> {
    let functions = report.as_array().expect("functions");
    let number = |function: &Value, key: &str| function[key].as_u64().unwrap();
    functions
        .iter()
        .map(|function| {
            let name = function["name"].as_str().unwrap();
            (name, number(function, "line"), number(function, "end_line"))
        })
        .collect()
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
            ("<closure>", 13, Some(0), 1),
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
            ("<closure>", 5, Some(0), 1),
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
    assert_eq!(spans(&report), [("A::$x::get", 4, 6), ("A::$x::set", 7, 8)]);
}

#[test]
fn a_function_ends_at_its_last_line() {
    let report = analyze(
        "end_lines",
        "<?php
function f($a) {
    $g = function () {
        return 1;
    };
    $h = fn($b) =>
        $b;
}

abstract class A {
    abstract function none();
    function m(
        $a
    ) { return $a; }
}
",
    );
    assert_eq!(
        spans(&report),
        [
            ("f", 2, 8),
            ("<closure>", 3, 5),
            ("<arrow>", 6, 7),
            ("A::m", 12, 14)
        ]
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

#[test]
fn closures_in_constant_expressions_are_scored() {
    let source = "<?php
class Rules {
    const A = 1, CHECK = static function ($a) { if ($a) {} };
    public $check = static function ($a) { if ($a) {} };
    public $hooked = static function ($a) { if ($a) {} } { get => 1; }
    function run($check = static function ($a) { if ($a) {} }) {}
}
interface Runs {
    function run($check = static function ($a) { if ($a) {} });
}
function run($check = static function ($a) { if ($a) {} }) {}
";
    assert_eq!(
        scores(&analyze("constant_closures", source)),
        expected(&[
            ("<closure>", 3, Some(1), 2),
            ("<closure>", 4, Some(1), 2),
            ("<closure>", 5, Some(1), 2),
            ("Rules::$hooked::get", 5, Some(0), 1),
            ("<closure>", 6, Some(1), 2),
            ("Rules::run", 6, Some(0), 1),
            ("<closure>", 9, Some(1), 2),
            ("<closure>", 11, Some(1), 2),
            ("run", 11, Some(0), 1),
        ])
    );
}

#[test]
fn defaults_score_in_the_scope_around_the_declaration() {
    let source = "<?php
function own($a = A ?: B) {}
function closure() {
    return function ($a = A ?: B) {};
}
function arrow() {
    return fn ($a = A ? B : C) => $a;
}
function anonymous() {
    return new class { public $a = A ? B : C; };
}
";
    assert_eq!(
        scores(&analyze("default_scope", source)),
        expected(&[
            ("own", 2, Some(0), 1),
            ("closure", 3, Some(0), 2),
            ("<closure>", 4, None, 1),
            ("arrow", 6, Some(1), 2),
            ("<arrow>", 7, None, 1),
            ("anonymous", 9, Some(1), 2),
        ])
    );
}

#[test]
fn attributes_and_enum_case_values_are_not_scored() {
    let source = "<?php
function outer() {
    class A {
        #[Attr(static function ($a) { if ($a) {} })] const C = 1;
        #[Attr(X ?: Y)] public $p;
    }
    enum E: int { case B = X ?: Y; case F = X && Y ? 1 : 2; }
}
";
    assert_eq!(
        scores(&analyze("unscored", source)),
        expected(&[("outer", 2, Some(0), 1)])
    );
}
