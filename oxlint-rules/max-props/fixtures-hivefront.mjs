// Adopted from NavHur/HiveFront (a9ccc64), less entries the other tables hold:
//   scripts/max-props-fixtures.mjs
//   scripts/max-props-template-fixtures.mjs
//   scripts/max-props-default-fixtures.mjs
//   scripts/max-props-negative-fixtures.mjs
// Each entry pins what this rule reports, which may differ from what that repo expected.
import { IMPORT_REACT, astro, members, names } from './fixture-sources.mjs'

export const boundaryForms = {
  'DefaultMemoNamed.tsx': (n) =>
    `${IMPORT_REACT}\nexport default memo(function Card({ ${names(n).join(', ')} }: { ${members(names(n))} }) {\n  return <div>{p1}</div>\n})\n`,
  'DefaultAnonymous.tsx': (n) =>
    `export default function ({ ${names(n).join(', ')} }: { ${members(names(n))} }) {\n  return <div>{p1}</div>\n}\n`,
  'DefaultArrow.tsx': (n) =>
    `export default ({ ${names(n).join(', ')} }: { ${members(names(n))} }) => <div>{p1}</div>\n`,
  'memo-lowercase-inner.tsx': (n) =>
    `${IMPORT_REACT}\nconst inner = ({ ${names(n).join(', ')} }: { ${members(names(n))} }) => null\nexport const Outer = memo(inner)\n`,
  'DefaultReferencedFunction.tsx': (n) =>
    `function Card({ ${names(n).join(', ')} }: { ${members(names(n))} }) {\n  return <div>{p1}</div>\n}\nexport default Card\n`,
  'DefaultMemoReference.tsx': (n) =>
    `${IMPORT_REACT}\nfunction Card({ ${names(n).join(', ')} }: { ${members(names(n))} }) {\n  return <div>{p1}</div>\n}\nexport default memo(Card)\n`,
  'memo-pascal-reference.tsx': (n) =>
    `${IMPORT_REACT}\nfunction Card({ ${names(n).join(', ')} }: { ${members(names(n))} }) {\n  return <div>{p1}</div>\n}\nexport const Outer = memo(Card)\n`,
  'react-readonly-extends.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Base { ${members(names(n - 1, 'base'))} }\ninterface CardProps extends Readonly<Base>, ComponentProps<'div'> { p1: string }\nexport function Card(props: CardProps) {\n  return <div>{props.p1}</div>\n}\n`,
  'react-local-readonly-extends.tsx': (n) =>
    `export interface Readonly { ${members(names(n))} }
interface CardProps extends Readonly {}
export function Card(props: CardProps) { return <div>{props.p1}</div> }
`,
  'react-local-partial-extends.tsx': (n) =>
    `export interface Partial { ${members(names(n))} }
interface CardProps extends Partial {}
export function Card(props: CardProps) { return <div>{props.p1}</div> }
`,
  'react-local-required-extends.tsx': (n) =>
    `export interface Required { ${members(names(n))} }
interface CardProps extends Required {}
export function Card(props: CardProps) { return <div>{props.p1}</div> }
`,
  'react-memo-wide-reference.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Nine { ${members(names(n))} }\nfunction Card(props: object) { return <div/> }\nexport const Outer = memo<Nine>(Card)\n`,
  'react-memo-annotated-reference-hivefront.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Nine { ${members(names(n))} }\nfunction Card(props: object) { return <div/> }\nexport const Outer: FC<Nine> = memo(Card)\n`,
  'react-memo-wrapped-reference.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Nine { ${members(names(n))} }\nfunction Card(props: object) { return <div/> }\nconst Inner = memo(Card)\nexport const Outer = memo<Nine>(Inner)\n`,
  'react-memo-repeated-reference-type.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Nine { ${members(names(n))} }\nfunction Card(props: Nine) { return <div/> }\nexport const Outer = memo<Nine>(Card)\n`,
  'react-memo-bound-reference-type.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Nine { ${members(names(n))} }\nfunction Card(props: Nine) { return <div/> }\nexport const Outer: FC<Nine> = memo(Card)\n`,
  'react-memo-typeof-reference-type.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Nine { ${members(names(n))} }\nfunction Card(props: Nine) { return <div/> }\nexport const Outer: typeof Card = memo(Card)\n`,
  'react-memo-bound-arrow-reference.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Nine { ${members(names(n))} }\nexport const Card: FC<Nine> = (props) => <div/>\nexport const Outer = memo<Nine>(Card)\n`,
  'react-memo-satisfies-reference.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Nine { ${members(names(n))} }\nconst Card = ((props) => <div/>) satisfies FC<Nine>\nexport const Outer = memo<Nine>(Card)\n`,
  'react-memo-default-wide-reference.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Nine { ${members(names(n))} }\nfunction Card(props: object) { return <div/> }\nexport default memo<Nine>(Card)\n`,
  'react-forward-ref-wide-reference.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Nine { ${members(names(n))} }\nfunction Render(props: object, ref: unknown) { return <div/> }\nexport const Outer = forwardRef<HTMLDivElement, Nine>(Render)\n`,
  'react-memo-generic-hivefront.tsx': (n) =>
    `${IMPORT_REACT}\ninterface CardProps { ${members(names(n))} }\nexport const Card = memo<CardProps>(props => <div>{props.p1}</div>)\n`,
  'react-memo-component-generic.tsx': (n) =>
    `${IMPORT_REACT}\ninterface CardProps { ${members(names(n))} }\nexport const Card = memo<FC<CardProps>>(forwardRef<HTMLDivElement, CardProps>((props, ref) => <div ref={ref}>{props.p1}</div>))\n`,
  'react-memo-typeof-generic.tsx': (n) =>
    `${IMPORT_REACT}\ninterface CardProps { ${members(names(n))} }\nconst original: FC<CardProps> = props => <div>{props.p1}</div>\nexport const Card = memo<typeof original>(forwardRef<HTMLDivElement, CardProps>((props, ref) => <div ref={ref}>{props.p1}</div>))\n`,
  'react-memo-alias-hivefront.tsx': (n) =>
    `import { memo as m } from 'react'; interface Props { ${members(names(n))} } const Card = m((props: Props) => <div/>);`,
  'react-memo-string-import-hivefront.tsx': (n) =>
    `import { "memo" as m } from 'react'; interface Props { ${members(names(n))} } const Card = m((props: Props) => <div/>);`,
  'react-forward-ref-alias-hivefront.tsx': (n) =>
    `import * as R from 'react'; import { forwardRef as f } from 'react'; interface Props { ${members(names(n))} } const Card = R.memo(f<HTMLDivElement, Props>((props, ref) => <div/>));`,
  'react-memo-callable-hivefront.tsx': (n) =>
    `${IMPORT_REACT}; interface Props { ${members(names(n))} } type Callable = FC<Props>; const Card = memo<Callable>(props => <div/>);`,
  'react-memo-opaque-explicit-parameter.tsx': (n) =>
    `${IMPORT_REACT}; import type { ExternalCallable } from './external'; type Alias = ExternalCallable; interface Props { ${members(names(n))} } const Card = memo<Alias>((props: Props) => <div/>);`,
  'react-memo-inherited-callable-hivefront.tsx': (n) =>
    `${IMPORT_REACT}; interface Props { ${members(names(n))} } interface Callable extends FC<Props> {} const Card = memo<Callable>(props => <div/>);`,
  'react-memo-callable-forward-ref.tsx': (n) =>
    `${IMPORT_REACT}; interface Props { ${members(names(n))} } type Callable = FC<Props>; const Card = memo<Callable>(forwardRef<HTMLDivElement, Props>((props, ref) => <div/>));`,
  'react-memo-aliased-fc.tsx': (n) =>
    `import R, { type FC as Component } from 'react'; interface Props { ${members(names(n))} } const Card = R.memo<Component<Props>>(props => <div/>);`,
  'react-memo-call-signature.tsx': (n) =>
    `${IMPORT_REACT}; interface Props { ${members(names(n))} } type Callable = { (props: Props): React.ReactNode }; const Card = memo<Callable>(props => <div/>);`,
  'react-memo-typeof-function.tsx': (n) =>
    `${IMPORT_REACT}; interface Props { ${members(names(n))} } function original(props: Props) { return <div/>; } const Card = memo<typeof original>(props => <div/>);`,
  'react-memo-function-type-hivefront.tsx': (n) =>
    `${IMPORT_REACT}; interface Props { ${members(names(n))} } type Callable = (props: Props) => React.ReactNode; const Card = memo<Callable>(props => <div/>);`,
  'react-memo-local-fc-hivefront.tsx': (n) =>
    `import { memo } from 'react'; interface FC { ${members(names(n))} } const Card = memo<FC>(props => <div/>);`,
  'react-memo-typeof-unannotated.tsx': (n) =>
    `${IMPORT_REACT}; interface Props { ${members(names(n))} } const original: FC<Props> = props => <div/>; const Card = memo<typeof original>(props => <div/>);`,
  'react-memo-unresolved-outer.tsx': (n) =>
    `${IMPORT_REACT}; import type { External } from './external'; interface Props { ${members(names(n))} } const Card = memo<External>(forwardRef<HTMLDivElement, Props>((props, ref) => <div/>));`,
  'react-import-equals-fc.tsx': (n) =>
    `import type React = require('react'); interface Props { ${members(names(n))} } export const Card: React.FC<Props> = props => <div/>;`,
  'react-import-equals-aliased-fc.tsx': (n) =>
    `import type R = require('react'); interface Props { ${members(names(n))} } export const Card: R.FC<Props> = props => <div/>;`,
  'react-ambient-fc.tsx': (n) =>
    `interface Props { ${members(names(n))} } export const Card: React.FC<Props> = props => <div/>;`,
  'react-satisfies-contextual.tsx': (n) =>
    `${IMPORT_REACT}\ninterface CardProps { ${members(names(n))} }\nexport const Card = (props => <div>{props.p1}</div>) satisfies React.FC<CardProps>\n`,
  'react-memo-satisfies.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Wide { ${members(names(n))} }\ninterface Narrow { p1: string }\nexport const Card = memo<Wide>((props => <div>{props.p1}</div>) satisfies FC<Narrow>)\n`,
  'react-binding-satisfies.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Wide { ${members(names(n))} }\ninterface Narrow { p1: string }\nexport const Card: FC<Wide> = (props => <div>{props.p1}</div>) satisfies FC<Narrow>\n`,
  'astro-crlf-template.astro': (n) =>
    `---\r\ninterface Props { ${members(names(n))} }\r\n---\r\n<p>{Astro.props.p1}</p>\r\n`,
  'astro-destructured.astro': (n) =>
    astro(
      `interface Props { p1: string; [name: string]: string }\nconst { ${names(n).join(', ')}, ...rest } = Astro.props`,
    ),
  'astro-split-destructured.astro': (n) =>
    astro(
      `interface Props { p1: string; [name: string]: string }\nconst { ${names(4).join(', ')} } = Astro.props\nconst { 'p1': again, ${names(n).slice(4).join(', ')}, ...rest } = Astro.props`,
    ),
  'astro-split-template-destructured.astro': (n) =>
    astro(
      `interface Props { p1: string; [name: string]: string }\nconst { ${names(4).join(', ')} } = Astro.props\nconst { [\`p1\`]: again, 'p2': also, ${names(n).slice(4).join(', ')} } = Astro.props`,
    ),
}

export const neverReported = {
  'LowercaseDefault.tsx': `const format = ({ ${names(9).join(', ')} }: { ${members(names(9))} }) => p1; export default format`,
  'unrelated-memo-hivefront.tsx': `function memo(fn: Function) { return fn; } interface Props { ${members(names(9))} } const Card = memo((props: Props) => <div/>);`,
  'shadowed-memo-hivefront.tsx': `import { memo } from 'react'; interface Props { ${members(names(9))} } function helper(memo: Function) { const Card = memo((props: Props) => <div/>); }`,
  'unrelated-namespace.tsx': `import * as React from './external'; interface Props { ${members(names(9))} } const Card = React.memo((props: Props) => <div/>);`,
}
