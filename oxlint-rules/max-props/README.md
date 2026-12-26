# max-props: canonical oxlint rule for the L1 interface cap

At most 8 application-defined props per UI component (React, Svelte, Astro).

This directory, `oxlint-rules/max-props/` in NavHur/actions, is the canonical
source. The rule ships in the `@navhur/oxlint-rules` package (see
[../README.md](../README.md)), which replaces the vendored copies; a repo that
still vendors the `.ts` modules or the generated `max-props.mjs` cites this path
and the NavHur/actions commit it was copied from in each copy's header. Change
the rule here first.

## Premise: count what you can see

The per-repo copies assumed the rule could decide a component's props syntactically by
reproducing what the TypeScript checker would conclude. Every review round added a
syntactic case on that assumption, and every case uncovered rarer ones: govstructure
merged after 13 rounds with 5 known gaps, all of them type evaluation (what a call
signature returns, discriminant narrowing, nullish intersections). HiveFront ran 10+
rounds and ended up instantiating generic aliases by hand.

The premise was tested directly. Oxlint 1.87 gives JS plugins no type information:
`context.sourceCode.parserServices` is `{}` (its typings say "Oxlint does not offer
any parser services") and `context.languageOptions.parser.parse` throws "not
implemented yet". None of the nine copies uses a type checker; all of them walk the
syntax tree. And the failures cluster: every gap and late review round sits in type
evaluation, none in counting members the file declares.

So this rule does not emulate the checker. It answers in three states:

- **known**: the prop names it can see, counted and reported when above the limit;
- **unknown**: something it would need type evaluation for. It reports the reason
  instead of guessing, at any size;
- **not a component**: skipped.

The test that confirms the premise is `fixtures-unknown.mjs`: each shape that needs
evaluation, govstructure's five gaps included, is reported as unknown with its reason,
and never passes silently. Changing the rule to guess instead (a mutant that reads a
non-element call signature as props) fails those fixtures.

## What is counted

A component's evidence is every place that names its props: the names its props
binding destructures (a rest element excluded), the members of its props type, and
type arguments or annotations that give it a component type. The count is the number
of distinct prop names across that evidence, so `({ a, ...rest }: Local12)` counts 12.
A count above the limit is reported even if some other evidence is unknown; otherwise
an unknown part is reported.

Types are looked up among the module's top-level declarations only (ruling 1); there is
no lexical scope resolution for types.

| Type form | Result |
|---|---|
| Type literal, local `interface`/`type` (exported, `export default`), declaration merging, local `extends` | member names (property and method signatures; index and call signatures do not count) |
| `A & B` | the union of both parts' names |
| `A \| B` | the largest part |
| `Readonly`/`Partial`/`Required`/`NonNullable`, not imported | the argument |
| `Record<'a' \| 'b', T>`, `Pick<T, 'a'>`, `Omit<T, 'a'>` with literal keys | the names they select |
| Imported from a package (`react`, `svelte/elements`, `astro/types`), ambient namespaces (`React.`, `JSX.`, `astroHTML.`, `svelteHTML.`) | 0: not application-defined |
| Imported from the app (a relative path, or a prefixed alias such as `$lib/`, `@/` or `~/`) | unknown. A bare-path alias (`baseUrl`, e.g. `components/types`) looks like a package and counts 0: use a prefixed alias or declare props locally |
| Mapped, conditional, indexed access, `typeof`, `keyof`, `import()` types; type parameters; local generic aliases that use them (`type Id<T> = T`); local namespaces, classes, enums | unknown |
| Any other namespace this module does not import or declare (`App.`, `NodeJS.`) | unknown: import the type or declare it in the module |
| An imported `Readonly`/`Partial`/`Required` under its own name (ruling 5) | unknown: "alias the imported `Readonly` type to distinguish it from the TypeScript utility" |

## Components

| Form | Detected as |
|---|---|
| React, `.tsx`/`.jsx` | `function Card(...)` and `const Card = (...) =>` with a PascalCase name; `memo`/`forwardRef` calls anywhere (declarator, assignment, `export default`), around a function or a module-local function reference such as `memo(inner)`; anonymous `export default function`/arrow |
| Svelte 5 | `let { ... } = $props()` and `let props: Props = $props()` in the instance script |
| Svelte 4 | names bound by `export let` and by `export { a, b }` of `let` bindings in the instance script |
| Astro | `Props` in the frontmatter, and names destructured from `Astro.props` there |

React wrappers are identified by their value binding through oxlint's scope manager
(ruling 3): `import { memo as wrap } from 'react'`, `import * as R`, `import R =
require('react')`, `const wrap = R.memo`, `const { memo: wrap } = R`, and ambient
`React.memo`. A parameter, local function or non-React import named `memo` is not a
wrapper, and a type named `memo` does not shadow the value.

Whether a function is a component is a bounded, module-local three-state classifier
(rulings 10, 11): a PascalCase name or a wrapper says yes; a lowercase name says no; an
anonymous default export is a component when it returns JSX and is unknown otherwise.
An unknown one is still checked, and its report suggests a lowercase name if it is not
a component.

Component types (`memo<T>`, `const Card: T`, `satisfies T`) are classified as a
component type, props, opaque, or unknown (ruling 4):

- React's `FC`, `FunctionComponent`, `ComponentType` and the exotic component types
  (imported, aliased on import, or ambient `React.`), function types, and call
  signatures returning `ReactNode`/`ReactElement`/`JSX.Element`/`null` are component
  types: their props parameter counts, and other members are statics.
- A call signature with any other return type is unknown. This is where govstructure's
  five gaps land.
- A union of component and props types is unknown.
- A type with no call signature is props: `memo<CardProps>` counts `CardProps`.
- An imported non-React type is opaque (ruling 12): `memo<External>` adds nothing, and
  the wrapped function's own evidence counts.
- `typeof inner` is the props of the module-local function `inner`.

## Svelte and Astro script blocks

Oxlint gives plugins block-local Programs without physical script ranges. The
companion CLI instead takes the Svelte instance script or Astro frontmatter
directly from the framework parser, then runs the same max-props rule on an
isolated TypeScript input. Whitespace before the script preserves diagnostic
line numbers. Module scripts, client scripts and script-looking template text
never enter this prop check, regardless of native oxlint visits. Both parsers
are loaded from the project root, directly or through the framework package;
missing parsers and parser errors fail the companion check. The Svelte parser
drops one leading byte-order mark and reports offsets without it, so the script
range is shifted back by it; a file may start with more than one.

## Rulings that are documented limitations

- **Ruling 1, module-only types:** a type declared inside a function is not seen, so a
  function-local `type FC<T>` is treated as an unbound name, not React's `FC`. An unbound component-type annotation is silent
  inside a function and unknown at module scope, except under the ambient namespaces listed above.
- **Ruling 2, Svelte module script:** a `Props` type declared in `<script module>` is
  in another Program. `let props: Props = $props()` in the instance script reports
  `Props` as unknown (`svelte5-module-script-props.svelte`). Parser-based block
  identification does not remove this; declare `Props` in the instance script.
- **Ruling 12, opaque `memo<T>`:** an imported `T` is ignored and the wrapped function's
  own evidence counts (`react-memo-opaque-argument.tsx`).
- **Callable types:** whether a call signature with a non-element return makes a
  component or a props object needs the checker, so it is reported as unknown instead
  of decided. Some copies counted these; here they report at any size.
- **App-imported props types** are unknown, where the copies counted them 0. Declare
  props in the component module, or use a package type.
- Not covered: class components, `React.createElement` components in `.ts`, HOCs other
  than `memo`/`forwardRef`, `.js` files containing JSX, Svelte 4 `$$props`/`$$restProps`.
- Godot scene scripts (the other half of L1) are out of scope here.

## Files and checks

| File | Role |
|---|---|
| `max-props.ts` | Canonical entry. Types from `vite-plus/lint/plugins`. Default export: plugin `props`; named export `maxProps` to merge into an existing plugin. |
| `prop-count.ts` | The known/unknown count of a props type and a binding's evidence. |
| `component-types.ts` | Classifies `memo<T>`, annotation and `satisfies` types (ruling 4). |
| `react-components.ts` | React components, wrappers resolved through the scope manager. |
| `framework-components.ts` | Svelte and Astro component scripts, found with their parsers. |
| `candidates.ts` | Collected components and the report message. |
| `max-props.mjs` | One vendorable file generated by `build.mjs`: the modules concatenated, types stripped, comments kept, oxfmt. Do not edit. |
| `build.mjs` | `node build.mjs OXFMT_BIN` regenerates; `--check` fails when the `.mjs` is stale. |
| `fixtures.mjs`, `fixtures-react.mjs`, `fixtures-frameworks.mjs` | Boundary forms rendered at 8 (no report) and 9 (one report), and shapes never reported. |
| `fixtures-unknown.mjs` | Files with their exact reports: the unknown cases and their reasons. |
| `fixtures-slopsubs*.mjs`, `fixtures-nearwork.mjs` | The tables slopsubs and nearwork grew in their vendored copies, minus entries the other tables hold verbatim. Shapes the rulings above report as unknown are exact reports. |
| `fixtures-govstructure*.mjs`, `fixtures-pnav*.mjs`, `fixtures-hivefront*.mjs`, `fixtures-leetwiz*.mjs`, `fixtures-litequiz*.mjs`, `fixtures-nj-impact.mjs` | The other repos' copies' tables, minus entries the other tables already hold (the same source up to whitespace, or exactly for Astro, whose fences are whitespace-sensitive), each pinning what this rule reports. A form that is not a plain boundary is an exact form, rendered at 9 with its reports: the shapes the rulings report as unknown, and the narrowing cases a copy never reported that this rule counts. |
| `fixture-sources.mjs` | Builders the fixture tables share, and `sourcesOf`/`reporting` for tables generated from a list. |
| `template-ternaries.mjs` | Companion CLI for framework props and template ternaries, including files without scripts. |
| `test.mjs` | `node test.mjs ABSOLUTE_OXLINT_BIN [max-props.mjs\|max-props.ts\|PLUGIN_PATH]` (PLUGIN_PATH resolves from the current directory; the two bare names resolve beside `test.mjs`) writes the fixtures of every `fixtures*.mjs` beside it to a temporary directory and asserts every table: `boundaryForms`, `neverReported`, `boundaryLines`, `exactReports` and `exactForms`. |
| `.oxfmtrc.json` | The oxfmt style `build.mjs` formats the `.mjs` with. |

`make max-props` runs boundary checks, the packed-consumer check `../test-package.mjs`, and `test.mjs` against both plugin
files with the max-props package's oxlint. `make plugin-typecheck` checks the canonical TS
modules with the matching `@oxlint/plugins` types, re-exported by Vite Plus;
`tsconfig.json` maps the Vite Plus import to that package without changing vendored imports.
This directory has its own package and lockfile for the framework fixtures and
typechecking. Run `pnpm install --frozen-lockfile` here before running the checks
(`make max-props plugin-typecheck` from the repository root).
This repository has no oxfmt, so `build.mjs` runs with a consumer repo's:
`node build.mjs <repo>/node_modules/.bin/oxfmt [--check]`.

## Wiring it into a repo

1. Copy the `.ts` modules (TS plugin repos, e.g. isometric-tower-defense) or
   `max-props.mjs` (JS plugin repos, e.g. leetwiz, govstructure's `.js`
   specifiers) into the repo's plugin directory, keeping the header comment
   and adding the NavHur/actions commit it was copied from.
2. Either register it as its own plugin:

   ```jsonc
   // .oxlintrc.json, or lint: { ... } in vite.config.ts
   "jsPlugins": [{ "name": "props", "specifier": "./tools/oxlint/max-props.mjs" }],
   "rules": { "props/max-props": ["error", { "max": 8 }] }
   ```

   For nested ternaries, use the package's `nested-ternary` rule (see `../README.md`),
   not oxlint's weaker built-in `eslint/no-nested-ternary`.

   or merge it into the existing plugin (`rules: { 'cognitive-complexity': ...,
   'max-props': maxProps }`) and enable `pbp/max-props`.
3. Svelte repos need `svelte` and Astro repos `astro` (or `@astrojs/compiler-rs`)
   installed where oxlint runs. Make sure the lint glob reaches `.svelte`/`.astro`
   files; plain `vp lint .` does. The plugin checks React directly; framework props and template ternaries need the companion. Also
   copy `template-ternaries.mjs` and the generated `max-props.mjs` (even in TS
   plugin repos) into the same directory. Run the companion from the project
   root as part of both local lint and CI, passing every framework source file:

   ```sh
   node tools/oxlint/template-ternaries.mjs --native-lint --git-files
   ```

   `--git-files` lists `.svelte` and `.astro` files in the current directory
   and its subdirectories. If Git lists none, the command fails unless you
   name files to check. Without `--native-lint`, naming any
   other kind of file fails, because nothing would check it.

   The companion runs oxlint on component-only TypeScript inputs for max-props and checks
   template ASTs for nested ternaries, resetting nesting at functions unless the
   project's `no-nested-ternary` rule sets `acrossFunctions: true`. It reads that
   option from `--native-config PATH`, or else from the nearest oxlint config
   (`.oxlintrc.json`, `.oxlintrc.jsonc`, `oxlint.config.ts` or `oxlint.config.mts`)
   between each file and the project root. Oxlint itself applies that config's
   `overrides`: the companion lints an empty stub at each file's path with a probe
   rule that reports the option it was given. It defaults
   to `node_modules/.bin/oxlint`, 8 props, and the `props` plugin namespace.
   Pass `--oxlint PATH`, `--max N`, or `--plugin-namespace pbp` (for the merged
   plugin) before `--` to match your project's lint setup. Existing
   rule-specific disable directives keep their registered namespace.
   With `--native-lint`, the companion also runs native oxlint on those files,
   using the project's discovered oxlint configuration (or `--native-config PATH`).
   For Vite Plus, keep the lint settings in a shared standalone oxlint JSON
   configuration, import it into `vite.config.ts` as `lint: lintConfig`, and
   pass its path with `--native-config PATH`. Standalone oxlint does not read
   inline Vite Plus settings; move the entire lint configuration (including
   options and overrides) into that shared file before excluding framework files.
   The synthetic invocation continues to use its own configuration.
   It reconciles unused-disable diagnostics at the original directive location:
   only directives actually used by max-props in the isolated script can cancel
   a native unused report. All other native diagnostics retain their severity,
   including genuinely unused max-props and other rule exceptions. Exclude
   framework files from the separate native lint command (for example, with
   `--ignore-pattern '*.svelte' --ignore-pattern '*.astro'`); keep that command
   unchanged for other files. Do not override unused-directive severity.
4. Port the fixtures as the repo's own test: copy the fixture files and `test.mjs`
   (run with the repo's `node_modules/.bin/oxlint`), or turn the tables into a Vitest
   case beside the repo's existing plugin tests. For framework templates, port
   the CLI regression cases in `test-boundaries.mjs` and `test-template-ternaries.mjs` too.
5. Prove it: one fixture at 9 props must fail the relevant lint command, and the tree must pass. Expect
   new unknown reports where components use app-imported or generic props types.
