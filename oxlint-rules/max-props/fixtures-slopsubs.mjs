// Adopted from NavHur/slopsubs scripts/lint/max-props.fixtures.mjs (2026-12-04), less verbatim
// duplicates. Shapes the README's rulings report as unknown, and ruling 5's aliases, are exact reports.
import { IMPORT_REACT, members, names } from './fixture-sources.mjs'

// test.mjs expects 0 reports at n=8 and 1 at n=9.
export const boundaryForms = {
  'react-default-anonymous-memo.tsx': (n) =>
    `import { memo } from 'react'\nexport default memo(({ ${names(n).join(', ')} }: Record<string, string>) => <div>{p1}</div>)\n`,
  'react-interface-extends-readonly.tsx': (n) =>
    `interface Base { ${members(names(n))} }\ninterface CardProps extends Readonly<Base> {}\nexport const Card = (props: CardProps) => <div>{props.p1}</div>\n`,
  'react-interface-extends-local-readonly.tsx': (n) =>
    `interface Readonly { ${members(names(n))} }\ninterface CardProps extends Readonly {}\nexport const Card = (props: CardProps) => <div>{props.p1}</div>\n`,
  'react-interface-extends-partial.tsx': (n) =>
    `interface Base { ${members(names(n))} }\ninterface CardProps extends Partial<Base> {}\nexport const Card = (props: CardProps) => <div>{props.p1}</div>\n`,
  'react-interface-extends-required.tsx': (n) =>
    `interface Base { ${members(names(n))} }\ninterface CardProps extends Required<Base> {}\nexport const Card = (props: CardProps) => <div>{props.p1}</div>\n`,
  'react-memo-fc.tsx': (n) =>
    `${IMPORT_REACT}\ninterface CardProps { ${members(names(n))} }\nexport const Card = memo<FC<CardProps>>(() => <div />)\n`,
  'react-memo-qualified-fc.tsx': (n) =>
    `${IMPORT_REACT}\ninterface CardProps { ${members(names(n))} }\nexport const Card = memo<React.FC<CardProps>>(() => <div />)\n`,
  'react-memo-local-fc.tsx': (n) =>
    `import { memo } from 'react'\ntype FC = { ${members(names(n))} }\nexport const Card = memo<FC>(props => <div>{props.p1}</div>)`,
  'react-memo-fc-alias.tsx': (n) =>
    `${IMPORT_REACT}\ninterface CardProps { ${members(names(n))} }\ntype Renderer = FC<CardProps>\nexport const Card = memo<Renderer>(props => <div>{props.p1}</div>)`,
  'react-memo-fc-inheritance.tsx': (n) =>
    `${IMPORT_REACT}\ninterface CardProps { ${members(names(n))} }\ninterface Renderer extends FC<CardProps> {}\nexport const Card = memo<Renderer>(props => <div>{props.p1}</div>)`,
  'react-memo-qualified-fc-alias.tsx': (n) =>
    `${IMPORT_REACT}\ninterface CardProps { ${members(names(n))} }\ntype Renderer = React.FC<CardProps>\nexport const Card = memo<Renderer>(props => <div>{props.p1}</div>)`,
  'react-contextual-fc-alias.tsx': (n) =>
    `${IMPORT_REACT}\ninterface CardProps { ${members(names(n))} }\ntype Renderer = FC<CardProps>\nexport const Card: Renderer = props => <div>{props.p1}</div>`,
  'react-contextual-qualified-fc-alias.tsx': (n) =>
    `${IMPORT_REACT}\ninterface CardProps { ${members(names(n))} }\ntype Renderer = React.FC<CardProps>\nexport const Card: Renderer = props => <div>{props.p1}</div>`,
  'react-contextual-qualified-fc-inheritance.tsx': (n) =>
    `${IMPORT_REACT}\ninterface CardProps { ${members(names(n))} }\ninterface Renderer extends React.FC<CardProps> {}\nexport const Card: Renderer = props => <div>{props.p1}</div>`,
  'react-memo-intersection-fc-first.tsx': (n) =>
    `${IMPORT_REACT}\ntype Small = { p1: string }\ntype Big = { ${members(names(n))} }\ntype Renderer = FC<Small> & ((props: Big) => React.ReactNode)\nexport const Card = memo<Renderer>(() => null)`,
  'react-binding-intersection-fc-first.tsx': (n) =>
    `${IMPORT_REACT}\ntype Small = { p1: string }\ntype Big = { ${members(names(n))} }\ntype Renderer = FC<Small> & ((props: Big) => React.ReactNode)\nexport const Card: Renderer = () => null`,
  'react-memo-intersection-signature-first.tsx': (n) =>
    `${IMPORT_REACT}\ntype Small = { p1: string }\ntype Big = { ${members(names(n))} }\ntype Renderer = ((props: Big) => React.ReactNode) & FC<Small>\nexport const Card = memo<Renderer>(() => null)`,
  'react-binding-intersection-signature-first.tsx': (n) =>
    `${IMPORT_REACT}\ntype Small = { p1: string }\ntype Big = { ${members(names(n))} }\ntype Renderer = ((props: Big) => React.ReactNode) & FC<Small>\nexport const Card: Renderer = () => null`,
  'react-memo-inherited-overload.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Renderer extends FC<{ ${members(names(n))} }> { (props: { p1: string }): React.ReactNode }\nexport const Card = memo<Renderer>(() => null)`,
  'react-memo-imported-fc-alias.tsx': (n) =>
    `import { memo, type FC as Render } from "react"\ntype Renderer = Render<{ ${members(names(n))} }>\nexport const Card = memo<Renderer>(() => null)`,
  'react-memo-callable-type.tsx': (n) =>
    `${IMPORT_REACT}\ntype Renderer = { (props: { ${members(names(n))} }): React.ReactNode; label?: string }\nexport const Card = memo<Renderer>(props => <div>{props.p1}</div>)\n`,
  'react-memo-function-type-slopsubs.tsx': (n) =>
    `${IMPORT_REACT}\ntype Renderer = (props: { ${members(names(n))} }) => React.ReactNode\nexport const Card = memo<Renderer>(props => <div>{props.p1}</div>)\n`,
  'react-memo-callable-interface.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Renderer { (props: { ${members(names(n))} }): React.ReactNode; label?: string }\nexport const Card = memo<Renderer>(props => <div>{props.p1}</div>)\n`,
  'react-memo-callable-alias.tsx': (n) =>
    `${IMPORT_REACT}\ntype Render = (props: { ${members(names(n))} }) => React.ReactNode\ntype Renderer = Render & { label?: string }\nexport const Card = memo<Renderer>(props => <div>{props.p1}</div>)\n`,
  'react-memo-callable-inheritance.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Render { (props: { ${members(names(n))} }): React.ReactNode }\ninterface Renderer extends Render { label?: string }\nexport const Card = memo<Renderer>(props => <div>{props.p1}</div>)\n`,
  'react-memo-larger-binding.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Small { p1: string }\ninterface Big extends Small { ${members(names(n).slice(1))} }\nexport const Card: FC<Big> = memo<Small>(props => <div>{props.p1}</div>)\n`,
  'react-memo-larger-wrapper.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Small { p1: string }\ninterface Big extends Small { ${names(n)
      .slice(1)
      .map((name) => `${name}?: string`)
      .join('; ')} }\nexport const Card: FC<Small> = memo<Big>(props => <div>{props.p1}</div>)\n`,
  'react-memo-larger-satisfies.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Small { p1: string }\ninterface Big extends Small { ${members(names(n).slice(1))} }\nexport const Card = memo<Small>(props => <div>{props.p1}</div>) satisfies FC<Big>\n`,
  'react-memo-quoted-alias.tsx': (n) =>
    `import { "memo" as reactMemo } from 'react'\ninterface CardProps { ${members(names(n))} }\nexport const Card = reactMemo((props: CardProps) => <div>{props.p1}</div>)\n`,
  'react-memo-alias.tsx': (n) =>
    `import { memo as reactMemo } from 'react'\ninterface CardProps { ${members(names(n))} }\nexport const Card = reactMemo((props: CardProps) => <div>{props.p1}</div>)\n`,
  'react-forward-ref-alias.tsx': (n) =>
    `import { forwardRef as reactForwardRef } from 'react'\ninterface CardProps { ${members(names(n))} }\nexport const Card = reactForwardRef<HTMLDivElement, CardProps>((props, ref) => <div ref={ref}>{props.p1}</div>)\n`,
  'react-function-annotation.tsx': (n) =>
    `${IMPORT_REACT}\ninterface CardProps { ${members(names(n))} }\nexport const Card: (props: CardProps) => React.ReactNode = (props) => <div>{props.p1}</div>\n`,
  'react-callable-annotation.tsx': (n) =>
    `${IMPORT_REACT}\ninterface CardProps { ${members(names(n))} }\ntype Renderer = (props: CardProps) => React.ReactNode\nexport const Card: Renderer = (props) => <div>{props.p1}</div>\n`,
  'react-satisfies-function-type.tsx': (n) =>
    `${IMPORT_REACT}\ninterface CardProps { ${members(names(n))} }\nexport const Card = ((props) => <div>{props.p1}</div>) satisfies ((props: CardProps) => React.ReactNode)\n`,
  'react-satisfies-typed.tsx': (n) =>
    `${IMPORT_REACT}\ninterface CardProps { ${members(names(n))} }\nexport const Card = ((props: CardProps) => <div>{props.p1}</div>) satisfies FC<CardProps>\n`,
}

// Shapes the rule must never report.
export const neverReported = {
  'react-memo-no-props-callable.tsx': `${IMPORT_REACT}\ntype Renderer = (() => React.ReactNode) & Partial<{ ${members(names(9))} }>\nexport const Card = memo<Renderer>(() => null)`,
  'unused-utility-import.tsx': `import type { Required } from './external'\ntype Other = Required<{ p1: string }>\nexport const Card = (props: { p1: string }) => <div>{props.p1}</div>\n`,
  'shadowed-canonical-memo.tsx': `import { forwardRef as memo } from 'react'\ninterface CardProps { ${members(names(9))} }\nexport function build(memo: (callback: (props: CardProps) => string) => string) { const Card = memo((props: CardProps) => props.p1); return Card; }\n`,
  'shadowed-canonical-forward-ref.tsx': `import { memo as forwardRef } from 'react'\ninterface CardProps { ${members(names(9))} }\nexport function build(forwardRef: (callback: (props: CardProps) => string) => string) { const Card = forwardRef((props: CardProps) => props.p1); return Card; }\n`,
  'unrelated-canonical-import.tsx': `import { memo } from './helpers'\ninterface CardProps { ${members(names(9))} }\nexport const Card = memo((props: CardProps) => props.p1)\n`,
  'shadowed-react-alias.tsx': `import { memo as reactMemo } from 'react'\ninterface CardProps { ${members(names(9))} }\nexport function build(reactMemo: (callback: (props: CardProps) => string) => string) { const Card = reactMemo((props: CardProps) => props.p1); return Card; }\n`,
  'react-memo-component-statics.tsx': `${IMPORT_REACT}\ntype Renderer = { (props: { p1: string }): React.ReactNode; ${names(
    9,
    'x',
  )
    .map((name) => `${name}?: string`)
    .join(
      '; ',
    )} }\nexport const Card = memo<Renderer>((props: { p1: string }) => <div>{props.p1}</div>)\n`,
  'unrelated-import-alias.tsx': `import { memo as otherMemo } from './helpers'\ninterface CardProps { ${members(names(12))} }\nexport const Card = otherMemo((props: CardProps) => <div>{props.p1}</div>)\n`,
}

const localCallableFC = (n) =>
  `import { memo } from 'react'\ntype FC<T> = (props: { ${members(names(n))} }) => T\nexport const Card = memo<FC<string>>(props => <div>{props.p1}</div>)`

// file -> [source, ...one expected message substring per report]
export const exactReports = {
  'react-memo-local-callable-fc.tsx': [localCallableFC(9), 'does not return a React element type'],
  'react-memo-local-callable-fc-limit.tsx': [
    localCallableFC(8),
    'does not return a React element type',
  ],
  'external-utility-heritage.tsx': [
    `import type { Base } from './external'\ninterface CardProps extends Readonly<Base> {}\nexport const Card = (props: CardProps) => <div {...props} />\n`,
    "`Base` is imported from './external'",
  ],
  'aliased-readonly-heritage.tsx': [
    `import type { Readonly as ExternalReadonly } from './external'\ninterface Base { ${members(names(12))} }\ninterface CardProps extends ExternalReadonly<Base> {}\nexport const Card = (props: CardProps) => <div {...props} />\n`,
    "`ExternalReadonly` is imported from './external'",
  ],
  'imported-readonly-heritage.tsx': [
    `import type { Readonly } from './external'\ninterface Base { ${members(names(12))} }\ninterface CardProps extends Readonly<Base> {}\nexport const Card = (props: CardProps) => <div {...props} />\n`,
    'alias the imported',
  ],
  'imported-partial.tsx': [
    `import type { Partial } from './external'\ninterface Base { ${members(names(8))} }\nexport const Card = (props: Partial<Base>) => <div {...props} />\n`,
    'alias the imported',
  ],
  'imported-required-heritage.tsx': [
    `import type { Required } from './external'\ninterface CardProps extends Required {}\nexport const Card = (props: CardProps) => <div {...props} />\n`,
    'alias the imported',
  ],
}
