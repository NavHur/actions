// Adopted from NavHur/HiveFront (a9ccc64), less entries the other tables hold:
//   scripts/max-props-fixtures.mjs
//   scripts/max-props-template-fixtures.mjs
//   scripts/max-props-default-fixtures.mjs
//   scripts/max-props-negative-fixtures.mjs
// Each entry pins what this rule reports, which may differ from what that repo expected.
import { IMPORT_REACT, members, names } from './fixture-sources.mjs'

export const exactForms = {
  'react-memo-identity-props-actual.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Wide { ${members(names(n))} } type Identity<T> = T; export const Card = memo<Identity<Wide>>((props => <div/>) satisfies FC<Wide>);`,
    ' 9 application-defined',
  ],
  'react-memo-repeated-identity-props.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Wide { ${members(names(n))} } type Id<T> = T; export const Card = memo<Id<Id<Wide>>>((props => <div/>) satisfies FC<Wide>);`,
    ' 9 application-defined',
  ],
  'react-memo-distinct-identity-props.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Wide { ${members(names(n))} } type Id<T> = T; type Other<T> = T; export const Card = memo<Id<Other<Wide>>>((props => <div/>) satisfies FC<Wide>);`,
    ' 9 application-defined',
  ],
  'react-memo-repeated-identity-callable.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Wide { ${members(names(n))} } type Id<T> = T; export const Card = memo<Id<Id<FC<Wide>>>>((props => <div/>) satisfies FC<Wide>);`,
    ' 9 application-defined',
  ],
  'react-memo-distinct-identity-callable.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Wide { ${members(names(n))} } type Id<T> = T; type Other<T> = T; export const Card = memo<Id<Other<FC<Wide>>>>((props => <div/>) satisfies FC<Wide>);`,
    ' 9 application-defined',
  ],
  'react-memo-identity-function-type.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Wide { ${members(names(n))} } type Id<T> = T; type Callable<P> = Id<(props: P) => React.ReactNode>; export const Card = memo<Callable<Wide>>((props => <div/>) satisfies FC<Wide>);`,
    ' 9 application-defined',
  ],
  'react-memo-identity-call-signature.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Wide { ${members(names(n))} } type Id<T> = T; type Callable<P> = Id<{ (props: P): React.ReactNode }>; export const Card = memo<Callable<Wide>>((props => <div/>) satisfies FC<Wide>);`,
    ' 9 application-defined',
  ],
  'react-memo-repeated-wrapper-callable.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Wide { ${members(names(n))} } type Id<T> = T; type Wrap<T> = Id<T>; export const Card = memo<Wrap<Wrap<FC<Wide>>>>((props => <div/>) satisfies FC<Wide>);`,
    ' 9 application-defined',
  ],
  'react-memo-identity-default-function.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Wide { ${members(names(n))} } type Id<T> = T; type Callable<P, C = Id<(props: P) => React.ReactNode>> = C; export const Card = memo<Callable<Wide>>((props => <div/>) satisfies FC<Wide>);`,
    ' 9 application-defined',
  ],
  'react-memo-identity-default-signature.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Wide { ${members(names(n))} } type Id<T> = T; type Callable<P, C = Id<{ (props: P): React.ReactNode }>> = C; export const Card = memo<Callable<Wide>>((props => <div/>) satisfies FC<Wide>);`,
    ' 9 application-defined',
  ],
  'react-memo-self-default-props.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Wide { ${members(names(n))} } type Id<T = Id<Wide>> = T; export const Card = memo<Id>((props => <div/>) satisfies FC<Wide>);`,
    ' 9 application-defined',
  ],
  'react-memo-self-default-intersection.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Wide { ${members(names(n))} } type Id<T = Id<Wide> & {}> = T; export const Card = memo<Id>((props => <div/>) satisfies FC<Wide>);`,
    ' 9 application-defined',
  ],
  'react-memo-self-default-union.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Wide { ${members(names(n))} } type Id<T = Id<Wide> | never> = T; export const Card = memo<Id>((props => <div/>) satisfies FC<Wide>);`,
    ' 9 application-defined',
  ],
  'react-memo-self-default-callable.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Wide { ${members(names(n))} } type Id<T = Id<FC<Wide>>> = T; export const Card = memo<Id>((props => <div/>) satisfies FC<Wide>);`,
    ' 9 application-defined',
  ],
  'react-memo-dependent-default-props.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Wide { ${members(names(n))} } type Id<T, U = Id<T, T>> = U; export const Card = memo<Id<Wide>>((props => <div/>) satisfies FC<Wide>);`,
    ' 9 application-defined',
  ],
  'react-memo-dependent-default-callable.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Wide { ${members(names(n))} } type Id<T, U = Id<FC<T>, FC<T>>> = U; export const Card = memo<Id<Wide>>((props => <div/>) satisfies FC<Wide>);`,
    ' 9 application-defined',
  ],
  'react-memo-repeated-default-identity-props.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Wide { ${members(names(n))} } type Id<T, U = T> = U; export const Card = memo<Id<Id<Wide>>>((props => <div/>) satisfies FC<Wide>);`,
    ' 9 application-defined',
  ],
  'react-memo-repeated-default-identity-callable.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Wide { ${members(names(n))} } type Id<T, U = T> = U; export const Card = memo<Id<Id<FC<Wide>>>>((props => <div/>) satisfies FC<Wide>);`,
    ' 9 application-defined',
  ],
  'react-memo-repeated-default-self-props.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Wide { ${members(names(n))} } type Id<T, U = Id<T, T>> = U; export const Card = memo<Id<Id<Wide>>>((props => <div/>) satisfies FC<Wide>);`,
    ' 9 application-defined',
  ],
  'react-memo-repeated-default-self-callable.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Wide { ${members(names(n))} } type Id<T, U = Id<T, T>> = U; export const Card = memo<Id<Id<FC<Wide>>>>((props => <div/>) satisfies FC<Wide>);`,
    ' 9 application-defined',
  ],
  'react-memo-repeated-default-readonly-props.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Wide { ${members(names(n))} } type Id<T, U = Readonly<T>> = U; export const Card = memo<Id<Id<Wide>>>((props => <div/>) satisfies FC<Wide>);`,
    ' 9 application-defined',
  ],
  'react-memo-identity-props-default.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Wide { ${members(names(n))} } type Identity<T = Wide> = T; export const Card = memo<Identity>((props => <div/>) satisfies FC<Wide>);`,
    ' 9 application-defined',
  ],
  'react-memo-identity-callable-actual.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Wide { ${members(names(n))} } type Identity<T> = T; export const Card = memo<Identity<FC<Wide>>>((props => <div/>) satisfies FC<Wide>);`,
    ' 9 application-defined',
  ],
  'react-memo-identity-callable-default.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Wide { ${members(names(n))} } type Identity<T = FC<Wide>> = T; export const Card = memo<Identity>((props => <div/>) satisfies FC<Wide>);`,
    ' 9 application-defined',
  ],
  'react-memo-generic-callable.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Props { ${members(names(n))} } type Callable<P> = FC<P>; const Card = memo<Callable<Props>>(props => <div/>);`,
    '`P` is not declared in this module',
  ],
  'react-memo-utility-callable.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Props { ${members(names(n))} } type Callable<P> = FC<Readonly<P>>; const Card = memo<Callable<Props>>((props: Parameters<Callable<Props>>[0]) => <div/>);`,
    'its type is an indexed access type, which needs type evaluation',
  ],
  'react-memo-default-callable.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Props { ${members(names(n))} } type Callable<P, Q = P> = FC<Q>; const Card = memo<Callable<Props>>((props: Parameters<Callable<Props>>[0]) => <div/>);`,
    'its type is an indexed access type, which needs type evaluation',
  ],
  'react-memo-intersection-callable-hivefront.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Props { ${members(names(n - 1))} } type Callable<P> = FC<P & { extra: string }>; const Card = memo<Callable<Props>>((props: Parameters<Callable<Props>>[0]) => <div/>);`,
    'its type is an indexed access type, which needs type evaluation',
  ],
  'react-memo-opaque-intersection-local.tsx': [
    (n) =>
      `${IMPORT_REACT}; import type { External } from './external'; type Alias = External & { ${members(names(n))} }; const Card = memo<Alias>(props => <div/>);`,
  ],
  'react-memo-opaque-inheritance-local.tsx': [
    (n) =>
      `${IMPORT_REACT}; import type { External } from './external'; interface Alias extends External { ${members(names(n))} } const Card = memo<Alias>(props => <div/>);`,
  ],
  'react-memo-generic-inherited-callable.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Props { ${members(names(n))} } interface Callable<P> extends FC<P> {} type Alias<Q> = Callable<Q>; const Card = memo<Alias<Props>>(props => <div/>);`,
    '`P` is not declared in this module',
  ],
  'react-memo-typeof-satisfies.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Wide { ${members(names(n))} } interface Narrow { p1: string } const original = memo<Wide>((props => <div/>) satisfies FC<Narrow>); const Card = memo<typeof original>(props => <div/>);`,
    ' 9 application-defined',
    ' 9 application-defined',
  ],
}

export const exactReports = {
  'imported-Readonly-hivefront.tsx': [
    `import type { Readonly } from './external'; type Props = Readonly<{ p1: string }>; function Card(props: Props) { return <div/>; }`,
    'alias the imported `Readonly`',
  ],
  'inherited-Readonly.tsx': [
    `import type { Readonly } from './external'; interface Props extends Readonly<{ p1: string }> {} function Card(props: Props) { return <div/>; }`,
    'alias the imported `Readonly`',
  ],
  'imported-Partial-hivefront.tsx': [
    `import type { Partial } from './external'; type Props = Partial<{ p1: string }>; function Card(props: Props) { return <div/>; }`,
    'alias the imported `Partial`',
  ],
  'inherited-Partial.tsx': [
    `import type { Partial } from './external'; interface Props extends Partial<{ p1: string }> {} function Card(props: Props) { return <div/>; }`,
    'alias the imported `Partial`',
  ],
  'imported-Required-hivefront.tsx': [
    `import type { Required } from './external'; type Props = Required<{ p1: string }>; function Card(props: Props) { return <div/>; }`,
    'alias the imported `Required`',
  ],
  'inherited-Required.tsx': [
    `import type { Required } from './external'; interface Props extends Required<{ p1: string }> {} function Card(props: Props) { return <div/>; }`,
    'alias the imported `Required`',
  ],
  'aliased-utility-hivefront.tsx': [
    `import type { Readonly as ExternalReadonly } from './external'; type Props = ExternalReadonly<{ ${members(names(9))} }>; function Card(props: Props) { return <div/>; }`,
    "`ExternalReadonly` is imported from './external'",
  ],
  'react-satisfies-narrow-explicit.tsx': [
    `${IMPORT_REACT}\ninterface Wide { ${members(names(9))} }\ninterface Narrow { p1: string }\nexport const Card = ((props: Narrow) => <div>{props.p1}</div>) satisfies FC<Wide>\nconst test = <Card p1="a" />\n`,
    ' 9 application-defined',
  ],
  'react-memo-satisfies-narrow.tsx': [
    `${IMPORT_REACT}; interface Wide { ${members(names(9))} } interface Narrow { p1: string } export const Card = memo<Narrow>(props => <div/>) satisfies FC<Wide>;`,
    ' 9 application-defined',
  ],
}
