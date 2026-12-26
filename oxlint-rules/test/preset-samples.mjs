const nineProps = [...'abcdefghi'].map((name) => `${name}: string`).join('; ')

const BROWSER_SAMPLE = `declare const items: string[]
export const next = [items.toSorted(), items.reverse()]
export const first = items.sort()
`

// What the report on a used `sort()` suggests for an array that is already new.
export const FRESH_ARRAY_ADVICE = "const parts = text.split(','); parts.sort();"

// One file per framework, and what each group reports in it.
export const PRESET_SAMPLES = {
  'core.ts': `export const pick = (a: boolean, b: boolean) => (a ? () => (b ? 1 : 2) : null)
export function branches(n: number) {
  ${'if (n) {} '.repeat(19)}
}
export const quote = (value: string) => value.replace(/'/g, "''")
debugger
export const here = [window, Bun, Astro]
export async function immediate() { return 1 }
Promise.resolve(1)
export async function wait() { await 1 }
export function inspect(value: object, name: string, items: string[]) {
  String(value)
  for (const index in items) console.log(index)
  if (Promise.resolve(true)) console.log(name as string)
  throw \`bad \${value}\`
}
export function choose(key: 'a' | 'b') {
  switch (key) { case 'a': return 1 }
}`,
  'card.tsx': `export function Card(p: { ${nineProps} }) {
  return <p>{p.a}</p>
}
`,
  'view.tsx': `export const View = ({ items }: { items: string[] }) => (
  <div role="navigation"><ul><li>{items.map((item) => <b>{item}</b>)}</li></ul></div>
)
`,
  'view.test.ts': `import { expect, it } from 'vitest'
it('Adds', () => expect(1).toBe(1))
`,
  'View.svelte': `<script lang="ts">
  let { name } = $props()
  $inspect(name)
</script>
<p>{name}</p>
`,
  'Legacy.svelte': `<script>
  import { writable } from 'svelte/store'
  const count = writable(0)
  $count += 1
  export const seen = [$$props, $$restProps, $$slots]
</script>
`,
  'state.svelte.js': 'export const read = () => missing\n',
  // No import or export, so it is a script rather than a module.
  'script.ts': 'function local() {}\nlocal()\n',
  'runes.svelte.ts': 'export const count = $state(0)\n',
  'src/copies.ts': `declare const items: string[]
export const copies = [[...items].sort(), [...items].reverse()]
`,
  'src/fresh.ts': `export function sortedParts(text: string) {
  ${FRESH_ARRAY_ADVICE}
  return parts
}
`,
  'src/fresh-copy.ts': `export function sortedParts(text: string) {
  return [...text.split(',')].sort()
}
`,
  // The same code where it ships to a browser, and where it does not.
  'src/list.ts': BROWSER_SAMPLE,
  'src/list.test.ts': BROWSER_SAMPLE,
  'src/list.bench.ts': BROWSER_SAMPLE,
  'src/server/list.ts': BROWSER_SAMPLE,
  'scripts/list.ts': BROWSER_SAMPLE,
  // Names Effect dictates, and a dangling underscore it does not.
  'effect.ts': `import { Config } from 'effect'
declare const failure: { _tag: string }
export const read = [Config.NonEmptyString('X'), failure._tag]
`,
  'outcome.ts': 'declare const Outcome: { Saved(): void }\nOutcome.Saved()\n',
  'dangling.ts': 'declare const failure: { _other: string }\nexport const read = failure._other\n',
}
