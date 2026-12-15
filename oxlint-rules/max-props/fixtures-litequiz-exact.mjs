// Adopted from NavHur/LiteQuiz (d694bbd), less entries the other tables hold:
//   tools/oxlint-plugin/max-props.fixtures.js
// Each entry pins what this rule reports, which may differ from what that repo expected.
import { IMPORT_REACT, members, names } from './fixture-sources.mjs'

const callableMemo = (n, componentType, declaration = '') =>
  `${IMPORT_REACT}\ninterface Props { ${members(names(n))} }\n${declaration}\nexport const Card = memo<${componentType}>(() => <div />)\n`

const MIXED_UNION = 'it is a union of component and props types'

export const exactForms = {
  'react-memo-mixed-union-litequiz.tsx': [
    (n) =>
      callableMemo(
        n,
        'MaybeCallable',
        'type MaybeCallable = Props | ((props: { label: string }) => null)',
      ),
    MIXED_UNION,
  ],
  'react-memo-never-alias-union.tsx': [
    (n) => callableMemo(n, 'FC<Props> | Empty', 'type Empty = never'),
    MIXED_UNION,
  ],
  'react-memo-nested-never-union.tsx': [
    (n) => callableMemo(n, 'FC<Props> | (never | never)', ''),
    MIXED_UNION,
  ],
  'react-memo-composed-never-alias.tsx': [
    (n) => callableMemo(n, 'FC<Props> | Empty', 'type Empty = never | never'),
    MIXED_UNION,
  ],
  'react-memo-never-intersection.tsx': [
    (n) => callableMemo(n, 'FC<Props> | Empty', 'type Empty = never & { x: string }'),
    MIXED_UNION,
  ],
}

export const exactReports = {
  'Readonly-8-reference.tsx': [
    `import type { Readonly } from './other'
interface Base { p1: string; p2: string; p3: string; p4: string; p5: string; p6: string; p7: string; p8: string }
type Props = Readonly<Base>
export const Card = (props: Props) => <div>{props.p1}</div>`,
    'alias the imported `Readonly`',
  ],
  'Readonly-8-heritage.tsx': [
    `import type { Readonly } from './other'
interface Base { p1: string; p2: string; p3: string; p4: string; p5: string; p6: string; p7: string; p8: string }
interface Props extends Readonly<Base> {}
export const Card = (props: Props) => <div>{props.p1}</div>`,
    'alias the imported `Readonly`',
  ],
  'Readonly-9-reference.tsx': [
    `import type { Readonly } from './other'
interface Base { ${members(names(9))} }
type Props = Readonly<Base>
export const Card = (props: Props) => <div>{props.p1}</div>`,
    'alias the imported `Readonly`',
  ],
  'Readonly-9-heritage.tsx': [
    `import type { Readonly } from './other'
interface Base { ${members(names(9))} }
interface Props extends Readonly<Base> {}
export const Card = (props: Props) => <div>{props.p1}</div>`,
    'alias the imported `Readonly`',
  ],
  'Partial-8-reference.tsx': [
    `import type { Partial } from './other'
interface Base { p1: string; p2: string; p3: string; p4: string; p5: string; p6: string; p7: string; p8: string }
type Props = Partial<Base>
export const Card = (props: Props) => <div>{props.p1}</div>`,
    'alias the imported `Partial`',
  ],
  'Partial-8-heritage.tsx': [
    `import type { Partial } from './other'
interface Base { p1: string; p2: string; p3: string; p4: string; p5: string; p6: string; p7: string; p8: string }
interface Props extends Partial<Base> {}
export const Card = (props: Props) => <div>{props.p1}</div>`,
    'alias the imported `Partial`',
  ],
  'Partial-9-reference.tsx': [
    `import type { Partial } from './other'
interface Base { ${members(names(9))} }
type Props = Partial<Base>
export const Card = (props: Props) => <div>{props.p1}</div>`,
    'alias the imported `Partial`',
  ],
  'Partial-9-heritage.tsx': [
    `import type { Partial } from './other'
interface Base { ${members(names(9))} }
interface Props extends Partial<Base> {}
export const Card = (props: Props) => <div>{props.p1}</div>`,
    'alias the imported `Partial`',
  ],
  'Required-8-reference.tsx': [
    `import type { Required } from './other'
interface Base { p1: string; p2: string; p3: string; p4: string; p5: string; p6: string; p7: string; p8: string }
type Props = Required<Base>
export const Card = (props: Props) => <div>{props.p1}</div>`,
    'alias the imported `Required`',
  ],
  'Required-8-heritage.tsx': [
    `import type { Required } from './other'
interface Base { p1: string; p2: string; p3: string; p4: string; p5: string; p6: string; p7: string; p8: string }
interface Props extends Required<Base> {}
export const Card = (props: Props) => <div>{props.p1}</div>`,
    'alias the imported `Required`',
  ],
  'Required-9-reference.tsx': [
    `import type { Required } from './other'
interface Base { ${members(names(9))} }
type Props = Required<Base>
export const Card = (props: Props) => <div>{props.p1}</div>`,
    'alias the imported `Required`',
  ],
  'Required-9-heritage.tsx': [
    `import type { Required } from './other'
interface Base { ${members(names(9))} }
interface Props extends Required<Base> {}
export const Card = (props: Props) => <div>{props.p1}</div>`,
    'alias the imported `Required`',
  ],
  'multipleComponents.tsx': [
    `
export function First(props: { ${members(names(9))} }) { return <div /> }
export function AtLimit(props: { p1: string; p2: string; p3: string; p4: string; p5: string; p6: string; p7: string; p8: string }) { return <div /> }
export const Second = (props: { ${members(names(9))}; p10: string }) => <div />
`,
    'Component `First` has 9',
    'Component `Second` has 10',
  ],
  'react-local-type-namespace.tsx': [
    `namespace React { export type FC<T> = () => null }\ninterface Props { ${members(names(9))} }\nexport const Card: React.FC<Props> = () => null`,
    '`React` is not a resolved component or props type in this module',
  ],
}
