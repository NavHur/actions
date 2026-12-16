// Adopted from NavHur/govstructure (2ca22ce), less entries the other tables hold:
//   tools/oxlint-plugin/max-props-fixtures.js
//   tools/oxlint-plugin/react-props-fixtures.js
// Each entry pins what this rule reports, which may differ from what that repo expected.
import { IMPORT_REACT, members, names, split, svelte } from './fixture-sources.mjs'

export const boundaryForms = {
  'react-duplicate-destructuring.tsx': (n) =>
    `export function Card({ ${names(n).join(', ')}, p1: alias, ['p1']: computed, [\`p1\`]: template }: Record<string, string>) {\n  return <div>{p1}{alias}{computed}{template}</div>\n}\n`,
  'react-interface-extends-readonly-govstructure.tsx': (n) => {
    const [base, own] = split(n)
    return `interface Base { ${members(base)} }\ninterface CardProps extends Readonly<Base> { ${members(own)} }\nexport function Card(props: CardProps) {\n  return <div>{props.p1}</div>\n}\n`
  },
  'react-aliased-utility-value.tsx': (n) =>
    `import { Readonly as readonlyValue } from './external-utility'
interface CardProps { ${members(names(n))} }
export function Card(props: Readonly<CardProps>) { return <div>{props.p1}{readonlyValue}</div> }
`,
  'react-shadowed-utility.tsx': (n) =>
    `type Required = { ${members(names(n))} }\nexport function Card(props: Required) {\n  return <div>{props.p1}</div>\n}\n`,
  'react-fc-narrow-memo.tsx': (n) =>
    `${IMPORT_REACT}\ntype Small = { p1: string }\ntype Large = { ${members(names(n))} }\nexport const Card: FC<Large> = memo<Small>((props) => <div>{props.p1}</div>)\n`,
  'react-outer-memo.tsx': (n) =>
    `${IMPORT_REACT}\ntype Small = { p1: string }\ntype Large = { ${members(names(n))} }\nexport const Card = memo<Large>(memo<Small>((props) => <div>{props.p1}</div>))\n`,
  'react-memo-alias-govstructure.tsx': (n) =>
    `import { memo as remembered } from 'react'
type Props = { ${members(names(n))} }
export const Card = remembered<Props>(() => <div />)`,
  'react-forward-ref-alias-govstructure.tsx': (n) =>
    `import { forwardRef as wrap } from 'react'
type Props = { ${members(names(n))} }
export const Card = wrap<HTMLDivElement, Props>(() => <div />)`,
  'react-namespace-memo-govstructure.tsx': (n) =>
    `import * as R from 'react'
type Props = { ${members(names(n))} }
export const Card = R.memo<Props>(() => <div />)`,
  'react-memo-callable.tsx': (n) =>
    `${IMPORT_REACT}
type Props = { ${members(names(n))} }
export const Card = memo<(props: Props) => React.JSX.Element>(() => <div />)`,
  'react-memo-callable-alias-govstructure.tsx': (n) =>
    `${IMPORT_REACT}
type Props = { ${members(names(n))} }
type CardFn = (props: Props) => React.JSX.Element
export const Card = memo<CardFn>(() => <div />)`,
  'react-memo-type-shadow-govstructure.tsx': (n) =>
    `${IMPORT_REACT}
type Props = { ${members(names(n))} }
function build() { type memo = string; const Card = memo<Props>(() => <div />); return Card }`,
  'react-fc-value-shadow.tsx': (n) =>
    `${IMPORT_REACT}
type Props = { ${members(names(n))} }
function build() { const FC = 1; const Card: FC<Props> = () => <div />; return Card }`,
  'react-memo-type-overlap-first.tsx': (n) =>
    `type memo = string\nimport { memo } from 'react'\ntype Props = { ${members(names(n))} }\nexport const Card = memo<Props>(() => <div />)`,
  'react-memo-type-overlap-last.tsx': (n) =>
    `import { memo } from 'react'\ntype memo = string\ntype Props = { ${members(names(n))} }\nexport const Card = memo<Props>(() => <div />)`,
  'react-fc-value-overlap-first.tsx': (n) =>
    `const FC = 1\nimport type { FC } from 'react'\ntype Props = { ${members(names(n))} }\nexport const Card: FC<Props> = () => <div />`,
  'react-fc-value-overlap-last.tsx': (n) =>
    `import type { FC } from 'react'\nconst FC = 1\ntype Props = { ${members(names(n))} }\nexport const Card: FC<Props> = () => <div />`,
  'react-memo-callable-heritage.tsx': (n) =>
    `${IMPORT_REACT}
type Props = { ${members(names(n))} }
interface Base { (props: Props): React.JSX.Element }
interface Callable extends Base {}
export const Card = memo<Callable>(() => <div />)`,
  'react-memo-callable-intersection.tsx': (n) =>
    `${IMPORT_REACT}
type Props = { ${members(names(n))} }
type Callable = ((props: Props) => React.JSX.Element) & { displayName?: string }
export const Card = memo<Callable>(() => <div />)`,
  'react-memo-callable-union.tsx': (n) =>
    `${IMPORT_REACT}
type Props = { ${members(names(n))} }
type Callable = ((props: { p1: string }) => React.JSX.Element) | ((props: Props) => null)
export const Card = memo<Callable>(() => <div />)`,
  'react-memo-structural-reference.tsx': (n) =>
    `${IMPORT_REACT}\ntype P = { ${members(names(n))} }\nfunction inner(props: P): { type: string; props: unknown; key: string | null } { return <div /> as React.ReactElement<unknown, string> }\nexport const Card = memo(inner)`,
  'react-memo-referenced-promise.tsx': (n) =>
    `${IMPORT_REACT}\ntype P = { ${members(names(n))} }\ninterface Result { then: Promise<string>['then']; catch: Promise<string>['catch']; finally: Promise<string>['finally']; readonly [Symbol.toStringTag]: string }\nconst inner = (props: P): Result => Promise.resolve('hello')\nexport const Card = memo(inner)`,
  'react-memo-fc-govstructure.tsx': (n) =>
    `${IMPORT_REACT}
type Props = { ${members(names(n))} }
export const Card = memo<FC<Props>>(() => <div />)`,
  'react-memo-typeof-govstructure.tsx': (n) =>
    `${IMPORT_REACT}
type Props = { ${members(names(n))} }
const inner = (props: Props) => <div>{props.p1}</div>
export const Card = memo<typeof inner>(() => <div />)`,
  'react-memo-reference.tsx': (n) =>
    `${IMPORT_REACT}
type Props = { ${members(names(n))} }
function inner(props: Props) { return <div>{props.p1}</div> }
export const Card = memo<typeof inner>(inner)`,
  'react-fc-alias.tsx': (n) =>
    `import type { FC as Component } from 'react'
type Props = { ${members(names(n))} }
export const Card: Component<Props> = () => <div />`,
  'svelte4-nested-array-export-govstructure.svelte': (n) =>
    svelte(`export let [${names(n - 2).join(', ')}, [p${n - 1}, p${n}]] = []`),
  'astro-template-props-govstructure.astro': (n) =>
    `---
interface Props { ${members(names(n))} }
---
<p>{Astro.props.p1}</p>`,
}

export const neverReported = {
  'module-script.svelte': `<script context="module">\n  export let ${names(9).join(' = 1, ')} = 1\n</script>\n<script>\n  export let title = ''\n</script>\n`,
  'external-utility.ts': `export type OtherComponent = import('react').FC<{ other: string }>; export type Empty<T> = Pick<T, never>; export const Readonly = 42; export function wrap<T>(value: T) { return { value } }`,
  'unused-utility-import-govstructure.tsx': `import { Readonly } from './external-utility'
export function Card(props: { title: string }) { return <div>{props.title}{Readonly}</div> }`,
  'unrelated-memo.tsx': `type Props = { ${members(names(9))} }
function memo<T>(value: T) { return { value } }
export const Card = memo((props: Props) => <div>{props.p1}</div>)`,
  'unrelated-import-memo.tsx': `import { wrap as memo } from './external-utility'
type Props = { ${members(names(9))} }
export const Card = memo((props: Props) => <div>{props.p1}</div>)`,
  'shadowed-memo.tsx': `${IMPORT_REACT}
type Props = { ${members(names(9))} }
function build(memo: (fn: FC<Props>) => object) {
  const Card = memo((props: Props) => <div>{props.p1}</div>)
  return Card
}`,
  'callable-component-static-fields.tsx': `${IMPORT_REACT}
type Callable = { (props: { p1: string }): React.JSX.Element; ${members(names(9))} }
export const Card = memo<Callable>(() => <div />)`,
  'shadowed-react.tsx': `${IMPORT_REACT}
type Props = { ${members(names(9))} }
function build(React: { forwardRef: (fn: FC<Props>) => object }) {
  const Card = React.forwardRef((props: Props) => <div>{props.p1}</div>)
  return Card
}`,
  'astro-client-only-govstructure.astro': `<script>interface Props { ${members(names(9))} }
const props = Astro.props</script><p>component</p>`,
}
