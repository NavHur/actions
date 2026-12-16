//! `pbp-complexity rust` against the probe fixture in parity/fixtures and hand-scored sources under the mappings in
//! src/rust.rs, and the dispatch shapes the NavHur limits (cognitive 6, cyclomatic 18) were chosen around.

use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::process::Command;

use serde_json::Value;

/// (cognitive, cyclomatic) keyed by (name, line); cognitive is None for nested functions.
type Scores = BTreeMap<(String, u64), (Option<u64>, u64)>;

fn run(path: &Path) -> Value {
    let output = Command::new(env!("CARGO_BIN_EXE_pbp-complexity"))
        .arg("rust")
        .arg(path)
        .output()
        .expect("run pbp-complexity");
    assert!(output.status.success(), "{output:?}");
    let report: Value = serde_json::from_slice(&output.stdout).expect("JSON report");
    report[path.to_str().unwrap()].clone()
}

/// Write `source` to a scratch file named for the test, and report on it.
fn analyze(test: &str, source: &str) -> Value {
    let directory = std::env::temp_dir().join(format!("pbp-rust-{}", std::process::id()));
    std::fs::create_dir_all(&directory).unwrap();
    let path = directory.join(format!("{test}.rs"));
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

#[test]
fn probe_fixture_scores() {
    let fixture: PathBuf = [env!("CARGO_MANIFEST_DIR"), "../../parity/fixtures/probe.rs"]
        .iter()
        .collect();
    assert_eq!(
        scores(&run(&fixture)),
        expected(&[
            // Python's pick, with let-else for try: and an if-else expression for the ternary.
            ("pick", 1, Some(15), 10),
            ("a1", 17, Some(2), 4),
            ("a8", 18, Some(3), 4),
            ("a9", 19, Some(3), 1),
            ("<closure>", 19, None, 2),
            ("a10", 20, Some(2), 4),
            ("a11", 21, Some(11), 5),
            ("a12", 30, Some(0), 1),
            ("a13", 31, Some(3), 2),
            ("a14", 32, Some(4), 4),
            ("K::m", 35, Some(3), 2),
            ("T::d", 38, Some(1), 1),
            ("outer", 40, Some(1), 1),
            ("inner", 40, None, 2),
            ("a15", 41, Some(1), 1),
            ("<closure>", 41, None, 2),
            ("a16", 42, Some(0), 1),
            ("a17", 43, Some(4), 4),
        ])
    );
}

#[test]
fn a_flat_enum_dispatch_is_one_cognitive_and_one_decision_per_arm() {
    let arms: String = (0..17)
        .map(|n| format!("        E::V{n} => {n},\n"))
        .collect();
    let source = format!("fn f(e: E) -> u8 {{\n    match e {{\n{arms}    }}\n}}\n");
    assert_eq!(
        scores(&analyze("dispatch", &source)),
        expected(&[("f", 1, Some(1), 18)])
    );
}

#[test]
fn or_patterns_are_one_arm_and_catch_all_arms_are_free() {
    let source = "fn f(x: u8) -> u8 {\n    match x {\n        1 | 2 => 0,\n        n @ 3..=9 => n,\n        \
                  other => other,\n    }\n}\nfn g(x: u8) -> u8 { match x { 1 => 1, _ => 0 } }\n";
    assert_eq!(
        scores(&analyze("arms", source)),
        expected(&[("f", 1, Some(1), 3), ("g", 8, Some(1), 2)])
    );
}

/// Score `match` arms over `x` inside `fn f`, returning f's cyclomatic.
fn match_cyclomatic(test: &str, arms: &str) -> u64 {
    let source = format!("fn f(x: u8) -> u8 {{\n    match x {{\n{arms}    }}\n}}\n");
    scores(&analyze(test, &source))
        .into_values()
        .next()
        .expect("one function")
        .1
}

#[test]
fn glob_imported_variants_score_like_full_paths() {
    let arm = |prefix: &str| -> String {
        ["A", "B", "C", "D"]
            .iter()
            .map(|name| format!("        {prefix}{name} => 0,\n"))
            .collect()
    };
    let bare = match_cyclomatic("glob_bare", &arm(""));
    assert_eq!(bare, 5);
    assert_eq!(bare, match_cyclomatic("glob_full", &arm("Kind::")));
}

#[test]
fn a_none_or_constant_arm_is_a_decision() {
    assert_eq!(
        match_cyclomatic("none_arm", "        None => 0,\n        _ => 1,\n"),
        2
    );
    assert_eq!(
        match_cyclomatic("const_arm", "        MAX => 0,\n        _ => 1,\n"),
        2
    );
    assert_eq!(
        match_cyclomatic("none_or", "        None | Some(_) => 0,\n"),
        2
    );
}

#[test]
fn lowercase_bindings_and_wildcards_stay_free() {
    assert_eq!(match_cyclomatic("lower", "        other => 0,\n"), 1);
    assert_eq!(
        match_cyclomatic("mut_ref", "        ref mut other => 0,\n"),
        1
    );
    assert_eq!(match_cyclomatic("wild", "        _ => 0,\n"), 1);
    assert_eq!(match_cyclomatic("ref_upper", "        ref Rest => 0,\n"), 1);
    assert_eq!(match_cyclomatic("mut_upper", "        mut Rest => 0,\n"), 1);
}

#[test]
fn question_marks_are_free_and_nesting_follows_closures() {
    let source = "fn f(a: Option<u8>) -> Option<u8> {\n    let b = a?;\n    let g = |x: u8| {\n        \
                  if x > 0 { 1 } else { 0 }\n    };\n    Some(g(b)?)\n}\n";
    assert_eq!(
        scores(&analyze("question", source)),
        expected(&[("f", 1, Some(3), 1), ("<closure>", 3, None, 2)])
    );
}

/// Score `fn f(..) -> bool { <expr> }` and return (cognitive, cyclomatic).
fn condition_score(test: &str, condition: &str) -> (Option<u64>, u64) {
    let source = format!("fn f(a: bool, b: bool, c: bool) -> bool {{\n    {condition}\n}}\n");
    scores(&analyze(test, &source))[&("f".to_owned(), 1)]
}

#[test]
fn extra_parentheses_do_not_split_a_boolean_run() {
    // One run of `&&` is cognitive 1 and adds two decisions, however it is parenthesized.
    for (n, condition) in [
        "a && b && c",
        "a && (b && c)",
        "a && ((b && c))",
        "(((a && b))) && c",
    ]
    .into_iter()
    .enumerate()
    {
        assert_eq!(
            condition_score(&format!("and{n}"), condition),
            (Some(1), 3),
            "{condition}"
        );
    }
    for (n, condition) in ["a || b || c", "a || (b || c)", "a || ((b || c))"]
        .into_iter()
        .enumerate()
    {
        assert_eq!(
            condition_score(&format!("or{n}"), condition),
            (Some(1), 3),
            "{condition}"
        );
    }
}

#[test]
fn extra_parentheses_keep_a_mixed_run_split_once() {
    // `&&` then `||` is two runs: cognitive 2.
    for (n, condition) in ["a && (b || c)", "a && ((b || c))", "a && (((b || c)))"]
        .into_iter()
        .enumerate()
    {
        assert_eq!(
            condition_score(&format!("mixed{n}"), condition),
            (Some(2), 3),
            "{condition}"
        );
    }
}

#[test]
fn a_parenthesized_non_boolean_operand_is_one_operand() {
    assert_eq!(condition_score("operand", "a && ((b == c))"), (Some(1), 2));
}

#[test]
fn a_file_that_does_not_parse_reports_its_error() {
    let report = analyze("broken", "fn broken( {\n");
    let message = report["error"].as_str().expect("an error");
    assert!(message.starts_with("SyntaxError: "), "{message}");
}

#[test]
fn recursion_follows_the_binding_a_call_resolves_to() {
    let source = "\
fn direct(n: u32) -> u32 { direct(n) }
fn parameter(parameter: fn()) { parameter() }
fn local(other: fn()) { let local = other; local() }
fn block(other: fn()) { { let block = other; block(); } block(); }
fn later(other: fn()) { later(); let later = other; later(); }
fn init() -> u8 { let init = init(); init }
fn item() {
    fn item() {}
    item();
}
fn hoisted() {
    hoisted();
    fn hoisted() {}
}
fn pattern(o: Option<fn()>) { if let Some(pattern) = o { pattern() } }
fn arm(o: Option<fn()>) { match o { Some(arm) => arm(), None => () } }
fn guard(o: Option<fn()>) { if let Some(guard) = o {} guard(); }
fn let_else(o: Option<fn()>) { let Some(let_else) = o else { let_else(); return; }; let_else(); }
fn closure_param() { let _c = |closure_param: u8| closure_param; closure_param(); }
fn imported() { use other::imported; imported() }
fn module() { self::module() }
fn outer() {
    fn helper() { self::helper() }
}
";
    assert_eq!(
        scores(&analyze("bindings", source)),
        expected(&[
            ("direct", 1, Some(1), 1),
            ("parameter", 2, Some(0), 1),
            ("local", 3, Some(0), 1),
            ("block", 4, Some(1), 1),
            ("later", 5, Some(1), 1),
            ("init", 6, Some(1), 1),
            ("item", 7, Some(0), 1),
            ("item", 8, None, 1),
            ("hoisted", 11, Some(0), 1),
            ("hoisted", 13, None, 1),
            ("pattern", 15, Some(1), 2),
            ("arm", 16, Some(1), 3),
            ("guard", 17, Some(2), 2),
            ("let_else", 18, Some(2), 2),
            ("closure_param", 19, Some(1), 1),
            ("<closure>", 19, None, 1),
            ("imported", 20, Some(0), 1),
            ("module", 21, Some(1), 1),
            ("outer", 22, Some(0), 1),
            ("helper", 23, None, 1),
        ])
    );
}

#[test]
fn recursion_follows_immutable_aliases_only() {
    let source = "\
fn alias() { let first = alias; let second = first; second() }
fn mutable(other: fn()) { let mut m = mutable; m = other; m() }
fn shadowed(other: fn()) { let a = shadowed; { let a = other; a(); } }
";
    assert_eq!(
        scores(&analyze("aliases", source)),
        expected(&[
            ("alias", 1, Some(1), 1),
            ("mutable", 2, Some(0), 1),
            ("shadowed", 3, Some(0), 1),
        ])
    );
}

#[test]
fn methods_recurse_through_self_and_their_owner_only() {
    let source = "\
struct W;
impl W {
    fn walk(&self) { self.walk() }
    fn assoc() { Self::assoc() }
    fn owner() { W::owner() }
    fn bare() { bare() }
    fn module() { self::module() }
    fn other(&self, w: &W) { w.other(&W) }
}
";
    assert_eq!(
        scores(&analyze("methods", source)),
        expected(&[
            ("W::walk", 3, Some(1), 1),
            ("W::assoc", 4, Some(1), 1),
            ("W::owner", 5, Some(1), 1),
            ("W::bare", 6, Some(0), 1),
            ("W::module", 7, Some(0), 1),
            ("W::other", 8, Some(0), 1),
        ])
    );
}

#[test]
fn recursion_respects_path_syntax_and_item_containers() {
    let source = "fn f(){(f)()}
fn g<T>(){let a=g::<T>;a()}
fn x(r#x:fn()){x()}
fn h(){r#h()}
fn a(){let b=self::a;b()}
fn c(){let b=c as fn();b()}
fn q(){mod sub {fn inner(){self::inner()}}}
struct A;
impl A {fn m(){
struct A; impl A {fn m(){}}
A::m()}
fn other(&self){(self).other()}}
macro_rules! p { ($e:expr) => { Some(_) } }
fn probe(v: Option<i32>) { if let p!(if true {1} else {2}) = v {} }
";
    assert_eq!(
        scores(&analyze("paths", source)),
        expected(&[
            ("f", 1, Some(1), 1),
            ("g", 2, Some(1), 1),
            ("x", 3, Some(0), 1),
            ("h", 4, Some(1), 1),
            ("a", 5, Some(1), 1),
            ("c", 6, Some(1), 1),
            ("q", 7, Some(1), 1),
            ("inner", 7, None, 1),
            ("A::m", 9, Some(0), 1),
            ("A::m", 10, None, 1),
            ("A::other", 12, Some(1), 1),
            ("probe", 14, Some(3), 3)
        ])
    );
}

#[test]
fn method_type_parameter_shadows_owner() {
    let source = "trait Other { fn m(); } struct A; impl A { fn m<A: Other>() { A::m() } }";
    assert_eq!(
        scores(&analyze("generic", source)),
        expected(&[("A::m", 1, Some(0), 1)])
    );
}

#[test]
fn local_imports_and_type_aliases_preserve_identity() {
    let source = "struct A {}
fn helper(){}
impl A {
fn n(){use crate::helper as A; A(); A::n()}
fn r(){use crate::A; A::r()}
fn q(){type A = crate::A; A::q()}
fn s(){use elsewhere::A; A::s()}
}
fn f(){type Callback=fn();let a=f as Callback;a()}";
    assert_eq!(
        scores(&analyze("aliases", source)),
        expected(&[
            ("helper", 2, Some(0), 1),
            ("A::n", 4, Some(1), 1),
            ("A::r", 5, Some(1), 1),
            ("A::q", 6, Some(1), 1),
            ("A::s", 7, Some(0), 1),
            ("f", 9, Some(1), 1)
        ])
    );
}

#[test]
fn imports_resolve_in_each_namespace() {
    let source = "struct A {}
mod other {pub struct A {}}
impl A { fn z(){} fn q(){type B=A; B::q()} }
impl other::A {fn z(){use crate::A; A::z()}}
fn helper(){}
mod child {struct X {} impl X {fn m(){use super::helper as X; X::m()}}}
fn h(){use crate::A as h; h()}
fn f(){use crate::f as again; again()}
fn g(x:i32){type Callback<T>=fn(T);let a=g as Callback<i32>;a(x)}";
    assert_eq!(
        scores(&analyze("namespaces", source)),
        expected(&[
            ("A::z", 3, Some(0), 1),
            ("A::q", 3, Some(1), 1),
            ("A::z", 4, Some(0), 1),
            ("helper", 5, Some(0), 1),
            ("X::m", 6, Some(1), 1),
            ("h", 7, Some(1), 1),
            ("f", 8, Some(1), 1),
            ("g", 9, Some(1), 1)
        ])
    );
}

#[test]
fn owners_follow_module_imports_and_block_shadowing() {
    let source = "struct A; impl A {fn z(){}}
mod other {pub struct A;} impl other::A {fn z(){A::z()}}
impl A {fn q(){type B=A; struct A; impl A {fn q(){}} B::q()}}
mod b {pub struct B;} use b::B; impl B {fn r(){use crate::b::B as C; C::r()}}";
    let report = analyze("owner_paths", source);
    assert_eq!(report[1]["cognitive"], 0);
    assert_eq!(report[2]["cognitive"], 0);
    assert_eq!(report[4]["cognitive"], 1);
}

#[test]
fn recursive_calls_follow_namespace_and_alias_dependencies() {
    for source in [
        "mod m{pub fn f(){use crate::m as renamed; use renamed::f as renamed; renamed()}}",
        "mod m{pub fn f(){use crate::renamed as again; again()}} use m as renamed; use renamed::f as renamed;",
        "mod m{pub fn f(){use other::f as again; use renamed as other; use crate::m as renamed; again()}}",
        "mod m{pub fn f(){use g as again; use crate::m::f as g; again()}}",
        "use std::mem::drop as other; fn f(){use crate::other as f; f(1)}",
        "mod m{pub fn f(){use crate::m as renamed; use renamed::f as again; again()}}",
        "mod m{pub struct A;} impl m::A{fn z(){use renamed::A as B; use crate::m as renamed; B::z()}}",
        "mod m{pub fn f(){use crate::m as renamed; {use renamed::f as again; again()}}}",
        "mod m{pub fn f(){use crate::m as again; again()}} use m::f as m;",
        "mod m{pub struct A{}} mod n{pub fn f(){}} use n::f as g; use m::A; use g as A; impl m::A{fn z(){A::z()}}",
        "mod m{pub struct F{}} use m::F as f; fn f(){use crate::f as again; again()}",
        "mod m{pub struct A;} use m as renamed; use m::A; impl renamed::A {fn z(){A::z()}}",
        "mod m{pub struct A;} use renamed::A; use m as renamed; impl renamed::A {fn z(){A::z()}}",
        "mod m{pub struct F{}} use m as renamed; use renamed::F as f; fn f(){use crate::f as again; again()}",
        "mod m{pub fn f(){use crate::renamed::f as again; again()}} use m as renamed;",
        "mod m{pub struct A;} impl m::A{fn z(){use crate::m as renamed; type B=renamed::A; B::z()}}",
        "struct A; impl A {fn q(){type B=C; type C=A; B::q()}}",
        "mod m{pub struct A{}} use m::A; mod other{pub fn A(){}} use other::A; impl m::A {fn z(){A::z()}}",
    ] {
        let rows = analyze("namespace_dependencies", source);
        assert_eq!(
            rows.as_array().unwrap().last().unwrap()["cognitive"],
            1,
            "{source}"
        );
    }
}

#[test]
fn block_module_rename_shadows_file_import() {
    let source = "mod m{pub struct A;} mod n{pub struct A; impl A{pub fn z(){}}} use m as renamed; impl m::A{fn z(){use crate::n as renamed; type B=renamed::A; B::z()}}";
    assert_eq!(analyze("block_module", source)[1]["cognitive"], 0);
}
