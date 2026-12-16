// Adopted from NavHur/HiveFront (a9ccc64), less entries the other tables hold:
//   scripts/max-props-fixtures.mjs
//   scripts/max-props-template-fixtures.mjs
//   scripts/max-props-default-fixtures.mjs
//   scripts/max-props-negative-fixtures.mjs
// Each entry pins what this rule reports, which may differ from what that repo expected.
import { IMPORT_REACT, members, names } from './fixture-sources.mjs'

function zeroPropsMemo(declarations, props) {
  const wide = names(9)
    .map((name) => name + '?: string')
    .join('; ')
  return `${IMPORT_REACT}; ${declarations} interface Wide { ${wide} } export const Card = memo<${props}>((props => <div/>) satisfies FC<Wide>);`
}

export const exactReports = {
  'react-memo-imported-narrow.tsx': [
    `${IMPORT_REACT}; import type { Narrow } from './external'; interface Wide { ${members(names(9))} } export const Card = memo<Narrow>(props => <div/>) satisfies FC<Wide>;`,
    ' 9 application-defined',
  ],
  'react-memo-imported-narrow-inner.tsx': [
    zeroPropsMemo("import type { Narrow } from './external';", 'Narrow'),
    ' 9 application-defined',
  ],
  'react-memo-imported-narrow-alias.tsx': [
    zeroPropsMemo("import type { Narrow } from './external'; type Alias = Narrow;", 'Alias'),
    ' 9 application-defined',
  ],
  'react-memo-imported-narrow-intersection.tsx': [
    zeroPropsMemo("import type { Narrow } from './external'; type Alias = Narrow & {};", 'Alias'),
    ' 9 application-defined',
  ],
  'react-memo-imported-narrow-inheritance.tsx': [
    zeroPropsMemo(
      "import type { Narrow } from './external'; interface Alias extends Narrow {}",
      'Alias',
    ),
    ' 9 application-defined',
  ],
  'react-memo-unresolved-typeof-context.tsx': [
    `${IMPORT_REACT}; import { original } from './external'; interface Props { ${members(names(9))} } const Card = memo<typeof original>((props => <div/>) satisfies FC<Props>);`,
    ' 9 application-defined',
  ],
  'react-memo-unresolved-query-alias.tsx': [
    `${IMPORT_REACT}; import { original } from './external'; interface Props { ${members(names(9))} } type Alias = typeof original; type Chain = Alias; const Card = memo<Chain>((props => <div/>) satisfies FC<Props>);`,
    ' 9 application-defined',
  ],
  'react-memo-unresolved-reference-alias.tsx': [
    `${IMPORT_REACT}; import type { ExternalCallable } from './external'; interface Props { ${members(names(9))} } type Alias = ExternalCallable; const Card = memo<Alias>((props => <div/>) satisfies FC<Props>);`,
    ' 9 application-defined',
  ],
  'react-memo-unresolved-callable-intersection.tsx': [
    `${IMPORT_REACT}; import type { ExternalCallable } from './external'; interface Props { ${members(names(9))} } type Alias = ExternalCallable & {}; const Card = memo<Alias>((props => <div/>) satisfies FC<Props>);`,
    ' 9 application-defined',
  ],
  'react-memo-unresolved-callable-inheritance.tsx': [
    `${IMPORT_REACT}; import type { ExternalCallable } from './external'; interface Props { ${members(names(9))} } interface Alias extends ExternalCallable {} const Card = memo<Alias>((props => <div/>) satisfies FC<Props>);`,
    ' 9 application-defined',
  ],
  'react-memo-zero-props-alias.tsx': [
    zeroPropsMemo('type Empty = {}; type Alias = Empty;', 'Alias'),
    ' 9 application-defined',
  ],
  'react-memo-zero-props-generic-actual.tsx': [
    zeroPropsMemo('type Empty = {}; type Identity<T> = T;', 'Identity<Empty>'),
    ' 9 application-defined',
  ],
  'react-memo-repeated-identity-empty.tsx': [
    zeroPropsMemo('type Id<T> = T;', 'Id<Id<{}>>'),
    ' 9 application-defined',
  ],
  'react-memo-repeated-identity-opaque.tsx': [
    zeroPropsMemo("import type { Narrow } from './external'; type Id<T> = T;", 'Id<Id<Narrow>>'),
    ' 9 application-defined',
  ],
  'react-recursive-partial-default.tsx': [
    `type Id<T, U = Id<T>> = U; export function Card(props: Id<string>) { return <div/>; }`,
    '`U` is not declared in this module',
  ],
  'react-recursive-indirect-default.tsx': [
    `type Id<T = Other> = T; type Other = Id; export function Card(props: Id) { return <div/>; }`,
    '`T` is not declared in this module',
  ],
  'react-recursive-alias.tsx': [
    `type Id<T> = T; type Loop = Id<Loop>; function Card(props: Loop) { return <div/>; }`,
    '`T` is not declared in this module',
  ],
  'react-expanding-alias.tsx': [
    `${IMPORT_REACT}; type Id<T> = T; type Loop<T> = Id<Loop<Id<T>>>; const Card = memo<Loop<{}>>(props => <div/>);`,
    '`T` is not a resolved component or props type in this module',
  ],
  'react-memo-zero-props-generic-default.tsx': [
    zeroPropsMemo('type Identity<T = {}> = T;', 'Identity'),
    ' 9 application-defined',
  ],
  'react-memo-typeof-narrow-binding.tsx': [
    `${IMPORT_REACT}; interface Narrow { p1: string } interface Wide extends Narrow { ${names(
      8,
      'extra',
    )
      .map((name) => `${name}?: string`)
      .join(
        '; ',
      )} } const original: FC<Narrow> = (props: Wide) => <div/>; const Card = memo<typeof original>((props: Parameters<typeof original>[0]) => <div/>);`,
    ' 9 application-defined',
  ],
  'react-import-equals-namespace.tsx': [
    `namespace Local { export type FC<P> = (props: { p1: string }) => import('react').ReactNode; } import React = Local; interface Props { ${members(names(9))} } const Card: React.FC<Props> = props => <div/>;`,
    ' 9 application-defined',
  ],
  'local-react-type-namespace.tsx': [
    `namespace React { export type FC<P> = (props: { p1: string }) => JSX.Element; } interface Props { ${members(names(9))} } export const Card: React.FC<Props> = props => <div/>;`,
    '`React` is not a resolved component or props type in this module',
  ],
}
