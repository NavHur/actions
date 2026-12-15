// Adopted from NavHur/nj-impact (930d653), less entries the other tables hold:
//   apps/web/scripts/max-props-fixtures.mjs
// Each entry pins what this rule reports, which may differ from what that repo expected.
import { names, svelte } from './fixture-sources.mjs'

const legacyExportLets = (n) =>
  `export let ${names(n)
    .map((name) => `${name} = 1`)
    .join(', ')};`

export const boundaryForms = {
  'svelte4-array-export-let.svelte': (n) =>
    svelte(
      `  export let [${names(n).join(', ')}] = [${names(n)
        .map(() => '1')
        .join(', ')}]`,
    ),
  'svelte4-export-let-with-module.svelte': (n) =>
    `${svelte(
      names(n)
        .map((name) => `export let ${name}: string`)
        .join('\n'),
    )}
<script module>export let ${names(9, 'local')
      .map((name) => `${name} = 1`)
      .join(', ')};</script>\n`,
  'svelte4-bom-export-let.svelte': (n) => `\uFEFF${svelte(legacyExportLets(n))}`,
  'svelte4-double-bom-export-let.svelte': (n) => `\uFEFF\uFEFF${svelte(legacyExportLets(n))}`,
  'svelte4-identical-module-first.svelte': (n) =>
    `<script module>${legacyExportLets(n)}</script>\n<script>${legacyExportLets(n)}</script>\n<p>{p1}</p>\n`,
  'svelte4-identical-instance-first.svelte': (n) =>
    `<script>${legacyExportLets(n)}</script>\n<script module>${legacyExportLets(n)}</script>\n<p>{p1}</p>\n`,
}

export const neverReported = {
  'svelte-module-only-exports.svelte': `<script module>export let ${names(9)
    .map((name) => `${name} = 1`)
    .join(', ')};</script>\n<p>component</p>\n`,
  'svelte-module-exports-with-rune.svelte': `<script context="module">\n${names(9)
    .map((name) => `export let ${name} = 1;`)
    .join('\n')}\n</script>\n<script>let { label } = $props();</script>\n<p>{label}</p>\n`,
  'svelte-method-named-props.svelte': svelte(
    `  const model = { $props: () => ({ ${names(9)
      .map((name) => `${name}: 1`)
      .join(', ')} }) };\n  const { ${names(9).join(', ')} } = model.$props();`,
  ),
}

export const boundaryLines = {
  'svelte4-identical-module-first.svelte': 2,
  'svelte4-identical-instance-first.svelte': 1,
}
