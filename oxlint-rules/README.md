# @navhur/oxlint-rules

The Oxlint JS plugin rules NavHur repos share, versioned as one package and
published to npm from this directory of NavHur/actions. It also holds the
[web preset](#web-preset), the lint settings the Vite+ web repositories share.

| Import | Plugin name | Rule | Options |
|---|---|---|---|
| `@navhur/oxlint-rules/web-preset` | none, a config | shared lint rules | [Web preset](#web-preset) |
| `@navhur/oxlint-rules/cognitive-complexity` | `pbp` | `cognitive-complexity` | `{ max }`, default 15 |
| `@navhur/oxlint-rules/max-props` | `props` | `max-props` | `{ max }`, default 8 |
| `@navhur/oxlint-rules/nested-ternary` | `nested-conditional` | `no-nested-ternary` | `{ acrossFunctions }`, default false |
| `@navhur/oxlint-rules/no-long-comment` | `comments` | `no-long-comment` | `{ maxLines, docsPath }`, default 2 lines and no path |
| `@navhur/oxlint-rules/prefer-type-alias` | `types` | `prefer-type-alias` | none |
| `@navhur/oxlint-rules/design` | `design` | `native-semantics`, `no-arbitrary-text-size`, `no-nested-dialog`, `prefer-radio-for-few-static-options` | none |
| `@navhur/oxlint-rules/guards` | `guards` | `no-hand-rolled-sql-escape`, `no-hand-written-fixture` | `{ helper }`, optional; `{ fields, factory, minFields, name }`, `fields` and `factory` required, `minFields` default 8 |
| `@navhur/oxlint-rules/anti-slop` | `anti-slop` | Rules from [dmmulroy/anti-slop](https://github.com/dmmulroy/anti-slop), listed in [`anti-slop/index.mjs`](anti-slop/index.mjs); MIT, see [`anti-slop/UPSTREAM.md`](anti-slop/UPSTREAM.md) | `no-runtime-typeof`: `{ allowInTypeGuards }`, default false |
| `@navhur/oxlint-rules/svelte-template-complexity` | none, a command | Scores Svelte markup with `pbp/cognitive-complexity` and `complexity` | `--cognitive`, `--cyclomatic`, defaults 15 and 20 |

- `cognitive-complexity` scores each top-level function, nested functions
  included, per the SonarSource whitepaper v1.7, the same way as the
  `pbp-complexity` scorer in `crates/pbp-complexity`. Both detect recursion
  by binding: a call counts only when it resolves to the function being
  scored, so a shadowed name is not recursion. This rule resolves a call
  through an alias, a class or object owner, a computed key or `new`. The
  crate's [CHANGELOG](https://github.com/NavHur/actions/blob/pbp-complexity-v0.3.0/crates/pbp-complexity/CHANGELOG.md) lists the cases
  it does not resolve yet.
  A report ends with "Split the branching into smaller named functions."
- `max-props` caps the application-defined props of each React, Svelte and Astro
  component. Svelte and Astro props also need the companion CLI,
  `max-props/template-ternaries.mjs`. See [max-props/README.md](max-props/README.md).
- `no-nested-ternary` reports a conditional expression anywhere inside another,
  up to the nearest function. Oxlint's built-in rule checks only direct
  consequent and alternate positions, missing test positions and deeper nests.
  With `acrossFunctions: true` it also reports a conditional inside a function
  that is itself inside a conditional, such as `a ? () => (b ? 1 : 2) : null`.
  The Svelte and Astro companion, `max-props/template-ternaries.mjs`, applies
  the same option to markup. It reads the option from this rule's entry in the
  project's oxlint config, so set it once, in that config.
- `no-long-comment` caps each source comment at `maxLines` lines of prose.
  JSDoc, trailing comments, blank lines, tooling directives (`oxlint-`,
  `@ts-`, ...) and references (`See `, `Ref:`, URLs, issue keys such as
  `ABC-12`) don't count. With `docsPath`, such as `"docs/adr/"`, a line naming
  that path is a reference too, and the report says to extract the rationale
  there.
- `prefer-type-alias` reports an `interface` unless it must merge into another
  declaration: in a `.d.ts` with no imports or exports (a global script), or
  inside `declare global`, `declare module 'name'` or a `declare namespace`.
- `design` checks React JSX: `native-semantics` reports an explicit ARIA
  `role` that has a native element (`role="button"` on a `<div>`), except a
  named listbox of options that carry ids and selection state;
  `no-arbitrary-text-size` reports Tailwind
  `text-[Npx]` and `text-[Nrem]` classes (use the type scale);
  `no-nested-dialog` reports a dialog that opens inside another (`<dialog>`,
  Base UI `Dialog`/`AlertDialog`, or a component named `*Dialog`);
  `prefer-radio-for-few-static-options` reports a `<select>` with 2 or 3
  static options.
- `guards` sends code to a shared helper: `no-hand-rolled-sql-escape` reports
  `.replace`/`.replaceAll` calls that double single quotes (`"'"` or `/'/` to
  `"''"`); `helper` names the helper the report points to. Exempt the
  helper's own file in the lint config.
  `no-hand-written-fixture` reports an object literal that writes out
  `minFields` or more of `fields`, the fields of one fixture type, unless it
  is a direct matcher argument such as `expected` in `expect(actual).toEqual(expected)`.
  The report says to build it with `factory` and names the type when `name` is
  set. Enable it for test files only. Enabled without options, it fails the lint run.
- `svelte-template-complexity` scores the functions written in Svelte markup,
  which Oxlint does not lint: event handlers, functions in attributes,
  `{@const}` declarations, snippet and `each` destructuring defaults. It lints
  each template expression that holds a function as its own file, with the
  script's top-level bindings declared so recursion resolves as it does in
  the component, and reports each finding at its line and column in the
  `.svelte` file. Script blocks are left to Oxlint; nested template ternaries
  are `max-props/template-ternaries.mjs`'s. Run
  `node node_modules/@navhur/oxlint-rules/svelte-template-complexity.mjs
  --cognitive 6 --cyclomatic 18 src` from the project root, with `svelte`
  and `oxlint` installed there (`--oxlint BIN` names another oxlint). It
  exits 0 when every function is within the limits, 1 with findings and 2
  when it cannot check. `checkSvelteTemplates(targets, { cwd, oxlint,
  cognitive, cyclomatic })` returns the same report.

## Web preset

`@navhur/oxlint-rules/web-preset` holds the settings the Vite+ web
repositories share. We test it with `vite-plus` 1.11.1. Its default export
is a lint config for `extends`.

| Rule | Setting |
|---|---|
| `complexity` | `error`, max 18, classic |
| `pbp/cognitive-complexity` | `error`, max 6 |
| `props/max-props` | `error`, max 8 |
| `nested-conditional/no-nested-ternary` | `error`, `acrossFunctions: true` |
| `vite-plus/prefer-vite-plus-imports` | `error` |

`typeAwareRules` is apart so that a fast lint run can leave it out. It sets
`await-thenable`, `no-base-to-string`, `no-floating-promises`,
`no-for-in-array`, `no-misused-promises`, `no-unnecessary-type-assertion`,
`only-throw-error`, `require-await`, `restrict-template-expressions` and
`switch-exhaustiveness-check`, all `typescript/` and `error`.

```ts
// vite.config.ts
import webPreset, { typeAwareRules } from '@navhur/oxlint-rules/web-preset';
import { defineConfig } from 'vite-plus';

const fastLint = process.env.VP_FAST_LINT === '1';

export default defineConfig({
  lint: {
    extends: [webPreset],
    rules: {
      ...(fastLint ? {} : typeAwareRules),
      // The repo's own settings go after, such as options for a preset rule.
    },
    options: { typeAware: !fastLint },
  },
});
```

The repo needs `vite-plus`, and keeps its plugins, categories, ignores,
overrides and framework rules. Its own entry for a preset rule replaces the
preset's whole entry: `'nested-conditional/no-nested-ternary': 'error'` drops
`acrossFunctions`, so restate the options you keep. Remove
`eslint/no-nested-ternary`, which the preset's rule covers.

`extends` here takes config objects, so `vite.config.ts` and
`oxlint.config.ts` can use the preset. `.oxlintrc.json` cannot: it extends
file paths only.

For Svelte or Astro template checks **without `--native-lint`**, keep framework
files in `vp lint` for script checks. The companion
`max-props/template-ternaries.mjs` reads an Oxlint config separately from
`vite.config.ts`. Pass this template-only JSON as `--native-config`.

```json
{
  "jsPlugins": [
    { "name": "nested-conditional", "specifier": "@navhur/oxlint-rules/nested-ternary" }
  ],
  "rules": { "nested-conditional/no-nested-ternary": ["error", { "acrossFunctions": true }] }
}
```

With [`--native-lint`](./max-props/README.md), the companion uses the same
config for scripts and templates. Before excluding framework files from
`vp lint`, supply a complete standalone Oxlint config via `--native-config`
that reproduces the preset and your local plugins, rules and overrides.

## Use

Without the preset, wire the rules one by one:

```jsonc
// .oxlintrc.json, or lint: { ... } in vite.config.ts
"jsPlugins": [
  { "name": "pbp", "specifier": "@navhur/oxlint-rules/cognitive-complexity" },
  { "name": "props", "specifier": "@navhur/oxlint-rules/max-props" },
  { "name": "nested-conditional", "specifier": "@navhur/oxlint-rules/nested-ternary" }
],
"rules": {
  "pbp/cognitive-complexity": ["error", { "max": 6 }],
  "props/max-props": ["error", { "max": 8 }],
  "nested-conditional/no-nested-ternary": "error"
}
```

Pin an exact version. A repo on the [web preset](#web-preset) takes its caps
from there; other repos set them in their lint config.

## The fixtures are the contract

A rule's behavior is what its fixtures say, and a change to a rule ships with
the fixture change that shows it:

- max-props: the tables in `max-props/fixtures*.mjs`, run by
  `make max-props` from the repository root, or
  `node test.mjs "$PWD/node_modules/.bin/oxlint" [PLUGIN_PATH]` from
  `max-props/` after installing its dependencies. They include the tables
  slopsubs and nearwork grew in their vendored copies.
- the export map: `test-package.mjs` packs the package, installs it and runs
  every `exports` specifier and both commands. It lints with the web preset
  through `vp lint` and typechecks a consumer of it.
- no-nested-ternary: `test_nested_ternary.py` here.
- the other rules: `test/<rule>.test.mjs` and their `test/fixtures/`.
- cognitive-complexity: `test/cognitive-complexity.test.mjs`, which checks the
  whitepaper's worked examples, its Appendix C and the recursion cases in
  `test/fixtures/`, and `parity/test_parity.py`, which scores the same probe
  functions with this rule and with `crates/pbp-complexity`.

`make rules` runs the `node:test` suites in `test/` (`node --test`), each
fixture linted by `test/fixture-runner.mjs` with the oxlint installed in
`max-props/`. `make parity` and `make max-props` run the rest.

A consumer that finds a gap adds the case here, not to a local copy. It can run
the installed version against the max-props tables with
`node node_modules/@navhur/oxlint-rules/max-props/test.mjs "$PWD/node_modules/.bin/oxlint"`
(from the consuming project root, with an absolute oxlint path; the Svelte and
Astro fixtures need `svelte` and `@astrojs/compiler-rs` installed there).

[CHANGELOG.md](CHANGELOG.md) lists what each version changed. Versions follow
semver: a change that reports code the previous version passed, or stops
reporting code it reported, is a minor bump while the version is 0.x;
fixture-only and documentation changes are patches.
The repository README's Releases section says how to publish one.
