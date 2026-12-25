// Adopted from NavHur/nearwork vendor/max-props/fixtures.mjs (2026-12-04), less verbatim
// duplicates. Shapes the README's rulings report as unknown, and ruling 5's aliases, are exact reports.
import { IMPORT_REACT, members, names } from './fixture-sources.mjs'

// test.mjs expects 0 reports at n=8 and 1 at n=9.
export const boundaryForms = {
  'react-memo-public-fc.tsx': (n) =>
    `${IMPORT_REACT}\ntype CoreProps = { p1: string }\ntype CardProps = CoreProps & { ${members(names(n).slice(1))} }\nexport const Card: FC<CardProps> = memo<CoreProps>((props) => <div>{props.p1}</div>)\n`,
  'react-memo-component-type.tsx': (n) =>
    `${IMPORT_REACT}\ntype CardProps = { ${members(names(n))} }\ntype CardComponent = FC<CardProps> & { ${names(
      9,
      'metadata',
    )
      .map((name) => `${name}?: string`)
      .join('; ')} }\nexport const Card = memo<CardComponent>((props) => <div>{props.p1}</div>)\n`,
  'react-memo-alias-nearwork.tsx': (n) =>
    `import { memo as m } from 'react'\ninterface Props { ${members(names(n))} }\nexport const Card = m((props: Props) => <div>{props.p1}</div>)\n`,
  'react-memo-named-default.tsx': (n) =>
    `import { default as R } from 'react'\ninterface Props { ${members(names(n))} }\nexport const Card = R.memo((props: Props) => <div>{props.p1}</div>)\n`,
  'react-memo-string-default.tsx': (n) =>
    `import { 'default' as R } from 'react'\ninterface Props { ${members(names(n))} }\nexport const Card = R.memo((props: Props) => <div>{props.p1}</div>)\n`,
  'react-memo-string-import-nearwork.tsx': (n) =>
    `import { 'memo' as m } from 'react'\ninterface Props { ${members(names(n))} }\nexport const Card = m((props: Props) => <div>{props.p1}</div>)\n`,
  'react-memo-type-shadow-nearwork.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Props { ${members(names(n))} }\nfunction make() { type memo = number; const x: memo = 1; const Card = memo((props: Props) => <div>{props.p1}</div>); return [Card, x] }\n`,
  'react-memo-local-binding.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Props { ${members(names(n))} }\nconst inner = (props: Props) => <div>{props.p1}</div>\nexport const Card = memo(inner)\n`,
  'react-memo-local-type-first.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Props { ${members(names(n))} }\ntype inner = number\nconst inner = (props: Props) => <div>{props.p1}</div>\nexport const Card = memo(inner)\n`,
  'react-memo-local-value-first.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Props { ${members(names(n))} }\nconst inner = (props: Props) => <div>{props.p1}</div>\ntype inner = number\nexport const Card = memo(inner)\n`,
  'react-memo-named-inner.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Props { ${members(names(n))} }\nfunction Inner(props: Props) { return <div>{props.p1}</div> }\nexport const Card = memo(Inner)\n`,
  'react-forward-ref-namespace.tsx': (n) =>
    `import * as R from 'react'\ninterface Props { ${members(names(n))} }\nfunction inner(props: Props) { return <div>{props.p1}</div> }\nexport const Card = R.forwardRef(inner)\n`,
  'react-memo-callable-interface-nearwork.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Props { ${members(names(n))} }\ninterface Component { (props: Props): React.ReactNode }\nexport const Card = memo<Component>(props => <div>{props.p1}</div>)\n`,
  'react-memo-callable-literal.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Props { ${members(names(n))} }\nexport const Card = memo<{ (props: Props): React.ReactNode }>(props => <div>{props.p1}</div>)\n`,
  'react-memo-inherited-callable.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Props { ${members(names(n))} }\ninterface Base { (props: Props): React.ReactNode }\ninterface Component extends Base { title?: string }\nexport const Card = memo<Component>(props => <div>{props.p1}</div>)\n`,
  'react-local-utility.tsx': (n) =>
    `type Readonly = { ${members(names(n))} }\nexport function Card(props: Readonly) { return <div>{props.p1}</div> }\n`,
  'astro-identical-script.astro': (n) => {
    const body = `interface Props { ${members(names(n))} }\nconst { p1 } = Astro.props\n`
    return `---\n${body}---\n<p>{p1}</p>\n<script>\n${body}</script>\n`
  },
}

// Shapes the rule must never report.
export const neverReported = {
  'react-memo-component-statics-nearwork.tsx': `${IMPORT_REACT}\ntype CoreProps = { title: string }\ntype CardComponent = FC<CoreProps> & { ${names(
    9,
    'metadata',
  )
    .map((name) => `${name}?: string`)
    .join(
      '; ',
    )} }\nexport const Card = memo<CardComponent>((props: CoreProps) => <div>{props.title}</div>)\n`,
  'react-memo-shadowed-typed.tsx': `${IMPORT_REACT}\nfunction make(memo: (callback: (props: { ${members(names(9))} }) => number) => number) { const Card = memo((props: { ${members(names(9))} }) => props.p1.length); return Card }\n`,
  'react-callable-statics.tsx': `${IMPORT_REACT}\ninterface Component { (props: { title: string }): React.ReactNode; ${members(names(9, 'static'))} }\nexport const Card = memo<Component>(props => <div>{props.title}</div>)\n`,
  'astro-client-own-astro.astro': `---\nconst title = 'hello'\n---\n<p>{title}</p>\n<script>\ninterface Props { ${members(names(9))} }\nconst Astro = { props: {} as Props }\nconsole.log(Astro.props)\n</script>\n`,
  'astro-client-only-nearwork.astro': `<script>\ninterface Props { ${members(names(9))} }\nconst Astro = { props: {} as Props }\nconsole.log(Astro.props)\n</script>`,
  'react-imported-utility-unused.tsx': `import type { Readonly } from './custom'\nexport function Card(props: { p1: string }) { return <div>{props.p1}</div> }\n`,
  'react-nonwrapper-alias.tsx': `const helper = (props: { ${members(names(9))} }) => props.p1.length\nexport const Card = helper\n`,
}

// file -> [source, ...one expected message substring per report]
export const exactReports = {
  'imported-Readonly.tsx': [
    "import type { Readonly } from './custom'\nexport function Card(props: Readonly) { return <div /> }\n",
    'alias the imported',
  ],
  'imported-Readonly-generic.tsx': [
    `import type { Readonly } from './custom'\ninterface Props { ${members(names(9))} }\nexport function Card(props: Readonly<Props>) { return <div /> }\n`,
    'alias the imported',
  ],
  'imported-Partial-bare.tsx': [
    "import type { Partial } from './custom'\nexport function Card(props: Partial) { return <div /> }\n",
    'alias the imported',
  ],
  'imported-Partial-generic.tsx': [
    `import type { Partial } from './custom'\ninterface Props { ${members(names(9))} }\nexport function Card(props: Partial<Props>) { return <div /> }\n`,
    'alias the imported',
  ],
  'imported-Required.tsx': [
    "import type { Required } from './custom'\nexport function Card(props: Required) { return <div /> }\n",
    'alias the imported',
  ],
  'imported-Required-generic.tsx': [
    `import type { Required } from './custom'\ninterface Props { ${members(names(9))} }\nexport function Card(props: Required<Props>) { return <div /> }\n`,
    'alias the imported',
  ],
}
