//! Score Rust functions, parsed with syn.
//!
//! Language mappings:
//! - `if` and `if let` are structural; `else if` is +1 flat, and so is `else`.
//! - `match` is one structural increment; each arm is a cyclomatic decision except a catch-all (`_` or a
//!   bare lowercase binding; `None`, `MAX`, and glob-imported variants count), and an arm guard adds 1 to both
//!   metrics, as Python's `case` does.
//! - `for`, `while`, `while let`, and `loop` are structural and one decision each. `let ... else` is too:
//!   it is an `if` that returns early.
//! - `&&` and `||`: one flat increment per run of like operators in a chain (parentheses don't break it),
//!   one decision per operator.
//! - `?` and `return` are free: early exits, not branches.
//! - `break` and `continue` to a label are +1 flat.
//! - Closures and `fn` items inside a body are nested functions: cognitive folds into the enclosing one,
//!   cyclomatic is their own.
//! - Recursion: a call that resolves to the function itself, counted once per function. A free function's
//!   name reaches it unless a parameter, `let`, pattern, or block item shadows it, and so does an immutable
//!   `let` alias of it or a path to it (`self::name`); a method reaches itself through `self.`, `Self::`, or
//!   its `impl`'s type (in a trait `impl`, only a type the file defines). Imports and type aliases resolve
//!   through the file's modules and blocks. An import from outside the file shadows both namespaces.
//! - Names: `name` for a free function, `Type::name` for an `impl` or `trait` method, `<closure>`.
//!
//! ceiling: a macro's arguments are scored only when they parse as comma-separated expressions (`vec!`,
//! `assert!`, `format!`); `matches!` and other pattern macros are opaque. Parsing each known macro's
//! grammar is the upgrade.

use std::path::Path;

use proc_macro2::Span;
use syn::ext::IdentExt;
use syn::punctuated::Punctuated;
use syn::spanned::Spanned;
use syn::visit::{self, Visit};
use syn::{
    Arm, BinOp, Block, Expr, ExprBinary, ExprCall, ExprClosure, ExprForLoop, ExprIf, ExprLet,
    ExprLoop, ExprMatch, ExprMethodCall, ExprWhile, FnArg, ImplItemFn, ItemFn, ItemImpl, ItemTrait,
    Local, Macro, Pat, Signature, Stmt, Token, TraitItemFn, Type,
};

use crate::scorer::{Function, Scorer, operator_runs};

mod scope;

use scope::{Frame, Owner, ScopeId, Table, type_path};

/// Whether `crate::` can name the items of the file at `path`. Below its package's `src`, only `lib.rs`,
/// `main.rs`, and the programs in `bin` are crate roots; any other file may be one (`build.rs`, `tests/it.rs`,
/// a script). The package is the nearest directory with a `Cargo.toml`; without one, any `src` counts.
fn may_be_crate_root(path: &Path) -> bool {
    let spelled = std::path::absolute(path).expect("a file that was read has an absolute path");
    // Resolve the directory, so a `..` in the spelling cannot hide or fake a `src` ancestor.
    let parent = spelled.parent().expect("a file has a parent");
    // A caller may score source for a file that is not on disk, which leaves only the spelling.
    let directory = parent
        .canonicalize()
        .unwrap_or_else(|_| parent.to_path_buf());
    let absolute = directory.join(spelled.file_name().expect("a file has a name"));
    let directories = || absolute.ancestors().skip(1);
    let source_root = match directories().find(|dir| dir.join("Cargo.toml").is_file()) {
        Some(package) => Some(package.join("src")),
        None => directories()
            .find(|dir| dir.ends_with("src"))
            .map(Path::to_path_buf),
    };
    let below_source = source_root.and_then(|root| absolute.strip_prefix(root).ok());
    below_source.is_none_or(|below| {
        below.starts_with("bin") || below == Path::new("lib.rs") || below == Path::new("main.rs")
    })
}

/// Score the functions of `source`, the text of the file at `path`.
pub fn analyze(source: &str, path: &Path) -> Result<Vec<Function>, String> {
    let file = syn::parse_file(source).map_err(|error| {
        let start = error.span().start();
        format!(
            "SyntaxError: {error} at line {}:{}",
            start.line,
            start.column + 1
        )
    })?;
    let mut walker = Walker {
        names: Table::new(&file.items, may_be_crate_root(path)),
        scope: ScopeId::default(),
        scorer: Scorer::default(),
        owners: Vec::new(),
        frames: Vec::new(),
    };
    walker.visit_file(&file);
    Ok(walker.scorer.functions)
}

struct Walker {
    names: Table,
    /// The module or block being walked.
    scope: ScopeId,
    scorer: Scorer,
    /// The `impl` or `trait` whose methods are being walked, innermost last.
    owners: Vec<(String, Owner)>,
    /// The functions being walked, innermost last, with the bindings their bodies have opened so far.
    frames: Vec<Frame>,
}

fn line(span: Span) -> usize {
    span.start().line
}

fn end_line(span: Span) -> usize {
    span.end().line
}

/// The last path segment of an `impl`'s self type (`Foo` for `Foo<T>`), or `<impl>` for any other type.
fn type_name(ty: &Type) -> String {
    match ty {
        Type::Path(path) => path
            .path
            .segments
            .last()
            .map_or_else(|| "<impl>".to_owned(), |segment| segment.ident.to_string()),
        _ => "<impl>".to_owned(),
    }
}

/// A match arm that takes whatever is left: `_`, a `ref` or `mut` binding, or a bare lowercase binding.
/// An uppercase bare name (`None`, `MAX`, a glob-imported variant) is a variant or constant: a decision.
fn is_catch_all(pat: &Pat) -> bool {
    match pat {
        Pat::Wild(_) => true,
        // `ref` and `mut` only bind. ceiling: any other bare name is told apart by case, since name
        // resolution is out of reach here; a non-conforming uppercase binding or lowercase constant is misread.
        Pat::Ident(binding) if binding.subpat.is_none() => {
            binding.by_ref.is_some()
                || binding.mutability.is_some()
                || !binding.ident.to_string().starts_with(char::is_uppercase)
        }
        _ => false,
    }
}

fn is_boolean(op: &BinOp) -> bool {
    matches!(op, BinOp::And(_) | BinOp::Or(_))
}

/// A boolean chain in source order: its operators (true for `&&`) and the operands between them.
fn flatten<'e>(expr: &'e Expr, operators: &mut Vec<bool>, operands: &mut Vec<&'e Expr>) {
    let expr = peel_parens(expr);
    match expr {
        Expr::Binary(binary) if is_boolean(&binary.op) => {
            flatten(&binary.left, operators, operands);
            operators.push(matches!(binary.op, BinOp::And(_)));
            flatten(&binary.right, operators, operands);
        }
        _ => operands.push(expr),
    }
}

fn peel_parens(mut expr: &Expr) -> &Expr {
    while let Expr::Paren(paren) = expr {
        expr = &paren.expr;
    }
    expr
}

impl Walker {
    fn function(&mut self, signature: &Signature, block: &Block, name: String, mut frame: Frame) {
        let first = line(signature.fn_token.span);
        let last = end_line(block.brace_token.span.close());
        self.scorer.function(name, first, last);
        frame.bind_generics(&signature.generics);
        for input in &signature.inputs {
            if let FnArg::Typed(typed) = input {
                frame.bind_pattern(&typed.pat);
            }
        }
        self.frames.push(frame);
        self.visit_block(block);
        self.frames.pop();
        self.scorer.end_function();
    }

    fn method(&mut self, signature: &Signature, block: &Block) {
        let (owner_name, owner) = self.owners.last().expect("a method is in an impl or trait");
        let name = format!("{owner_name}::{}", signature.ident);
        let own_name = signature.ident.unraw().to_string();
        let frame = Frame::method(&own_name, owner, &self.names, self.scope);
        self.function(signature, block, name, frame);
    }

    /// Run `body` inside a block scope of the innermost function, if any.
    fn scoped(&mut self, body: impl FnOnce(&mut Self)) {
        if let Some(frame) = self.frames.last_mut() {
            frame.open();
        }
        body(self);
        if let Some(frame) = self.frames.last_mut() {
            frame.close();
        }
    }

    fn bind_pattern(&mut self, pat: &Pat) {
        if let Some(frame) = self.frames.last_mut() {
            frame.bind_pattern(pat);
        }
    }

    fn nested(&mut self, body: impl FnOnce(&mut Self)) {
        let region = self.scorer.enter_nesting();
        body(self);
        self.scorer.leave_nesting(region);
    }

    /// An `if` and its `else if` chain: the head is structural, each `else if` and the `else` flat.
    fn if_head(&mut self, node: &ExprIf) {
        self.scorer.structural();
        self.if_rest(node);
    }

    fn else_if(&mut self, node: &ExprIf) {
        self.scorer.fundamental(1);
        self.if_rest(node);
    }

    fn if_rest(&mut self, node: &ExprIf) {
        self.scorer.decision(1);
        self.scoped(|walker| {
            walker.visit_expr(&node.cond);
            walker.nested(|walker| walker.visit_block(&node.then_branch));
        });
        match node.else_branch.as_ref().map(|(_, branch)| &**branch) {
            Some(Expr::If(next)) => self.else_if(next),
            Some(branch) => {
                self.scorer.fundamental(1);
                self.nested(|walker| walker.visit_expr(branch));
            }
            None => {}
        }
    }

    fn match_expr(&mut self, node: &ExprMatch) {
        self.scorer.structural();
        self.visit_expr(&node.expr);
        for arm in &node.arms {
            self.arm(arm);
        }
    }

    /// Patterns are not walked: they hold no control flow.
    fn arm(&mut self, arm: &Arm) {
        if !is_catch_all(&arm.pat) || arm.guard.is_some() {
            self.scorer.decision(1);
        }
        self.scoped(|walker| {
            walker.bind_pattern(&arm.pat);
            if let Some((_, guard)) = &arm.guard {
                walker.scorer.fundamental(1);
                walker.scorer.decision(1);
                walker.visit_expr(guard);
            }
            walker.nested(|walker| walker.visit_expr(&arm.body));
        });
    }

    /// `for`, `while`, `loop`, and `let ... else`: structural, one decision, a nested body. A `for` loop's
    /// `pat` is bound in the body only.
    fn branch(&mut self, head: Option<&Expr>, pat: Option<&Pat>, body: &Block) {
        self.scorer.structural();
        self.scorer.decision(1);
        self.scoped(|walker| {
            if let Some(head) = head {
                walker.visit_expr(head);
            }
            if let Some(pat) = pat {
                walker.bind_pattern(pat);
            }
            walker.nested(|walker| walker.visit_block(body));
        });
    }

    fn boolean_chain(&mut self, node: &ExprBinary) {
        let (mut operators, mut operands) = (Vec::new(), Vec::new());
        flatten(&node.left, &mut operators, &mut operands);
        operators.push(matches!(node.op, BinOp::And(_)));
        flatten(&node.right, &mut operators, &mut operands);
        self.scorer.fundamental(operator_runs(&operators));
        self.scorer.decision(operators.len());
        for operand in operands {
            self.visit_expr(operand);
        }
    }

    fn closure(&mut self, node: &ExprClosure) {
        let span = node.span();
        self.scorer
            .function("<closure>".to_owned(), line(span), end_line(span));
        self.frames.push(Frame::closure(self.scope));
        self.visit_expr(&node.body);
        self.frames.pop();
        self.scorer.end_function();
    }
}

impl<'ast> Visit<'ast> for Walker {
    fn visit_item_mod(&mut self, node: &'ast syn::ItemMod) {
        let name = node.ident.unraw().to_string();
        let Some(module) = self.names.module(self.scope, &name) else {
            return; // `mod name;`: its items are in another file.
        };
        let outer = std::mem::replace(&mut self.scope, module);
        visit::visit_item_mod(self, node);
        self.scope = outer;
    }

    fn visit_item_fn(&mut self, node: &'ast ItemFn) {
        let frame = Frame::function(&node.sig.ident.unraw().to_string(), self.scope);
        self.function(&node.sig, &node.block, node.sig.ident.to_string(), frame);
    }

    fn visit_item_impl(&mut self, node: &'ast ItemImpl) {
        let path = type_path(&node.self_ty);
        let mut owner = Owner::new(&self.names, self.scope, path.as_deref(), &node.generics);
        if node.trait_.is_some() {
            owner.implement_trait();
        }
        self.owners.push((type_name(&node.self_ty), owner));
        visit::visit_item_impl(self, node);
        self.owners.pop();
    }

    fn visit_item_trait(&mut self, node: &'ast ItemTrait) {
        let path = [node.ident.unraw().to_string()];
        let owner = Owner::new(&self.names, self.scope, Some(&path), &node.generics);
        self.owners.push((node.ident.to_string(), owner));
        visit::visit_item_trait(self, node);
        self.owners.pop();
    }

    fn visit_impl_item_fn(&mut self, node: &'ast ImplItemFn) {
        self.method(&node.sig, &node.block);
    }

    fn visit_trait_item_fn(&mut self, node: &'ast TraitItemFn) {
        if let Some(block) = &node.default {
            self.method(&node.sig, block);
        }
    }

    fn visit_expr(&mut self, node: &'ast Expr) {
        match node {
            Expr::If(node) => self.if_head(node),
            Expr::Match(node) => self.match_expr(node),
            Expr::ForLoop(ExprForLoop {
                pat, expr, body, ..
            }) => {
                self.branch(Some(expr), Some(pat), body);
            }
            Expr::While(ExprWhile { cond, body, .. }) => self.branch(Some(cond), None, body),
            Expr::Loop(ExprLoop { body, .. }) => self.branch(None, None, body),
            Expr::Binary(binary) if is_boolean(&binary.op) => self.boolean_chain(binary),
            Expr::Closure(node) => self.closure(node),
            _ => visit::visit_expr(self, node),
        }
    }

    fn visit_expr_break(&mut self, node: &'ast syn::ExprBreak) {
        self.scorer.fundamental(usize::from(node.label.is_some()));
        visit::visit_expr_break(self, node);
    }

    fn visit_expr_continue(&mut self, node: &'ast syn::ExprContinue) {
        self.scorer.fundamental(usize::from(node.label.is_some()));
    }

    fn visit_expr_call(&mut self, node: &'ast ExprCall) {
        if self
            .frames
            .last()
            .is_some_and(|frame| frame.calls_itself(&self.names, &node.func))
        {
            self.scorer.recursive_call();
        }
        visit::visit_expr_call(self, node);
    }

    fn visit_expr_method_call(&mut self, node: &'ast ExprMethodCall) {
        let method = node.method.unraw().to_string();
        if self
            .frames
            .last()
            .is_some_and(|frame| frame.method_calls_itself(&self.names, &node.receiver, &method))
        {
            self.scorer.recursive_call();
        }
        visit::visit_expr_method_call(self, node);
    }

    /// `let` in an `if` or `while` condition: its bindings reach the branch the caller scoped.
    fn visit_expr_let(&mut self, node: &'ast ExprLet) {
        visit::visit_expr_let(self, node);
        self.bind_pattern(&node.pat);
    }

    /// A block's items are in scope across the whole block; each `let` from its statement on.
    fn visit_block(&mut self, node: &'ast Block) {
        let items = node.stmts.iter().filter_map(|stmt| match stmt {
            Stmt::Item(item) => Some(item),
            _ => None,
        });
        let outer = self.scope;
        let block = self.names.block(outer, items);
        self.scope = block.unwrap_or(outer);
        self.scoped(|walker| {
            if let Some((frame, block)) = walker.frames.last_mut().zip(block) {
                frame.bind_items(block);
            }
            visit::visit_block(walker, node);
        });
        self.scope = outer;
    }

    fn visit_local(&mut self, node: &'ast Local) {
        let Some(init) = &node.init else {
            self.bind_pattern(&node.pat);
            return;
        };
        self.visit_expr(&init.expr);
        if let Some((_, diverge)) = &init.diverge {
            let Expr::Block(block) = &**diverge else {
                unreachable!("syn parses a let-else's else as a block");
            };
            self.branch(None, None, &block.block);
        }
        if let Some(frame) = self.frames.last_mut() {
            let value = init.diverge.is_none().then_some(&*init.expr);
            frame.bind_let(&self.names, &node.pat, value);
        }
    }

    fn visit_macro(&mut self, node: &'ast Macro) {
        let arguments = node.parse_body_with(Punctuated::<Expr, Token![,]>::parse_terminated);
        for argument in arguments.iter().flatten() {
            self.visit_expr(argument);
        }
    }
}
