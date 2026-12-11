// Unknown props at any size, including govstructure's five call-signature gaps.
import { IMPORT_REACT, members, names } from './fixture-sources.mjs'

const NINE = members(names(9))
const props = `interface CardProps { ${NINE} }`
const memoOf = (type, result) =>
  `${IMPORT_REACT}\n${result}\nexport const Card = memo<${type}>((props) => <div>{String(props)}</div>)\n`
const propsObject = (result) => memoOf(`{ (event: string): Result; ${NINE} }`, result)
const staticsForm = (result) => memoOf(`{ (props: { p1: string }): Result; ${NINE} }`, result)
const ELEMENT = 'key: string; type: string; props: unknown'
const NOT_ELEMENT = 'does not return a React element type'

// file -> [source, ...one expected message substring per report]
export const exactReports = {
  'react-memo-recursive-typeof.tsx': [
    `${IMPORT_REACT}
type Props = { a: string }
const Card: FC<Props> = memo<typeof Card>(props => <div>{props.a}</div>)`,
    'a recursive typeof component reference',
  ],
  'react-memo-mutual-typeof.tsx': [
    `${IMPORT_REACT}
const First = memo<typeof Second>(props => <div/>)
const Second = memo<typeof First>(props => <div/>)`,
    'Component `First` has props this rule cannot count: a recursive typeof component reference',
    'Component `Second` has props this rule cannot count: a recursive typeof component reference',
  ],
  'react-memo-generic-identity.tsx': [
    memoOf(
      'Id<CardProps>',
      `${props}
type Id<T> = T`,
    ),
    '`T` is not a resolved component or props type',
  ],
  'react-annotation-non-element.tsx': [
    'type T = (props: { a: string }) => string; export const Card: T = props => props.a',
    NOT_ELEMENT,
  ],
  'react-satisfies-non-element.tsx': [
    'type T = (props: { a: string }) => string; export const Card = (props => props.a) satisfies T',
    NOT_ELEMENT,
  ],
  'react-memo-local-element.tsx': [
    memoOf(`{ (props: { a: string }): Element; ${NINE} }`, 'type Element = number'),
    NOT_ELEMENT,
  ],
  'react-memo-foreign-element.tsx': [
    memoOf(
      `{ (props: { a: string }): Other.Element; ${NINE} }`,
      "import * as Other from './other'",
    ),
    NOT_ELEMENT,
  ],

  'react-module-unresolved-component-type.tsx': [
    `${props}\nexport const Card: Unresolved<CardProps> = (props) => <div>{props.p1}</div>\n`,
    '`Unresolved` is not',
  ],
  'react-global-namespace-props.tsx': [
    `export function Card(props: App.CardProps) {\n  return <div>{props.p1}</div>\n}\n`,
    '`App.CardProps` is in a namespace this module does not declare or import',
  ],
  'react-app-imported-props.tsx': [
    `import type { CardProps } from './types'\nexport function Card(props: CardProps) {\n  return <div>{props.p1}</div>\n}\n`,
    "`CardProps` is imported from './types'",
  ],
  'react-alias-imported-props.tsx': [
    `import type { CardProps } from '$lib/types'\nexport function Card({ p1 }: CardProps) {\n  return <div>{p1}</div>\n}\n`,
    "imported from '$lib/types'",
  ],
  'react-mapped-props.tsx': [
    `type CardProps = { [K in 'a' | 'b']: string }\nexport function Card(props: CardProps) {\n  return <div>{props.a}</div>\n}\n`,
    'a mapped type',
  ],
  'react-conditional-annotation.tsx': [
    `type Props = { a: string }\ntype C<T> = T extends string ? (p: Props) => JSX.Element : never\nexport const Card: C<string> = (p) => <div />\n`,
    'a conditional type',
  ],
  'react-conditional-satisfies.tsx': [
    `type Props = { a: string }\ntype C<T> = T extends string ? (p: Props) => JSX.Element : never\nexport const Card = ((p) => <div />) satisfies C<string>\n`,
    'a conditional type',
  ],
  'react-conditional-props.tsx': [
    `type Choose<T> = T extends string ? { a: string } : { b: string }\nexport function Card(props: Choose<string>) {\n  return <div>{String(props)}</div>\n}\n`,
    'a conditional type',
  ],
  'react-generic-identity.tsx': [
    `${props}\ntype Id<T> = T\nexport function Card(props: Id<CardProps>) {\n  return <div>{props.p1}</div>\n}\n`,
    '`T` is not declared in this module',
  ],
  'react-type-parameter.tsx': [
    `export function Card<P extends { a: string }>(props: P) {\n  return <div>{props.a}</div>\n}\n`,
    '`P` is not declared in this module',
  ],
  'react-local-namespace-props.tsx': [
    `namespace Shapes {\n  export interface Props { a: string }\n}\nexport function Card(props: Shapes.Props) {\n  return <div>{props.a}</div>\n}\n`,
    'in a local namespace',
  ],
  'react-imported-readonly.tsx': [
    `import type { Readonly } from './utility'\nexport function Card(props: Readonly<{ a: string }>) {\n  return <div>{props.a}</div>\n}\n`,
    'alias the imported `Readonly` type',
  ],
  'react-imported-partial-heritage.tsx': [
    `import type { Partial } from 'some-utility-types'\ninterface CardProps extends Partial<{ a: string }> {}\nexport function Card(props: CardProps) {\n  return <div>{props.a}</div>\n}\n`,
    'alias the imported `Partial` type',
  ],
  'react-memo-mixed-union.tsx': [
    memoOf(`FC<{ a: string }> | { b: string }`, ''),
    'a union of component and props types',
  ],
  'react-memo-void-callable.tsx': [memoOf(`{ (event: string): void; ${NINE} }`, ''), NOT_ELEMENT],
  'react-anonymous-default-unknown.tsx': [
    `import type { Options } from './options'\nexport default function (options: Options) {\n  return String(options)\n}\n`,
    'if it is not a component, give it a lowercase name',
  ],
  'govstructure-gap-1-nullish-intersection.tsx': [
    propsObject(
      'type Result = { [Symbol.iterator](): ({ next(): IteratorResult<string> } | null) & ({ label: string } | null) }',
    ),
    NOT_ELEMENT,
  ],
  'govstructure-gap-2-void-iterator.tsx': [
    propsObject(
      'type Result = { [Symbol.iterator](): ({ next(): IteratorResult<string> } | void) & { label: string } }',
    ),
    NOT_ELEMENT,
  ],
  'govstructure-gap-3-readonly-intersection.tsx': [
    propsObject(
      'type Result = { [Symbol.iterator](): Readonly<({ next(): IteratorResult<string> } | number) & { label: string }> }',
    ),
    NOT_ELEMENT,
  ],
  'govstructure-gap-4-computed-discriminant.tsx': [
    staticsForm(
      `type Result = ({ [-1]: 'element'; ${ELEMENT} } | { [-1]: 'error'; reason: string }) & { [\`kind\`]: 'element'; [-1]: 'element' }`,
    ),
    NOT_ELEMENT,
  ],
  'govstructure-gap-5-bigint-discriminant.tsx': [
    staticsForm(
      `type Result = ({ kind: -1n; ${ELEMENT} } | { kind: -2n; reason: string }) & { kind: -1n }`,
    ),
    NOT_ELEMENT,
  ],
  'svelte5-module-script-props.svelte': [
    `<script lang="ts" module>\n  export interface Props { ${members(names(12))} }\n</script>\n\n<script lang="ts">\n  let props: Props = $props()\n</script>\n\n<p>{props.p1}</p>\n`,
    '`Props` is not declared in this module',
  ],
  'svelte5-imported-required.svelte': [
    `<script lang="ts">\n  import type { Required } from './utility'\n  let props: Required<{ a: string }> = $props()\n</script>\n\n<p>{props.a}</p>\n`,
    'alias the imported `Required` type',
  ],
  'astro-imported-props.astro': [
    `---\nimport type { Props } from './props'\nconst { a } = Astro.props\n---\n\n<p>{a}</p>\n`,
    "`Props` is imported from './props'",
  ],
  'astro-imported-partial.astro': [
    `---\nimport type { Partial } from './utility'\ninterface Props extends Partial<{ a: string }> {}\n---\n\n<p>{Astro.props.a}</p>\n`,
    'alias the imported `Partial` type',
  ],
  'local-react-class.tsx': [
    `export class React {}\ninterface Props { ${members(names(8))} }\nexport const Card: React.FC<Props> = () => null`,
    'Component `Card` has props this rule cannot count: `React` is not a resolved',
  ],
  'local-react-render-namespace.tsx': [
    `import { memo } from 'react'\nnamespace React { export type ReactNode = string }\ntype Renderer = (props: { p1: string }) => React.ReactNode\nexport const Card = memo<Renderer>(() => null)`,
    'does not return a React element type',
  ],
}
