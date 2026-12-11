// React forms the per-repo copies demanded: wrappers bound through imports, aliases and
// the scope manager; memo<T> read as a component type or as props; anonymous components.
import { IMPORT_REACT, members, names } from './fixture-sources.mjs'

const props = (n) => `interface CardProps { ${members(names(n))} }`
const statics = members(names(9, 'static')).replaceAll(':', '?:')
const IMPORT_TYPES = `import type { ReactElement, ReactNode } from 'react'`

// Forms whose count must reach the limit; test.mjs expects 0 reports at n=8, 1 at n=9.
export const boundaryForms = {
  'react-anonymous-default-satisfies.tsx': (n) =>
    `${IMPORT_REACT}
${props(n)}
export default ((props) => <div>{props.p1}</div>) satisfies FC<CardProps>`,
  'react-memo-annotated-reference.tsx': (n) =>
    `${IMPORT_REACT}
${props(n)}
const inner: FC<CardProps> = props => <div>{props.p1}</div>
export const Card = memo(inner)`,
  'react-memo-annotated-typeof.tsx': (n) =>
    `${IMPORT_REACT}
${props(n)}
const inner: FC<CardProps> = props => <div>{props.p1}</div>
export const Card = memo<typeof inner>(props => <div>{props.p1}</div>)`,
  'react-memo-record.tsx': (n) =>
    `${IMPORT_REACT}
export const Card = memo<Record<${names(n)
      .map((name) => `'${name}'`)
      .join(' | ')}, string>>(props => <div>{props.p1}</div>)`,
  'react-memo-pick.tsx': (n) =>
    `${IMPORT_REACT}
${props(n + 1)}
export const Card = memo<Pick<CardProps, ${names(n)
      .map((name) => `'${name}'`)
      .join(' | ')}>>(props => <div>{props.p1}</div>)`,
  'react-memo-omit.tsx': (n) =>
    `${IMPORT_REACT}
interface CardProps { ${members(names(n))}; dropped: string }
export const Card = memo<Omit<CardProps, 'dropped'>>(props => <div>{props.p1}</div>)`,
  'react-memo-jsx-element.tsx': (n) =>
    `${IMPORT_REACT}
${props(n)}
export const Card = memo<(props: CardProps) => JSX.Element>(props => <div>{props.p1}</div>)`,
  'react-memo-render-alias.tsx': (n) =>
    `${IMPORT_REACT}
import type { ReactElement as Rendered } from 'react'
${props(n)}
export const Card = memo<(props: CardProps) => Rendered>(props => <div>{props.p1}</div>)`,

  'react-anonymous-default-function.tsx': (n) =>
    `export default function ({ ${names(n).join(', ')} }: Record<string, string>) {\n  return <div>{p1}</div>\n}\n`,
  'react-anonymous-default-arrow.tsx': (n) =>
    `export default ({ ${names(n).join(', ')} }: Record<string, string>) => <div>{p1}</div>\n`,
  'react-anonymous-default-no-jsx.tsx': (n) =>
    `export default function ({ ${names(n).join(', ')} }: Record<string, string>) {\n  return String(p1)\n}\n`,
  'react-default-memo-function.tsx': (n) =>
    `${IMPORT_REACT}\n${props(n)}\nexport default memo(function Card(props: CardProps) {\n  return <div>{props.p1}</div>\n})\n`,
  'react-default-memo-reference.tsx': (n) =>
    `${IMPORT_REACT}\n${props(n)}\nfunction Card(props: CardProps) {\n  return <div>{props.p1}</div>\n}\nexport default memo(Card)\n`,
  'react-memo-lowercase-reference.tsx': (n) =>
    `${IMPORT_REACT}\n${props(n)}\nconst inner = (props: CardProps) => <div>{props.p1}</div>\nexport const Card = memo(inner)\n`,
  'react-assigned-wrapper.tsx': (n) =>
    `${IMPORT_REACT}\n${props(n)}\nexport const Card: Record<string, unknown> = {}\nCard.Item = memo((props: CardProps) => <div>{props.p1}</div>)\n`,
  'react-memo-import-alias.tsx': (n) =>
    `import { memo as wrap } from 'react'\n${props(n)}\nexport const Card = wrap((props: CardProps) => <div>{props.p1}</div>)\n`,
  'react-memo-string-import.tsx': (n) =>
    `import { 'memo' as wrap } from 'react'\n${props(n)}\nexport const Card = wrap((props: CardProps) => <div>{props.p1}</div>)\n`,
  'react-namespace-memo.tsx': (n) =>
    `import * as R from 'react'\n${props(n)}\nexport const Card = R.memo((props: CardProps) => <div>{props.p1}</div>)\n`,
  'react-import-equals-memo.tsx': (n) =>
    `import R = require('react')\n${props(n)}\nexport const Card = R.memo((props: CardProps) => <div>{props.p1}</div>)\n`,
  'react-memo-const-alias.tsx': (n) =>
    `import * as R from 'react'\nconst wrap = R.memo\n${props(n)}\nexport const Card = wrap((props: CardProps) => <div>{props.p1}</div>)\n`,
  'react-memo-destructured-alias.tsx': (n) =>
    `import R from 'react'\nconst { memo: wrap } = R\n${props(n)}\nexport const Card = wrap((props: CardProps) => <div>{props.p1}</div>)\n`,
  'react-memo-type-shadow.tsx': (n) =>
    `${IMPORT_REACT}\ntype wrap = string\nconst wrap = memo\n${props(n)}\nexport function make() {\n  type memo = number\n  return wrap((props: CardProps) => <div>{props.p1}</div>)\n}\n`,
  'react-ambient-react-fc.tsx': (n) =>
    `${props(n)}\nexport const Card: React.FC<CardProps> = (props) => <div>{props.p1}</div>\n`,
  'react-fc-import-alias.tsx': (n) =>
    `import type { FC as Component } from 'react'\n${props(n)}\nexport const Card: Component<CardProps> = (props) => <div>{props.p1}</div>\n`,
  'react-fc-local-alias.tsx': (n) =>
    `${IMPORT_REACT}\n${props(n)}\ntype Component = FC<CardProps>\nexport const Card: Component = (props) => <div>{props.p1}</div>\n`,
  'react-satisfies-fc.tsx': (n) =>
    `${IMPORT_REACT}\n${props(n)}\nexport const Card = ((props) => <div>{props.p1}</div>) satisfies FC<CardProps>\n`,
  'react-memo-fc-argument.tsx': (n) =>
    `${IMPORT_REACT}\n${props(n)}\nexport const Card = memo<FC<CardProps>>((props) => <div>{props.p1}</div>)\n`,
  'react-memo-function-type.tsx': (n) =>
    `${IMPORT_REACT}\n${IMPORT_TYPES}\n${props(n)}\nexport const Card = memo<(props: CardProps) => ReactNode>((props) => <div>{props.p1}</div>)\n`,
  'react-memo-inherited-call-signature.tsx': (n) =>
    `${IMPORT_REACT}\n${IMPORT_TYPES}\n${props(n)}\ninterface Base { (props: CardProps): ReactElement }\ninterface Callable extends Base { displayName?: string }\nexport const Card = memo<Callable>((props) => <div>{props.p1}</div>)\n`,
  'react-memo-statics.tsx': (n) =>
    `${IMPORT_REACT}\n${props(n)}\ntype Callable = FC<CardProps> & { ${statics} }\nexport const Card = memo<Callable>((props) => <div>{props.p1}</div>)\n`,
  'react-memo-wider-than-inner.tsx': (n) =>
    `${IMPORT_REACT}\n${props(n)}\nexport const Card = memo<CardProps>(forwardRef<HTMLDivElement, { p1: string }>((props, ref) => <div ref={ref}>{props.p1}</div>))\n`,
  'react-fc-wider-than-memo.tsx': (n) =>
    `${IMPORT_REACT}\n${props(n)}\nexport const Card: FC<CardProps> = memo<{ p1: string }>((props) => <div>{props.p1}</div>)\n`,
  'react-memo-typeof.tsx': (n) =>
    `${IMPORT_REACT}\n${props(n)}\nconst inner = (props: CardProps) => <div>{props.p1}</div>\nexport const Card = memo<typeof inner>((props) => <div>{props.p1}</div>)\n`,
  'react-memo-opaque-argument.tsx': (n) =>
    `${IMPORT_REACT}\nimport type { External } from './external'\n${props(n)}\nexport const Card = memo<External>(forwardRef<HTMLDivElement, CardProps>((props, ref) => <div ref={ref}>{props.p1}</div>))\n`,
  'react-memo-props-argument-arrow.tsx': (n) =>
    `${IMPORT_REACT}\n${props(n)}\nexport const Card = memo<CardProps>((props) => <div>{props.p1}</div>)\n`,
  'react-export-default-interface.tsx': (n) =>
    `export default interface CardProps { ${members(names(n))} }\nexport function Card(props: CardProps) {\n  return <div>{props.p1}</div>\n}\n`,
  'react-extends-readonly.tsx': (n) =>
    `interface Base { ${members(names(n - 1))} }\ninterface CardProps extends Readonly<Base> { own: string }\nexport function Card(props: CardProps) {\n  return <div>{props.own}</div>\n}\n`,
  'react-local-readonly.tsx': (n) =>
    `interface Readonly { ${members(names(n))} }\nexport function Card(props: Readonly) {\n  return <div>{props.p1}</div>\n}\n`,
  'react-omit.tsx': (n) =>
    `interface Base { ${members(names(n))}; dropped: string }\nexport function Card(props: Omit<Base, 'dropped'>) {\n  return <div>{props.p1}</div>\n}\n`,
  'react-pick.tsx': (n) =>
    `interface Base { ${members(names(n + 3))} }\nexport function Card(props: Pick<Base, ${names(n)
      .map((name) => `'${name}'`)
      .join(' | ')}>) {\n  return <div>{props.p1}</div>\n}\n`,
  'react-record-keys.tsx': (n) =>
    `export function Card(props: Record<${names(n)
      .map((name) => `'${name}'`)
      .join(' | ')}, string>) {\n  return <div>{props.p1}</div>\n}\n`,
  'react-duplicate-keys.tsx': (n) =>
    `export function Card({ ${names(n).join(', ')}, p1: alias, ['p1']: quoted, [\`p1\`]: template }: Record<string, string>) {\n  return <div>{alias}{quoted}{template}</div>\n}\n`,
  'react-memo-ambient-callable.tsx': (n) =>
    `export type React = string\nimport { memo } from 'react'\ninterface Props { ${members(names(n))} }\ntype Renderer = (props: Props) => React.ReactNode\nexport const Card = memo<Renderer>(() => null)`,
}

// Shapes the rule must never report, written once each into ok/.
export const neverReported = {
  'react-lowercase-default.tsx': `const format = ({ ${names(12).join(', ')} }: Record<string, string>) => p1\nexport default format\n`,
  'react-local-memo.tsx': `${props(12)}\nfunction memo<T>(value: T) {\n  return value\n}\nexport const Card = memo((props: CardProps) => <div>{props.p1}</div>)\n`,
  'react-parameter-shadows-memo.tsx': `${IMPORT_REACT}\n${props(12)}\nexport function helper(memo: <T>(value: T) => T) {\n  return memo((props: CardProps) => <div>{props.p1}</div>)\n}\n`,
  'react-memo-from-helpers.tsx': `import { memo } from './helpers'\n${props(12)}\nexport const Card = memo((props: CardProps) => <div>{props.p1}</div>)\n`,
  'react-foreign-react-namespace.tsx': `import * as React from './other'\n${props(12)}\nexport const Card: React.FC<CardProps> = (props) => <div>{props.p1}</div>\nexport const Other = React.memo((props: CardProps) => <div>{props.p1}</div>)\n`,
  'react-ambient-jsx-annotation.tsx': `${props(12)}\nexport const Card = ((props) => <div>{props.p1}</div>) satisfies JSX.Whatever<CardProps>\n`,
  'react-function-local-fc.tsx': `${props(12)}\nexport function build() {\n  type FC<T> = (value: T) => T\n  const Config: FC<CardProps> = (value) => value\n  return Config\n}\n`,
  'react-memo-statics-only.tsx': `${IMPORT_REACT}\ntype Callable = FC<{ title: string }> & { ${statics} }\nexport const Card = memo<Callable>((props) => <div>{props.title}</div>)\n`,
  'react-cyclic-interfaces.tsx': `interface A extends B { a: string }\ninterface B extends A { b: string }\nexport function Card(props: A) {\n  return <div>{props.a}</div>\n}\n`,
  'react-package-omit.tsx': `${IMPORT_REACT}\nexport function Button(props: Omit<ComponentProps<'button'>, 'type'>) {\n  return <button {...props} />\n}\n`,
}

// Files whose reports are listed exactly: one expected substring per report.
export const exactReports = {
  'react-local-react-namespace.tsx': [
    `namespace React {\n  export type FC<P> = (props: P) => null\n}\n${props(12)}\nexport const Card: React.FC<CardProps> = (props) => null\n`,
    'not a resolved component or props type',
  ],
  'react-local-namespace-annotation.tsx': [
    `namespace UI {\n  export type C<P> = (p: P) => null\n}\n${props(12)}\nexport const Card: UI.C<CardProps> = (props) => null\n`,
    'not a resolved component or props type',
  ],
  'react-three-components.tsx': [
    `export function First({ ${names(9).join(', ')} }: Record<string, string>) {\n  return <div>{p1}</div>\n}\nexport function Second({ ${names(8).join(', ')} }: Record<string, string>) {\n  return <div>{p1}</div>\n}\nexport function Third({ ${names(10).join(', ')} }: Record<string, string>) {\n  return <div>{p1}</div>\n}\n`,
    'Component `First` has 9',
    'Component `Third` has 10',
  ],
}
