// Adopted from NavHur/govstructure (2ca22ce), less entries the other tables hold:
//   tools/oxlint-plugin/max-props-fixtures.js
//   tools/oxlint-plugin/react-props-fixtures.js
// Each entry pins what this rule reports, which may differ from what that repo expected.
import { IMPORT_REACT, astro, members, names, svelte } from './fixture-sources.mjs'

const NOT_ELEMENT = 'does not return a React element type'

const MIXED_UNION = 'it is a union of component and props types'

export const exactForms = {
  'react-memo-callable-props.tsx': [
    (n) =>
      `${IMPORT_REACT}
type Props = { (event: string): void; ${members(names(n))} }
export const Card = memo<Props>(() => <div />)`,
    NOT_ELEMENT,
  ],
  'react-memo-mixed-union-govstructure.tsx': [
    (n) =>
      `${IMPORT_REACT}\ntype Props = ((event: string) => React.JSX.Element) | { ${members(names(n))} }\nexport const Card = memo<Props>(() => <div />)`,
    MIXED_UNION,
  ],
  'react-memo-callable-void-alias.tsx': [
    (n) =>
      `${IMPORT_REACT}\ntype Nothing = void\ntype Props = { (event: string): Nothing; ${members(names(n))} }\nexport const Card = memo<Props>(() => <div />)`,
    NOT_ELEMENT,
  ],
  'react-memo-inherited-void-alias.tsx': [
    (n) =>
      `${IMPORT_REACT}\ntype Nothing = void\ninterface Handler { (event: string): Nothing }\ninterface Props extends Handler { ${members(names(n))} }\nexport const Card = memo<Props>(() => <div />)`,
    NOT_ELEMENT,
  ],
  'react-memo-callable-object-result.tsx': [
    (n) =>
      `${IMPORT_REACT}\ntype Props = { (event: string): { success: boolean }; ${members(names(n))} }\nexport const Card = memo<Props>(() => <div />)`,
    NOT_ELEMENT,
  ],
  'react-memo-structural-element.tsx': [
    (n) =>
      `${IMPORT_REACT}\ntype P = { ${members(names(n))} }\ntype Component = (props: P) => { type: string; props: unknown; key: string | null }\nexport const Card = memo<Component>(() => <div /> as React.ReactElement<unknown, string>)`,
    NOT_ELEMENT,
  ],
  'react-memo-structural-alias.tsx': [
    (n) =>
      `${IMPORT_REACT}\ntype P = { ${members(names(n))} }\ntype Result = { type: string; props: unknown; key: string | null }\nexport const Card = memo<(props: P) => Result>(() => <div /> as React.ReactElement<unknown, string>)`,
    NOT_ELEMENT,
  ],
  'react-memo-iterable.tsx': [
    (n) =>
      `${IMPORT_REACT}\ntype P = { ${members(names(n))} }\nexport const Card = memo<(props: P) => { [Symbol.iterator](): Iterator<string> }>(() => ['hello'])`,
    NOT_ELEMENT,
  ],
  'react-memo-interface-result.tsx': [
    (n) =>
      `${IMPORT_REACT}\ninterface Result { success: boolean }\ntype Props = { (event: string): Result } & { ${members(names(n))} }\nexport const Card = memo<Props>(() => <div />)`,
    NOT_ELEMENT,
  ],
  'react-memo-structural-iterator.tsx': [
    (n) =>
      `${IMPORT_REACT}\ntype P = { ${members(names(n))} }\ntype Result = { [Symbol.iterator](): { next(): IteratorResult<string> } }\nexport const Card = memo<(props: P) => Result>(() => ['hello'])`,
    NOT_ELEMENT,
  ],
  'react-memo-iterator-property.tsx': [
    (n) =>
      `${IMPORT_REACT}\ntype P = { ${members(names(n))} }\ntype Result = { [Symbol.iterator]: () => Iterator<string> }\nexport const Card = memo<(props: P) => Result>(() => ['hello'])`,
    NOT_ELEMENT,
  ],
  'react-memo-readonly-union.tsx': [
    (n) =>
      `${IMPORT_REACT}\ntype P = { ${members(names(n))} }\ntype Props = ((event: string) => React.JSX.Element) | Readonly<P>\nexport const Card = memo<Props>(() => <div />)`,
    MIXED_UNION,
  ],
  'react-memo-partial-union.tsx': [
    (n) =>
      `${IMPORT_REACT}\ntype P = { ${members(names(n))} }\ntype Props = ((event: string) => React.JSX.Element) | Partial<P>\nexport const Card = memo<Props>(() => <div />)`,
    MIXED_UNION,
  ],
  'react-memo-required-union.tsx': [
    (n) =>
      `${IMPORT_REACT}\ntype P = { ${members(names(n))} }\ntype Props = ((event: string) => React.JSX.Element) | Required<P>\nexport const Card = memo<Props>(() => <div />)`,
    MIXED_UNION,
  ],
  'react-memo-utility-heritage-union.tsx': [
    (n) =>
      `${IMPORT_REACT}\ntype P = { ${members(names(n))} }\ninterface Wrapped extends Readonly<P> {}\ntype Props = ((event: string) => React.JSX.Element) | Wrapped\nexport const Card = memo<Props>(() => <div />)`,
    MIXED_UNION,
  ],
  'react-memo-numeric-key.tsx': [
    (n) =>
      `${IMPORT_REACT}\ntype Props = { (event: string): { type: string; props: unknown; key: number }; ${members(names(n))} }\nexport const Card = memo<Props>(() => <div />)`,
    NOT_ELEMENT,
  ],
  'react-memo-optional-element.tsx': [
    (n) =>
      `${IMPORT_REACT}\ntype Props = { (event: string): { type?: string; props?: unknown; key?: string | null }; ${members(names(n))} }\nexport const Card = memo<Props>(() => <div />)`,
    NOT_ELEMENT,
  ],
  'react-memo-numeric-iterator.tsx': [
    (n) =>
      `${IMPORT_REACT}\ntype Props = { (event: string): { [Symbol.iterator](): number }; ${members(names(n))} }\nexport const Card = memo<Props>(() => <div />)`,
    NOT_ELEMENT,
  ],
  'react-memo-structural-promise.tsx': [
    (n) =>
      `${IMPORT_REACT}\ntype P = { ${members(names(n))} }\ninterface Result { then: Promise<string>['then']; catch: Promise<string>['catch']; finally: Promise<string>['finally']; readonly [Symbol.toStringTag]: string }\nexport const Card = memo<(props: P) => Result>(() => Promise.resolve('hello'))`,
    NOT_ELEMENT,
  ],
  'react-memo-inherited-result.tsx': [
    (n) =>
      `${IMPORT_REACT}\ninterface Base { success: boolean }\ninterface Result extends Base {}\ntype Props = { (event: string): Result } & { ${members(names(n))} }\nexport const Card = memo<Props>(() => <div />)`,
    NOT_ELEMENT,
  ],
  'react-memo-intersected-result.tsx': [
    (n) =>
      `${IMPORT_REACT}\ntype Result = { success: boolean } & { message: string }\ntype Props = { (event: string): Result } & { ${members(names(n))} }\nexport const Card = memo<Props>(() => <div />)`,
    NOT_ELEMENT,
  ],
  'react-memo-inherited-element.tsx': [
    (n) =>
      `${IMPORT_REACT}\ntype P = { ${members(names(n))} }\ninterface Base { type: string; props: unknown }\ninterface Result extends Base { key: string | null }\nexport const Card = memo<(props: P) => Result>(() => <div /> as React.ReactElement<unknown, string>)`,
    NOT_ELEMENT,
  ],
  'react-memo-intersected-element.tsx': [
    (n) =>
      `${IMPORT_REACT}\ntype P = { ${members(names(n))} }\ntype Result = { type: string; props: unknown } & { key: string | null }\nexport const Card = memo<(props: P) => Result>(() => <div /> as React.ReactElement<unknown, string>)`,
    NOT_ELEMENT,
  ],
  'react-memo-contextual-void.tsx': [
    (n) =>
      `${IMPORT_REACT}\nconst handler: (event: string) => void = event => {}\ntype Props = typeof handler & { ${members(names(n))} }\nexport const Card = memo<Props>(() => <div />)`,
    NOT_ELEMENT,
  ],
  'react-memo-imported-union.tsx': [
    (n) =>
      `${IMPORT_REACT}\nimport type { OtherComponent } from './external-utility'\ntype P = { ${members(names(n))} }\ntype Component = ((props: P) => React.JSX.Element) | OtherComponent\nexport const Card = memo<Component>(() => <div />)`,
    MIXED_UNION,
  ],
  'react-memo-typeof-void-arrow.tsx': [
    (n) =>
      `${IMPORT_REACT}\nconst handler = (event: string): void => {}\ntype Props = typeof handler & { ${members(names(n))} }\nexport const Card = memo<Props>(() => <div />)`,
  ],
  'react-memo-typeof-void-function.tsx': [
    (n) =>
      `${IMPORT_REACT}\nfunction handler(event: string): void {}\ntype Props = typeof handler & { ${members(names(n))} }\nexport const Card = memo<Props>(() => <div />)`,
  ],
  'react-memo-inline-callable-props.tsx': [
    (n) =>
      `${IMPORT_REACT}
export const Card = memo<{ (event: string): void; ${members(names(n))} }>(() => <div />)`,
    NOT_ELEMENT,
  ],
}

export const exactReports = {
  'react-memo-imported-utility-union.tsx': [
    `${IMPORT_REACT}\nimport type { Empty as Readonly } from './external-utility'\ntype P = { ${members(names(9))} }\ntype Props = ((event: string) => React.JSX.Element) | Readonly<P>\nexport const Card = memo<Props>(() => <div />)`,
    'alias the imported `Readonly`',
  ],
  'react-memo-imported-utility-heritage-union.tsx': [
    `${IMPORT_REACT}\nimport type { Empty as Readonly } from './external-utility'\ntype P = { ${members(names(9))} }\ninterface Wrapped extends Readonly<P> {}\ntype Props = ((event: string) => React.JSX.Element) | Wrapped\nexport const Card = memo<Props>(() => <div />)`,
    'alias the imported `Readonly`',
  ],
  'react-value-utility.tsx': [
    `import { Readonly } from './external-utility'
interface Large { ${members(names(9))} }
export function Card(props: Readonly<Large>) { return <div>{props.p1}{Readonly}</div> }`,
    'alias the imported `Readonly`',
  ],
  'react-type-utility.tsx': [
    `import type { Empty as Required } from './external-utility'
interface Large { ${members(names(9))} }
export function Card(props: Required<Large>) { return <div /> }`,
    'alias the imported `Required`',
  ],
  'react-utility-heritage.tsx': [
    `import { type Empty as Partial } from './external-utility'
interface Base { ${members(names(9))} }
interface CardProps extends Partial<Base> { own: string }
export function Card(props: CardProps) { return <div>{props.own}</div> }
export function Other(props: CardProps) { return <div>{props.own}</div> }`,
    'alias the imported `Partial`',
    'alias the imported `Partial`',
  ],
  'svelte-utility.svelte': [
    svelte(
      `import type { Empty as Readonly } from './external-utility'
let props: Readonly<{ ${members(names(9))} }> = $props()`,
    ),
    'alias the imported `Readonly`',
  ],
  'astro-utility.astro': [
    astro(
      `import type { Empty as Partial } from './external-utility'
type Props = Partial<{ ${members(names(9))} }>
const props = Astro.props`,
    ),
    'alias the imported `Partial`',
  ],
  'external-utility-heritage-govstructure.tsx': [
    `import type { Empty as ExternalReadonly } from './external-utility'\ninterface Base { ${members(names(9))} }\ninterface CardProps extends ExternalReadonly<Base> { own: string }\nexport function Card(props: CardProps) { return <div>{props.own}</div> }\n`,
    "`ExternalReadonly` is imported from './external-utility'",
  ],
  'shadowed-fc-type.tsx': [
    `${IMPORT_REACT}
type Props = { ${members(names(9))} }
function build() { type FC<T> = () => React.JSX.Element; const Card: FC<Props> = () => <div />; return Card }`,
    ' 9 application-defined',
  ],
  'structural-component-static-fields.tsx': [
    `${IMPORT_REACT}
type Callable = { (props: { p1: string }): { type: string; props: unknown; key: string | null }; ${members(names(9)).replaceAll(': string', '?: string')} }
export const Card = memo<Callable>(() => <div /> as React.ReactElement<unknown, string>)`,
    NOT_ELEMENT,
  ],
}
