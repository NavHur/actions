// Svelte and Astro forms the per-repo copies demanded: component scripts found by the
// framework's own parser, Svelte 4 export lists, and Astro.props destructuring.
import { astro, members, names, svelte } from './fixture-sources.mjs'

const BOM = String.fromCharCode(0xfeff)
const exportLets = (list) => list.map((name) => `${name} = ''`).join(', ')

// Forms whose count must reach the limit; test.mjs expects 0 reports at n=8, 1 at n=9.
const svelteInstance = (n) => `<script>export let ${names(n).join(', ')};</script>`
const astroProps = (n) => astro(`interface Props { ${members(names(n))} }`)

export const boundaryForms = {
  'svelte-uppercase.svelte': (n) => `<div><SCRIPT>foo()</SCRIPT></div>
${svelteInstance(n)}`,
  'svelte-custom-script.svelte': (n) => `<script-foo>text</script-foo>
${svelteInstance(n)}`,
  'svelte-quoted-attribute.svelte': (n) =>
    svelteInstance(n).replace('<script>', '<script data-x=">">'),
  'astro-uppercase.astro': (n) =>
    astroProps(n) +
    `<SCRIPT>foo()</SCRIPT>
<script>bar()</script>`,
  'astro-quoted-attribute.astro': (n) => astroProps(n) + '<script data-x=">">foo()</script>',
  'astro-self-closing.astro': (n) =>
    astroProps(n) +
    `<script src="/foo.js" />
<script>bar()</script>`,
  'astro-json-ld.astro': (n) =>
    astroProps(n) +
    `<script type="application/ld+json">{"foo":"bar"}</script>
<script>foo()</script>`,
  'astro-bom-client.astro': (n) => BOM + astroProps(n) + '<script>foo()</script>',

  'astro-leading-comment.astro': (n) =>
    astro(`// leading comment 😀
interface Props { ${members(names(n))} }`),
  'svelte-identical-nested-script.svelte': (n) =>
    `<div><script>export let ${names(n).join(', ')};</script></div>
<script>export let ${names(n).join(', ')};</script>`,
  'svelte-identical-textarea-script.svelte': (n) =>
    `<textarea><script>export let ${names(n).join(', ')};</script></textarea>
<script>export let ${names(n).join(', ')};</script>`,

  'svelte-commented-identical-script.svelte': (n) =>
    `<!-- <script>export let ${names(n).join(', ')};</script> -->
<script>export let ${names(n).join(', ')};</script>`,
  'svelte-string-identical-script.svelte': (n) =>
    `<p>{'<script>export let ${names(n).join(', ')};</script>'}</p>
<script>export let ${names(n).join(', ')};</script>`,

  'svelte-identical-attribute-script.svelte': (n) =>
    `<script data-code="export let ${names(n).join(', ')};">export let ${names(n).join(', ')};</script>`,

  'svelte5-bom.svelte': (n) =>
    `${BOM}${svelte(`  interface Props { ${members(names(n))} }\n  let props: Props = $props()`)}`,
  'svelte5-module-script-first.svelte': (n) =>
    `<script lang="ts" module>\n  export const shared = 1\n</script>\n\n${svelte(`  let { ${names(n).join(', ')} }: Record<string, string> = $props()`)}`,
  'svelte4-array-export.svelte': (n) => svelte(`  export let [${names(n).join(', ')}] = []`),
  'svelte4-export-list.svelte': (n) =>
    svelte(`  let ${exportLets(names(n))}\n  export { ${names(n).join(', ')} }`),
  'astro-crlf.astro': (n) =>
    astro(`interface Props { ${members(names(n))} }\nconst { p1 } = Astro.props`).replaceAll(
      '\n',
      '\r\n',
    ),
  'astro-fence-whitespace.astro': (n) =>
    `\n---  \ninterface Props { ${members(names(n))} }\n---\t\n\n<p>{Astro.props.p1}</p>\n`,
  'astro-destructured-index.astro': (n) =>
    astro(
      `interface Props { p1: string; [key: string]: string }\nconst { ${names(n).join(', ')}, ...rest } = Astro.props`,
    ),
  'astro-destructured-cast.astro': (n) =>
    astro(
      `type Other = { ${members(names(n + 1))} }\nconst { ${names(n).join(', ')} } = Astro.props as Other`,
    ),
  'astro-destructured-split.astro': (n) =>
    astro(
      `const { ${names(n - 2).join(', ')} } = Astro.props\nconst { 'p1': again, [\`p2\`]: template, ${names(
        n,
      )
        .slice(n - 2)
        .join(', ')} } = Astro.props`,
    ),
}

// Shapes the rule must never report, written once each into ok/.
export const neverReported = {
  'astro-ambient-html-props.astro': astro(
    `interface Props extends astroHTML.JSX.AnchorHTMLAttributes {}`,
  ),
  'svelte-ambient-html-props.svelte': svelte(
    `  interface Props extends svelteHTML.HTMLAttributes<HTMLDivElement> {}\n  let props: Props = $props()`,
  ),
  'svelte5-method-named-props.svelte': svelte(
    `  const model = { $props: () => ({}) as Record<string, string> }\n  const { ${names(12).join(', ')} } = model.$props()`,
  ),
  'svelte4-const-export-list.svelte': svelte(
    `  const ${names(12)
      .map((name) => `${name} = ''`)
      .join(', ')}\n  export { ${names(12).join(', ')} }`,
  ),
  'svelte-nested-scripts.svelte': `<div><script>export let ${names(12).join(', ')};</script></div>\n<textarea><script>export let ${names(12, 'text').join(', ')};</script></textarea>\n<script>export let label = '';</script>\n<p>{label}</p>\n`,
  'svelte-script-in-expression.svelte': `<p>{'<script>console.log(1)</script>'}</p>\n<script>export let a;</script>\n`,
  'svelte-script-in-style.svelte': `<style>p::after { content: "<script>foo()</script>" }</style>\n<script>export let a;</script>\n<p/>\n`,
  'astro-script-in-template-literal.astro':
    '<p>{`<script>foo()</script>`}</p>\n<script>bar()</script>\n',
  'svelte5-module-lets.svelte': `<script module>\nexport let ${exportLets(names(12))};\n</script>\n<script>\nlet { a } = $props();\n</script>\n<p>{a}</p>\n`,
  'astro-script-in-string.astro': `---\nconst { p1 } = Astro.props\n---\n<p>{"<script>interface Props { ${members(names(12))} }</script>"}</p>\n`,
  'astro-client-astro-props.astro': `<p>component</p>\n<script>\ninterface Props { ${members(names(12))} }\nconst { ${names(12).join(', ')} } = Astro.props\n</script>\n`,
}

export const boundaryLines = {
  'svelte-uppercase.svelte': 2,
  'svelte-custom-script.svelte': 2,
  'svelte-quoted-attribute.svelte': 1,
  'astro-uppercase.astro': 2,
  'astro-quoted-attribute.astro': 2,
  'astro-self-closing.astro': 2,
  'astro-json-ld.astro': 2,
  'astro-bom-client.astro': 2,

  'astro-leading-comment.astro': 3,
  'svelte-identical-attribute-script.svelte': 1,
  'svelte-identical-nested-script.svelte': 2,
  'svelte-identical-textarea-script.svelte': 2,
  'svelte-commented-identical-script.svelte': 2,
  'svelte-string-identical-script.svelte': 2,
}

// Native script parsing can fail independently of the parser-selected instance.
export const exactReports = {
  'svelte-nested-json.svelte': [
    `<div><script type="application/json">{"foo":"bar"}</script></div>
${svelteInstance(9)}`,
    'Expected',
    '9 application-defined',
  ],
}
