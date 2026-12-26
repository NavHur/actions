//! Which calls `pbp-complexity php` counts as recursion: the ones that resolve to the function they are in.

mod php_common;

use php_common::{analyze, expected, scores};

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
fn new_self_in_a_nested_class_default_names_that_class() {
    let source = "<?php
class A { function __construct() { new class { function f($x = new self) {} }; } }
class B { function __construct() { class In { function __construct($x = new self) {} } } }
class C { function __construct() { new class { function f($x = new C) {} }; } }
class D { function __construct() { new class {}; new self; } }
class E { function __construct() { new class(new self) {}; } }
";
    assert_eq!(
        scores(&analyze("nested_self", source)),
        expected(&[
            ("class@anonymous::f", 2, None, 1),
            ("A::__construct", 2, Some(0), 1),
            ("In::__construct", 3, None, 1),
            ("B::__construct", 3, Some(0), 1),
            ("class@anonymous::f", 4, None, 1),
            ("C::__construct", 4, Some(1), 1),
            ("D::__construct", 5, Some(1), 1),
            ("E::__construct", 6, Some(1), 1),
        ])
    );
}

#[test]
fn self_relative_calls_in_a_nested_class_default_name_that_class() {
    let source = "<?php
class A { static function g() { new class { function f($x = self::g()) {} }; } }
class B { static function g() { new class { function f($x = static::g()) {} }; } }
class C { function g() { new class { function f($x = $this->g()) {} }; } }
class D { function g() { class In { function f($x = $this?->g()) {} } } }
class E { static function g() { new class { function f($x = E::g()) {} }; } }
class F { static function g() { new class(self::g()) {}; } }
class G { static function g() { new class(static::g()) {}; } }
class H { function g() { new class($this->g()) {}; } }
";
    assert_eq!(
        scores(&analyze("nested_calls", source)),
        expected(&[
            ("class@anonymous::f", 2, None, 1),
            ("A::g", 2, Some(0), 1),
            ("class@anonymous::f", 3, None, 1),
            ("B::g", 3, Some(0), 1),
            ("class@anonymous::f", 4, None, 1),
            ("C::g", 4, Some(0), 1),
            ("In::f", 5, None, 1),
            ("D::g", 5, Some(0), 1),
            ("class@anonymous::f", 6, None, 1),
            ("E::g", 6, Some(1), 1),
            ("F::g", 7, Some(1), 1),
            ("G::g", 8, Some(1), 1),
            ("H::g", 9, Some(1), 1),
        ])
    );
}
