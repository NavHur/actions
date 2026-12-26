# Changelog

## Unreleased

- `browser/no-shared-array-mutation` also says what to do with an array that is
  already new: name it, then sort or reverse it as its own statement. Its other
  suggestion, a spread copy, fails `unicorn/no-useless-spread` there
  ([#102](https://github.com/NavHur/actions/issues/102)).
- `max-props/template-ternaries.mjs` leaves out the files an override's
  `excludeFiles` names, as Oxlint does. Before, it applied the override to
  them ([#76](https://github.com/NavHur/actions/issues/76)).
- A leading `!` negates an override's `files` or `excludeFiles` glob that has a
  `/`, as in Oxlint. Before, the command read it as part of the file name.
- The same command fails on a missing path or a directory argument, linked or
  not, with `--git-files` and `--native-lint` too. Before, it skipped the props
  and template checks for a directory or missing path not ending in `.svelte`
  or `.astro`; the others already failed. `--git-files` still checks the files
  you name beside those Git lists.
- Without `--git-files`, the command also fails when given no files. Before, it
  passed without checking any. With `--git-files`, it fails when the current
  directory holds no `.svelte` or `.astro` file, such as a run from the wrong
  folder.
- Without `--native-lint`, the command fails on a named file that is neither
  `.svelte` nor `.astro`, such as a `.tsx` file. Before, it passed without
  checking it ([#112](https://github.com/NavHur/actions/issues/112)).
- The command asks Oxlint which `no-nested-ternary` options each template file
  gets, instead of matching `overrides` itself
  ([#97](https://github.com/NavHur/actions/issues/97)). It now agrees with
  Oxlint on `../` globs, on a `**` inside braces or beside other wildcards, and
  on `./!name`. This adds one Oxlint run for each config that sets
  `acrossFunctions: true`.
- `max-props/template-ternaries.mjs` no longer exports `acrossFunctionsOption`.

## 0.6.0

New exports:

- `browserPreset({ files, excludeFiles })` from the web preset, for code that
  ships to a browser. In those files it reports `toSorted`, `toReversed` and
  `toSpliced`, which Firefox 114 and Chrome 107 to 109 lack, and accepts
  sorting or reversing a spread copy. Nothing changes until a repo loads it.
- `@navhur/oxlint-rules/browser`, the plugin behind it.

Changed rules:

- `no-underscore-dangle` allows `_tag`, and `new-cap` allows `Config.`
  constructors. Effect dictates both names.

## 0.5.1

Changed rules:

- `sveltePreset` no longer sets `svelte/no-inner-declarations`, which crashed
  lint on a script with no `import` or `export`. `no-inner-declarations` from
  the default export still applies.

## 0.5.0

`@navhur/oxlint-rules/web-preset` is now strict, and code that passes 0.4.0
fails it. A repository that takes this version must fix its code in the same
change, so a Dependabot bump from 0.4.0 fails until it does.

- The default export turns on the `correctness`, `suspicious` and `perf`
  categories at `error`, every rule a NavHur web repository had turned on by
  name, and size limits such as `max-statements: 10` and
  `max-lines-per-function: 50`.
- The default export also turns on `guards/no-hand-rolled-sql-escape`.
- New exports: `reactPreset`, `testPreset` and `sveltePreset`. Load
  `reactPreset` to get the React and JSX accessibility rules.
- `typeAwareRules` grows from ten rules to 34.
- `eslint-plugin-svelte` is a new optional peer dependency.
- New rule `codemod/func-style` in `@navhur/oxlint-rules/func-style-codemod`
  rewrites arrow function constants as declarations.

## 0.4.0

New export:

- `@navhur/oxlint-rules/web-preset`: the lint settings NavHur's Vite+ web
  repositories share, as a config for `extends` (default export) and
  `typeAwareRules`. It caps `complexity` at 18, cognitive complexity at 6 and
  props at 8, turns on `no-nested-ternary` with `acrossFunctions: true` and
  `vite-plus/prefer-vite-plus-imports`, and declares `vite-plus` as an
  optional peer dependency. No rule's behavior changed.

## 0.3.0

Changed rules:

- `max-props/template-ternaries.mjs` applies `no-nested-ternary`'s
  `acrossFunctions` to Svelte and Astro markup. It reads the option from the
  rule's entry in the project's oxlint config (the one oxlint finds from the
  project root, or `--native-config PATH`), so a project sets it once. With
  it true, a template conditional inside a function inside another
  conditional is reported, as in scripts. `templateTernaries()` takes
  `{ acrossFunctions }`, default false.
- The companion now reads the effective oxlint config before checking Svelte or
  Astro files, and fails loudly (`Cannot read effective oxlint config`) when
  that config can't load, for example when its `jsPlugins` don't resolve.
- Matching `overrides` in the config apply in order for each file, and without
  `--native-config` each file uses the nearest oxlint config (`.oxlintrc.json`,
  `.oxlintrc.jsonc`, `oxlint.config.ts` or `oxlint.config.mts`) between it and
  the project root.
- `cognitive-complexity` closes three gaps in recursion through method
  receivers ([#41](https://github.com/NavHur/actions/issues/41)):
  - A write to a replacement branch no longer hides recursion through the
    saved branch, so `branch.methods.walk = () => old.walk()` is recursion
    after `root.branch = {...}; root.branch.methods = {}`.
  - A const object-destructuring binding, such as
    `const { branch: writer } = root`, now counts as `root.branch`, so a
    write through it replaces the receiver and the call is no longer
    counted as recursion.
  - Thousands of chained const aliases no longer overflow the plugin's
    stack, which made oxlint report a plugin error instead of a score.

## 0.2.0

The package now holds every local Oxlint rule NavHur's web repositories ran
from their own copies, so each repository can drop its copy and pin this
version.

New exports:

- `no-long-comment` (plugin `comments`): caps a comment at `maxLines` lines of
  prose, default 2; `docsPath` names the directory rationale belongs in.
- `prefer-type-alias` (plugin `types`): reports an `interface` that does not
  need to merge into another declaration.
- `design` (plugin `design`): `native-semantics`, `no-arbitrary-text-size`,
  `no-nested-dialog` and `prefer-radio-for-few-static-options`.
- `guards` (plugin `guards`): `no-hand-rolled-sql-escape`, with an optional
  `helper`, and `no-hand-written-fixture`, which requires `fields` and
  `factory`.
- `anti-slop` (plugin `anti-slop`): the rules of
  [dmmulroy/anti-slop](https://github.com/dmmulroy/anti-slop), vendored as
  plain JavaScript under its MIT license; see `anti-slop/UPSTREAM.md`.
- `svelte-template-complexity`: a command and a `checkSvelteTemplates`
  function that score the functions in Svelte markup with
  `cognitive-complexity` and Oxlint's `complexity`.

Changed rules:

- `cognitive-complexity` detects recursion by binding through the scope
  manager instead of by name, so a shadowed name is no longer recursion and a
  call through an alias, a class or object owner, a computed key or `new` now
  is. It names private methods `#name` and member-assigned functions by their
  key, and a report ends with "Split the branching into smaller named
  functions." Other scores are unchanged.
- `no-nested-ternary` takes `acrossFunctions`, default false: when true, a
  conditional inside a function that sits inside a conditional is reported
  too.
- `max-props` reads a Svelte script after a second byte-order mark at the
  right offset. Before, the Svelte parser's dropped first mark shifted the
  script by one character and the component failed to parse. An Astro
  component whose `Props` is imported is reported on its first statement
  under Oxlint 1.94, not on the frontmatter fence.
- The max-props tables now include every case the consuming repositories
  pinned in their local copies, with this package's result for each one.

The package has no runtime dependencies: the vendored anti-slop rules
drop upstream's `@oxlint/plugins` wrappers, which returned their argument
unchanged. It is tested on Oxlint 1.94.0.
