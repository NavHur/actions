// Canonical in NavHur/fleet skills/pedro-best-practices/scripts/oxlint-plugin/max-props/fixtures.mjs:
// the forms every copy of the rule has counted since the first canonical version.
import { IMPORT_REACT, astro, members, names, split, svelte } from './fixture-sources.mjs'

// Forms whose count must reach the limit; test.mjs expects 0 reports at n=8, 1 at n=9.
export const boundaryForms = {
  'react-function-destructured.tsx': (n) =>
    `export function Card({ ${names(n).join(', ')} }: Record<string, string>) {\n  return <div>{p1}</div>\n}\n`,
  'react-function-type-literal.tsx': (n) =>
    `export function Card(props: { ${members(names(n))} }) {\n  return <div>{props.p1}</div>\n}\n`,
  'react-function-interface.tsx': (n) =>
    `interface CardProps { ${members(names(n))} }\nexport default function Card(props: CardProps) {\n  return <div>{props.p1}</div>\n}\n`,
  'react-type-alias.tsx': (n) =>
    `export type CardProps = { ${members(names(n))} }\nexport function Card(props: CardProps) {\n  return <div>{props.p1}</div>\n}\n`,
  'react-intersection.tsx': (n) => {
    const [base, own] = split(n)
    return `${IMPORT_REACT}\ninterface Base { ${members(base)} }\ntype CardProps = Base & { ${members(own)} } & ComponentProps<'button'>\nexport function Card(props: CardProps) {\n  return <button {...props} />\n}\n`
  },
  'react-interface-extends.tsx': (n) => {
    const [base, own] = split(n)
    return `${IMPORT_REACT}\ninterface Base { ${members(base)} }\ninterface CardProps extends Base, ComponentProps<'div'> { ${members(own)} }\nexport function Card(props: CardProps) {\n  return <div {...props} />\n}\n`
  },
  'react-declaration-merging.tsx': (n) => {
    const [base, own] = split(n)
    return `interface CardProps { ${members(base)} }\ninterface CardProps { ${members(own)} }\nexport function Card(props: CardProps) {\n  return <div>{props.p1}</div>\n}\n`
  },
  'react-union.tsx': (n) =>
    `type CardProps = { kind: 'short' } | { ${members(names(n))} }\nexport function Card(props: CardProps) {\n  return <div>{props.kind}</div>\n}\n`,
  'react-readonly.tsx': (n) =>
    `interface CardProps { ${members(names(n))} }\nexport function Card(props: Readonly<CardProps>) {\n  return <div>{props.p1}</div>\n}\n`,
  'react-default-param.tsx': (n) =>
    `export function Card({ ${names(n).join(', ')} } = {} as Record<string, string>) {\n  return <div>{p1}</div>\n}\n`,
  'react-arrow.tsx': (n) =>
    `export const Card = ({ ${names(n).join(', ')} }: Record<string, string>) => <div>{p1}</div>\n`,
  'react-function-expression.tsx': (n) =>
    `export const Card = function ({ ${names(n).join(', ')} }: Record<string, string>) {\n  return <div>{p1}</div>\n}\n`,
  'react-memo.tsx': (n) =>
    `${IMPORT_REACT}\ninterface CardProps { ${members(names(n))} }\nexport const Card = memo((props: CardProps) => <div>{props.p1}</div>)\n`,
  'react-memo-generic.tsx': (n) =>
    `${IMPORT_REACT}\ninterface CardProps { ${members(names(n))} }\nexport const Card = memo<CardProps>(function Card(props) {\n  return <div>{props.p1}</div>\n})\n`,
  'react-forward-ref.tsx': (n) =>
    `${IMPORT_REACT}\ninterface CardProps { ${members(names(n))} }\nexport const Card = forwardRef<HTMLDivElement, CardProps>((props, ref) => <div ref={ref}>{props.p1}</div>)\n`,
  'react-memo-forward-ref.tsx': (n) =>
    `${IMPORT_REACT}\nexport const Card = React.memo(React.forwardRef(function Card({ ${names(n).join(', ')} }: Record<string, string>, ref: React.Ref<HTMLDivElement>) {\n  return <div ref={ref}>{p1}</div>\n}))\n`,
  'react-fc.tsx': (n) =>
    `${IMPORT_REACT}\ninterface CardProps { ${members(names(n))} }\nexport const Card: FC<CardProps> = (props) => <div>{props.p1}</div>\n`,
  'react-rest-forwarded.tsx': (n) =>
    `${IMPORT_REACT}\ntype CardProps = ComponentProps<'button'> & { ${members(names(n))} }\nexport function Card({ ${names(n).join(', ')}, ...rest }: CardProps) {\n  return <button {...rest}>{p1}</button>\n}\n`,
  'svelte5-destructured.svelte': (n) =>
    svelte(`  let { ${names(n).join(', ')}, ...rest }: Record<string, string> = $props()`),
  'svelte5-interface.svelte': (n) =>
    svelte(`  interface Props { ${members(names(n))} }\n  let props: Props = $props()`),
  'svelte5-intersection.svelte': (n) => {
    const [base, own] = split(n)
    return svelte(
      `  import type { HTMLButtonAttributes } from 'svelte/elements'\n  type Base = { ${members(base)} }\n  type Props = Base & HTMLButtonAttributes & { ${members(own)} }\n  let { base1, ...rest }: Props = $props()`,
    )
  },
  'svelte4-export-let.svelte': (n) =>
    svelte(
      names(n)
        .map((name) => `  export let ${name}: string`)
        .join('\n'),
    ),
  'svelte4-destructured-export.svelte': (n) =>
    svelte(`  export let { ${names(n).join(', ')} } = {}\n`),
  'svelte4-nested-array-export.svelte': (n) =>
    svelte(
      `  export let { nested: [${names(n).slice(0, -1).join(', ')}], last: ${names(n).at(-1)} = '' } = { nested: [] }\n`,
    ),
  'svelte4-instance-with-module.svelte': (n) =>
    `<script>export let ${names(n).join(', ')};</script>\n<script module>export let ${names(
      12,
      'moduleProp',
    )
      .map((name) => `${name} = 1`)
      .join(', ')};</script>\n<p>{p1}</p>\n`,
  'astro-identical-client-props.astro': (n) => {
    const declaration = `interface Props { ${members(names(n))} }\n`
    return `---\n${declaration}---\n<p>{Astro.props.p1}</p>\n<script>\n${declaration}</script>\n`
  },
  'astro-template-props.astro': (n) =>
    `---\ninterface Props { ${members(names(n))} }\n---\n<p>{Astro.props.p1}</p>\n`,
  'astro-interface.astro': (n) =>
    astro(`interface Props { ${members(names(n))} }\nconst { p1 } = Astro.props`),
  'astro-type-alias.astro': (n) => {
    const [base, own] = split(n)
    return astro(
      `import type { HTMLAttributes } from 'astro/types'\ntype Base = { ${members(base)} }\ntype Props = Base & HTMLAttributes<'a'> & { ${members(own)} }\nconst { base1 } = Astro.props`,
    )
  },
}

// Shapes the rule must never report, written once each into ok/.
export const neverReported = {
  'external-props-only.tsx': `${IMPORT_REACT}\nexport function Button(props: ComponentProps<'button'>) {\n  return <button {...props} />\n}\n`,
  'lowercase-function.tsx': `export function helper({ ${names(12).join(', ')} }: Record<string, string>) {\n  return p1\n}\n`,
  'plain-module.ts': `export function Factory({ ${names(12).join(', ')} }: Record<string, string>) {\n  return p1\n}\n`,
  'pascal-non-function.tsx': `export const Config = { ${names(12)
    .map((name) => `${name}: 1`)
    .join(', ')} }\n`,
  'svelte5-rest-only.svelte': svelte(
    `  import type { HTMLAttributes } from 'svelte/elements'\n  let { ...rest }: HTMLAttributes<HTMLDivElement> = $props()`,
  ),
  'svelte4-module-export.svelte': `<script module>\nexport let ${names(12)
    .map((name) => `${name} = 1`)
    .join(', ')};\n</script>\n<p>{p1}</p>\n`,
  'svelte4-context-module-export.svelte': `<script lang="ts" context='module'>\nexport let ${names(
    12,
  )
    .map((name) => `${name} = 1`)
    .join(', ')};\n</script>\n<script>export let label = '';</script>\n<p>{label}{p1}</p>\n`,
  'astro-client-only.astro': `<p>component</p>\n<script>\ninterface Props { ${members(names(12))} }\n</script>\n`,
  'astro-client-script.astro': `---\nconst { p1 } = Astro.props\n---\n\n<p>{p1}</p>\n<script>\n  interface Props { ${members(names(12))} }\n  export const value: Props | undefined = undefined\n</script>\n`,
  'astro-no-props.astro': astro(
    `type Other = { ${members(names(12))} }\nconst value: Other | undefined = undefined`,
  ),
}

export const boundaryLines = {
  'astro-identical-client-props.astro': 2,
}
