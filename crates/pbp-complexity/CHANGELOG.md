# Changelog

## Unreleased

Rust names resolve through one table of the file's modules and blocks, so an
import inside a function follows the same rules as one at the top of the file.
This fixes the five import cases 0.3.0 listed as known limits
([#44](https://github.com/NavHur/actions/issues/44)):

- Re-importing a name whose target is outside the file shadows the function.
- `use m::{self as n};` binds the module.
- An import that has only a type leaves a function of the same name visible.
- An import in an inner block can start from an outer block's module alias.
- A bare re-import finds a `fn` that an enclosing block declares.

The same table changes these Rust scores:

- A call to an `extern` block's function no longer counts when that function
  has the caller's name.
- In a trait `impl` for a type the file doesn't define, `Type::name()` no longer
  counts. It is the type's own method, as in
  `fn len(&self) { str::len(self) }`. `Self::name()` and `self.name()` still
  count, and so does `Type::name()` in an inherent `impl`.
- `crate::` stands for the file only when the file may be a crate root. A file
  below its package's `src` other than `lib.rs`, `main.rs`, and those in `bin`
  is not one. The package is the nearest directory with a `Cargo.toml`; without
  one, any `src` above the file counts.
- A direct `crate::m::f()` or `super::m::f()` counts, as 0.3.0 said it did, and
  so does a call through a module-level `type` alias.

PHP property hooks ([#75](https://github.com/NavHur/actions/issues/75)): a
property with hooks no longer hides the class member after it, which went
unscored. Each hook with a body is scored as a function, `Class::$name::get`.
That includes the hooks on a constructor's promoted parameters.

PHP is scored from the syntax tree of the parser that checks the file, not by a
second parser over its tokens
([#95](https://github.com/NavHur/actions/issues/95)). These names and scores
change:

- `function &name()` is reported as `name`, not `&`, and its recursion counts.
- Methods of `new readonly class` and `new #[Attr] class` are named
  `class@anonymous::name`, not `<closure>`.
- The arguments of `new class(...)` are scored. They were skipped.
- A label no longer hides the statement after it.
- Two boolean chains joined by another operator count as two operator runs:
  `($a && $b) == ($c && $d)`, `($a && $b) . ($c && $d)`, and an assignment
  inside a chain.
- The comma before `=>` in a `match` arm no longer adds a decision.
- `use A\{C, function b}` no longer reports a closure, or the code after it
  twice.
- `break 010`, a legacy octal level, no longer fails the file.
- A parenthesized level, `break (2)` or `continue (2)`, counts like `break 2`.
- A brace `if` that ends an alternative-syntax `if` or `else` no longer takes
  its `endif`, which nested or repeated the code after it.
- The `?` of a partial application, `add(?, $a)`, is no longer scored as a
  ternary.
- Boolean chains in different `for (...)` clauses count as separate operator
  runs.
- A grouped receiver or closure variable, `($this)->walk()` or `($f)()`, counts
  as recursion.

PHP closures in parameter defaults, class constants and property defaults, which
PHP 8.5 allows, are scored
([#101](https://github.com/NavHur/actions/issues/101)). They were left out of
the report. Such a value scores in the scope around its declaration, as a Python
parameter default does, so an `A ?: B` default on a closure counts toward the
function that contains the closure.

A `ParseError` in a file with lone `\r` line endings now names the right line.

Known PHP limit: a `final &get` hook, which is valid PHP 8.4, makes the whole
file fail with a `ParseError`, so none of its functions are scored. The syntax
check's parser, mago-syntax 1.58.2, rejects it.

Known Rust limits: glob imports are not followed. In an `impl From<A> for B`
where the file defines `B`, `B::from(x)` counts even when it calls another
`From` impl.

## 0.3.0

Recursion is detected by binding instead of by name, as `@navhur/oxlint-rules`
0.2.0's `cognitive-complexity` does
([#33](https://github.com/NavHur/actions/issues/33)). A call adds the +1 only
when it resolves to the function it is in. Other scores are unchanged.

- Python follows its scope rules. A parameter, assignment, import, nested
  `def`, `except ... as`, match capture, or comprehension variable with the
  function's name shadows it, and `global` and `nonlocal` are honoured. A
  method reaches itself through its first parameter, unless it is a
  `staticmethod` or rebinds that parameter, and through its class
  (`Walker.walk(self)`). `__init__` and `__new__` also reach themselves through
  a call of the class. A lambda assigned to a name (`fact = lambda n: ...`)
  reaches itself through that name. Before, a bare call matched any function of
  that name, and a method matched only `self.` and `cls.`.
- PHP compares function, method, and class names case-insensitively, as PHP
  does. A function also reaches itself fully qualified (`\App\walk()`) or
  through `namespace\walk()`. A constructor reaches itself through `new self`
  or `new ClassName`. A closure assigned to `$f` that captures `&$f` reaches
  itself through `$f()`.
- Rust skips calls whose name a parameter, `let`, pattern, or block item
  (`fn`, `const`, `static`) shadows at the call. A `use` of an unknown target
  shadows in both namespaces; a same-file import or `type` alias resolves to
  its target, so an import or alias of the function or its owner still
  reaches it. An immutable `let alias = f;` or `let a = f as Callback;`
  counts as `f`. A free function reaches itself as `f()`, `self::f()`,
  `crate::m::f()`, or `super::m::f()`. A method reaches itself through
  `self.m()`, `Self::m()`, or `Owner::m()`, where `Owner` is its `impl` type
  or an alias or import of it.

Over every tracked Python, PHP, and Rust file in NavHur's repositories, no
function's score changed from 0.2.1.

Not ported from the JS rule: receiver paths through object properties
(`a.b.walk = () => a.b.walk()`), which Python and PHP would spell as
attribute-assigned lambdas or closures, and aliases in Python and PHP, which
have no `const`. A qualified PHP name (`Sub\walk()`) goes through `use`
imports, which are not tracked, so it never matches. `new static` in a
constructor is not counted.

Known Rust import limits:

- Re-importing a name from an unknown target (`use other::f;` inside `fn f`)
  does not shadow `f`, so a later `f()` still counts.
- A grouped self rename in a block (`use m::{self as n};`) loses its module
  target.
- A type-only block import hides a module function that is re-imported bare.
- An inner block's value import that depends on an enclosing block's module
  alias is dropped.
- A bare re-import skips a block `fn` that shadows the name.
