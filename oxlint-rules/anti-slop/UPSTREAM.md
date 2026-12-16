# Upstream provenance

This directory vendors the Oxlint plugin assets from
[`dmmulroy/anti-slop`](https://github.com/dmmulroy/anti-slop).

- Upstream revision: `6d538555cb151d4121ed51a27db81890eacf8ae9`
- Upstream path: `skills/install-anti-slop/assets/anti-slop`
- License: MIT, reproduced in [`LICENSE`](LICENSE)

The optional Effect rules are not vendored. Their constructor-name convention
cannot distinguish Effect services from ordinary project-local factory
functions.

## Local changes

The code came here from the copies vendored in NavHur's web repos, which
refactored it to fit cognitive complexity 6 and cyclomatic complexity 18 per
function. Local changes also correct alias resolution across lexical scopes
and bind generic arguments in the scope where they were written.

- Deliberate behavior change: `no-module-mocking` also treats `vi` imported
  from `vite-plus/test` as Vitest's, so `vi.mock` there is reported.
- Refactored rules: `no-known-value-widening`, `no-module-mocking`,
  `no-object-parameters`, `no-unknown-parameters`, `no-unknown-returns`,
  `no-unknown-type-aliases`, `no-unsafe-dictionary-type`,
  `no-widen-then-assert` and `require-safety-comment-for-type-assertion`. The
  other rules are unchanged.
- Both parameter rules share annotation traversal. They share visitor
  registration with the return rule via `shared/parameters`.
- The mocking and widening rules and `shared/reflect-method` use
  `shared/scope`. Assertion and dictionary checks share type reference
  names through `shared/type-environment`.
- `shared/dictionary-types` is split into `type-environment`,
  `dictionary-types`, `widening-target` and `known-evidence`.
- `shared/type-aliases` is new. `no-object-parameters`, `no-unknown-returns`
  and `no-unknown-type-aliases` share it.
- `shared/lexical-type-parameters` is refactored.
- `no-widen-then-assert` uses `shared/assertion-type-comparison` for broad
  type classification and assertion narrowing checks.

This package ships the plugin as JavaScript, because Node does not strip types
from files under `node_modules`:

- Each `.ts` file was converted once to `.mjs` by type stripping, then
  formatted. Edit the `.mjs` files directly.
- The `defineRule` and `eslintCompatPlugin` wrappers from `@oxlint/plugins` are
  gone. Oxlint runs `createOnce` rules without them, so the package has no
  runtime dependency.

Fixtures under `test/fixtures/anti-slop` pin each rule's behavior, one file per
rule; `test/anti-slop.test.mjs` runs them through Oxlint. A `// bad <detail>`
line must report a message containing `<detail>`, and no other line may report.
