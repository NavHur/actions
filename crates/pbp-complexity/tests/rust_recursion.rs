//! Which calls `pbp-complexity rust` counts as recursion: the ones that resolve to the function they are in.

mod common;

use std::path::Path;
use std::process::Command;

use common::{analyze, expected, run, scores, scratch};
use serde_json::Value;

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

/// The cognitive score of each source's last function, which holds nothing but the calls under test.
fn assert_last_scores(test: &str, cognitive: u64, sources: &[&str]) {
    for source in sources {
        let report = analyze(test, source);
        assert_eq!(last_score(&report), Some(cognitive), "{source}");
    }
}

fn last_score(report: &Value) -> Option<u64> {
    report.as_array()?.last()?["cognitive"].as_u64()
}

#[test]
fn an_unknown_import_shadows_through_a_reimport() {
    assert_last_scores(
        "unknown_import",
        0,
        &[
            "fn f(){use other_crate::f; f()}",
            "use std::mem::drop as other; fn f(){use crate::other as f; f(1)}",
            "fn f(){use other_crate::f as g; {use g as f; f()}}",
        ],
    );
}

#[test]
fn a_grouped_self_import_binds_its_module() {
    assert_last_scores(
        "grouped_self",
        1,
        &[
            "mod m{pub fn f(){use crate::m::{self as n}; n::f()}}",
            "mod m{pub fn f(){use crate::{m::{self as n}}; use n::f as g; g()}}",
            "mod m{pub fn f(){use crate::m::{self}; m::f()}}",
            // `self` imports the type namespace alone, so the function stays visible.
            "fn f(){use other::f::{self}; f()}",
        ],
    );
}

#[test]
fn a_type_only_import_leaves_the_function_visible() {
    assert_last_scores(
        "type_only",
        1,
        &["mod m{pub struct T{}} fn f(){use crate::m::T as f; {use f as again; again()}}"],
    );
}

#[test]
fn an_inner_import_starts_from_an_enclosing_blocks_module_alias() {
    assert_last_scores(
        "enclosing_alias",
        1,
        &[
            "mod m{pub fn f(){use crate::m as n; {use n::f; f()}}}",
            "mod m{pub fn f(){use crate::m as n; {use n::f as n; n()}}}",
        ],
    );
    assert_last_scores(
        "nearer_alias",
        0,
        &[
            "mod o{pub fn f(){}} mod m{pub fn f(){use crate::m as n; {use crate::o as n; use n::f; f()}}}",
        ],
    );
}

#[test]
fn a_bare_reimport_finds_the_nearest_block_item() {
    assert_last_scores(
        "block_item",
        0,
        &["fn f(){{use f as g; g()} const f: fn() = drop_it;}"],
    );
    // The outer `f` is scored: the block's `fn f` takes the call.
    assert_eq!(
        scores(&analyze(
            "block_fn",
            "fn f(){\n fn f(){}\n {use f as g; g()} }"
        ))[&("f".to_owned(), 1)]
            .0,
        Some(0)
    );
    // A `let` is no import target, so the import reaches past it.
    assert_last_scores(
        "block_let",
        1,
        &["fn f(){let f = 1; {use crate::f as g; g()}}"],
    );
}

#[test]
fn a_foreign_declaration_shadows_the_function() {
    assert_last_scores(
        "foreign_declaration",
        0,
        &["fn abort(){extern \"C\" {fn abort();} unsafe {abort()}}"],
    );
}

#[test]
fn module_aliases_and_qualified_paths_reach_the_function() {
    assert_last_scores(
        "qualified",
        1,
        &[
            "mod m{pub fn f(){crate::m::f()}}",
            "mod m{pub fn f(){super::m::f()}}",
            "struct A; type B = A; impl A{fn m(){B::m()}}",
            "type Callback = fn(); fn f(){let a = f as Callback; a()}",
        ],
    );
}

#[test]
fn crate_paths_name_the_file_only_when_it_may_be_the_crate_root() {
    let source = "pub struct A; impl A{fn m(){crate::A::m()}}";
    for (test, cognitive) in [
        ("src/lib", 1),
        ("src/main", 1),
        ("src/bin/tool", 1),
        ("tests/it", 1),
        ("src/guts", 0),
        ("src/guts/main", 0),
    ] {
        assert_last_scores(test, cognitive, &[source]);
    }
}

#[test]
fn a_src_directory_above_the_package_is_not_its_source_root() {
    let source = "pub struct A; impl A{fn m(){crate::A::m()}}";
    for (file, cognitive) in [("tests/it", 1), ("build", 1), ("src/guts", 0)] {
        let path = scratch(&format!("src/package/{file}"), source);
        let package = path.ancestors().nth(file.split('/').count()).unwrap();
        std::fs::write(package.join("Cargo.toml"), "").unwrap();
        assert_eq!(last_score(&run(&path)), Some(cognitive), "{file}");
    }
}

#[test]
fn a_relative_path_finds_the_package_above_the_working_directory() {
    let source = "pub struct A; impl A{fn m(){crate::A::m()}}";
    let path = scratch("src/guts", source);
    let directory = path.parent().unwrap();
    std::fs::write(directory.parent().unwrap().join("Cargo.toml"), "").unwrap();
    assert_eq!(score_from(directory, "guts.rs"), Some(0));
}

#[test]
fn a_relative_path_without_a_package_finds_src_above_the_working_directory() {
    let source = "pub struct A; impl A{fn m(){crate::A::m()}}";
    let path = scratch("src/guts", source);
    let below = path.parent().unwrap().join("sub");
    std::fs::create_dir(&below).unwrap();
    let manifest = path.ancestors().nth(2).unwrap().join("Cargo.toml");
    std::fs::remove_file(&manifest).unwrap();
    assert_eq!(score_from(path.parent().unwrap(), "guts.rs"), Some(0));
    assert_eq!(score_from(&below, "../guts.rs"), Some(0));
    // `..` is resolved first: these two are a crate root and a file outside `src`.
    std::fs::write(path.with_file_name("lib.rs"), source).unwrap();
    assert_eq!(score_from(&below, "../lib.rs"), Some(1));
    std::fs::write(path.parent().unwrap().with_file_name("it.rs"), source).unwrap();
    // Outside `src`, only the package keeps a `src` above the temp directory out.
    std::fs::write(&manifest, "").unwrap();
    assert_eq!(score_from(path.parent().unwrap(), "../it.rs"), Some(1));
}

/// The last score reported for `file`, spelled relative to `directory`.
fn score_from(directory: &Path, file: &str) -> Option<u64> {
    let output = Command::new(env!("CARGO_BIN_EXE_pbp-complexity"))
        .args(["rust", file])
        .current_dir(directory)
        .output()
        .unwrap();
    let report: Value = serde_json::from_slice(&output.stdout).unwrap();
    last_score(&report[file])
}

#[test]
fn an_inherent_impl_reaches_itself_through_its_type_wherever_that_is_declared() {
    assert_last_scores(
        "foreign_inherent_owner",
        1,
        &[
            "use other::A; impl A{fn m(){A::m()}}",
            "use crate::types::A; impl A{fn m(){A::m()}}",
            "use super::*; impl A{fn m(){A::m()}}",
            "impl other::A{fn m(){other::A::m()}}",
            "struct A; mod x { use super::*; impl A{fn m(){A::m()}} }",
        ],
    );
}

#[test]
fn an_impl_for_a_type_defined_elsewhere_forwards_to_its_own_method() {
    assert_last_scores(
        "foreign_owner",
        0,
        &[
            "impl Text for str{fn len(&self){str::len(self)}}",
            "use other::A; impl T for A{fn m(){A::m()}}",
            "impl T for other::A{fn m(){other::A::m()}}",
            "mod other; impl T for other::A{fn m(){other::A::m()}}",
        ],
    );
    assert_last_scores(
        "foreign_owner_self",
        1,
        &[
            "impl T for str{fn m(){Self::m()}}",
            "impl T for &str{fn m(&self){self.m()}}",
            "impl<A> T for A{fn m(){A::m()}}",
        ],
    );
}

#[test]
fn imports_that_depend_on_each_other_still_resolve_quickly() {
    let links: String = (0..14)
        .map(|i| format!("#[cfg(c{i})] use n::m{i} as n;\n"))
        .collect();
    let source = format!("{links}fn n() {{}}\nfn f() {{ n::g(); f() }}\n");
    assert_last_scores("cyclic_imports", 1, &[&source]);
}

#[test]
fn source_is_scored_at_a_path_that_is_not_on_disk() {
    let source = "pub struct A; impl A{fn m(){crate::A::m()}}";
    // Tests run in this package's directory, so the path is a module below its `src`.
    let path = Path::new("src/no-such-directory/guts.rs");
    let functions = pbp_complexity::rust::analyze(source, path).unwrap();
    assert_eq!(functions.last().unwrap().cognitive, Some(0));
}
