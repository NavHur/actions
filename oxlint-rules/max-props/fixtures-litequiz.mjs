// Adopted from NavHur/LiteQuiz (d694bbd), less entries the other tables hold:
//   tools/oxlint-plugin/max-props.fixtures.js
// Each entry pins what this rule reports, which may differ from what that repo expected.
import { IMPORT_REACT, astro, members, names, split, svelte } from './fixture-sources.mjs'

const utilityHeritage = (n, utility) => {
  const [base, own] = split(n)
  return `interface Base { ${members(base)} }\ninterface CardProps extends ${utility}<Base> { ${members(own)} }\nexport function Card(props: CardProps) {\n  return <div>{props.p1}</div>\n}\n`
}

const localUtilityHeritage = (n, utility) =>
  `interface ${utility} { ${members(names(n))} }\ninterface CardProps extends ${utility} {}\nexport function Card(props: CardProps) {\n  return <div>{props.p1}</div>\n}\n`

const wideAndNarrow = (n) =>
  `${IMPORT_REACT}\ninterface Narrow { p1: string }\ninterface Wide extends Narrow { ${members(names(n - 1, 'extra'))} }\n`

const callableMemo = (n, componentType, declaration = '') =>
  `${IMPORT_REACT}\ninterface Props { ${members(names(n))} }\n${declaration}\nexport const Card = memo<${componentType}>(() => <div />)\n`

const statics = names(9, 'static')
  .map((name) => `${name}?: string`)
  .join('; ')

export const boundaryForms = {
  'react-anonymous-default-function-litequiz.tsx': (n) =>
    `export default function (props: { ${members(names(n))} }) {\n  return <div>{props.p1}</div>\n}\n`,
  'react-default-memo-function-litequiz.tsx': (n) =>
    `import { memo } from 'react'\nexport default memo(function Card(props: { ${members(names(n))} }) {\n  return <div>{props.p1}</div>\n})\n`,
  'react-interface-extends-partial-litequiz.tsx': (n) => utilityHeritage(n, 'Partial'),
  'react-interface-extends-required-litequiz.tsx': (n) => utilityHeritage(n, 'Required'),
  'react-interface-extends-local-readonly-litequiz.tsx': (n) => localUtilityHeritage(n, 'Readonly'),
  'react-interface-extends-local-partial.tsx': (n) => localUtilityHeritage(n, 'Partial'),
  'react-interface-extends-local-required.tsx': (n) => localUtilityHeritage(n, 'Required'),
  'react-memo-wider-fc.tsx': (n) =>
    `${wideAndNarrow(n)}export const Card: FC<Wide> = memo<Narrow>((props) => <div>{props.p1}</div>)\n`,
  'react-memo-wider-outer.tsx': (n) =>
    `${wideAndNarrow(n)}export const Card = memo<Wide>(forwardRef<HTMLDivElement, Narrow>((props, ref) => <div ref={ref}>{props.p1}</div>))\n`,
  'react-memo-component-type-litequiz.tsx': (n) =>
    `${wideAndNarrow(n)}interface ComponentWithStatics extends FC<Wide> { ${names(9, 'static')
      .map((name) => `${name}?: string`)
      .join(
        '; ',
      )} }\nexport const Card = memo<ComponentWithStatics>(forwardRef<HTMLDivElement, Narrow>((props, ref) => <div ref={ref}>{props.p1}</div>))\n`,
  'react-memo-local-fc-litequiz.tsx': (n) =>
    `import { memo } from 'react'\ninterface FC { ${members(names(n))} }\ninterface Props extends FC {}\nexport const Card = memo<Props>((props) => <div>{props.p1}</div>)`,
  'react-ambient-fc-litequiz.tsx': (n) =>
    `interface Props { ${members(names(n))} }\nexport const Card: React.FC<Props> = () => null`,
  'react-ambient-fc-local-value.tsx': (n) =>
    `const React = {};\ninterface Props { ${members(names(n))} }\nexport const Card: React.FC<Props> = () => null`,
  'react-ambient-fc-local-interface.tsx': (n) =>
    `interface React { x: string }\ninterface Props { ${members(names(n))} }\nexport const Card: React.FC<Props> = () => null`,
  'react-ambient-fc-local-alias.tsx': (n) =>
    `type React = string;\ninterface Props { ${members(names(n))} }\nexport const Card: React.FC<Props> = () => null`,
  'react-ambient-memo-fc.tsx': (n) =>
    `import { memo } from 'react'\ninterface Props { ${members(names(n))} }\nexport const Card = memo<React.FC<Props>>(() => null)`,
  'react-memo-callable-union-litequiz.tsx': (n) =>
    callableMemo(
      n,
      'Component',
      'type Component = FC<Props> | ((props: { label: string }) => null)',
    ),
  'react-memo-never-union.tsx': (n) => callableMemo(n, 'FC<Props> | never', ''),
  'react-memo-type-shadow-litequiz.tsx': (n) =>
    `import { memo } from 'react'\ninterface Props { ${members(names(n))} }\nexport function make() { type memo = string; const Card = memo((props: Props) => null); return Card }`,
  'react-memo-interface-shadow.tsx': (n) =>
    `import { memo } from 'react'\ninterface Props { ${members(names(n))} }\nexport function make() { interface memo {}; const Card = memo((props: Props) => null); return Card }`,
  'react-namespace-type-shadow.tsx': (n) =>
    `import * as R from 'react'\ninterface Props { ${members(names(n))} }\nexport function make() { type R = string; const Card = R.memo((props: Props) => null); return Card }`,
  'react-memo-fc-alias-litequiz.tsx': (n) =>
    callableMemo(n, 'Component', 'type Component = FC<Props>'),
  'react-memo-function-alias.tsx': (n) =>
    callableMemo(n, 'Component', 'type Component = (props: Props) => React.ReactNode'),
  'react-memo-inline-function.tsx': (n) => callableMemo(n, '(props: Props) => React.ReactNode'),
  'react-memo-intersection-statics.tsx': (n) =>
    callableMemo(n, 'Component', `type Component = FC<Props> & { ${statics} }`),
  'react-memo-call-signature-litequiz.tsx': (n) =>
    callableMemo(
      n,
      'Component',
      `interface Component { (props: Props): React.ReactNode; ${statics} }`,
    ),
  'react-memo-inherited-call-signature-litequiz.tsx': (n) =>
    callableMemo(
      n,
      'Component',
      `interface Callable { (props: Props): React.ReactNode }\ninterface Component extends Callable { ${statics} }`,
    ),
  'react-memo-aliased-import.tsx': (n) =>
    `import { memo as memorize } from 'react'\ninterface Props { ${members(names(n))} }\nexport const Card = memorize((props: Props) => <div>{props.p1}</div>)`,
  'react-forward-ref-aliased-import.tsx': (n) =>
    `import { forwardRef as forward } from 'react'\ninterface Props { ${members(names(n))} }\nexport const Card = forward<HTMLDivElement, Props>((props, ref) => <div ref={ref}>{props.p1}</div>)`,
  'react-aliased-component-type.tsx': (n) =>
    `import { memo, type FC as Component } from 'react'\ninterface Props { ${members(names(n))} }\nexport const Card = memo<Component<Props>>(() => <div />)`,
  'svelte5-bom-destructured.svelte': (n) =>
    '\uFEFF' +
    svelte(`  let { ${names(n).join(', ')}, ...rest }: Record<string, string> = $props()`),
  'astro-identical-blocks.astro': (n) => {
    const script = `interface Props { ${members(names(n))} }`
    return `---\n${script}\n---\n<p>{Astro.props.p1}</p><script>\n${script}\n</script>`
  },
  'astro-crlf-unicode.astro': (n) =>
    `---\r\n// café 😀\r\ninterface Props { ${members(names(n))} }\r\n---\r\n<p>{Astro.props.p1}</p>`,
  'astro-leading-newline.astro': (n) =>
    '\n' + astro(`interface Props { ${members(names(n))} }\nconst p = Astro.props`),
  'astro-leading-spaces.astro': (n) =>
    '  ' + astro(`interface Props { ${members(names(n))} }\nconst p = Astro.props`),
  'astro-initial-blank-line.astro': (n) => astro(`\ninterface Props { ${members(names(n))} }`),
}

export const neverReported = {
  'react-memo-statics-litequiz.tsx': `${IMPORT_REACT}\ninterface Props { p1: string }\ninterface ComponentWithStatics extends FC<Props> { ${names(
    9,
    'static',
  )
    .map((name) => `${name}?: string`)
    .join(
      '; ',
    )} }\nexport const Card = memo<ComponentWithStatics>(forwardRef<HTMLDivElement, Props>((props, ref) => <div ref={ref}>{props.p1}</div>))\nexport const card = <Card p1="ok" />\n`,
  'react-shadowed-memo-litequiz.tsx': `import { memo } from 'react'\ninterface Props { ${members(names(9))} }\nexport function make() { const memo = (value: unknown) => value; const Card = memo((props: Props) => props.p1); return Card }\nexport { memo }`,
  'react-shadowed-namespace.tsx': `import React from 'react'\ninterface Props { ${members(names(9))} }\nexport function make(React: { memo: (value: unknown) => unknown }) { const Card = React.memo((props: Props) => props.p1); return Card }\nexport { React }`,
  'react-nonreact-type-namespace.tsx': `import type * as React from './other'\ninterface Props { ${members(names(9))} }\nexport const Card: React.FC<Props> = () => null`,
  'react-other-wrapper.tsx': `import { memo } from './other'\ninterface Props { ${members(names(9))} }\nexport const Card = memo((props: Props) => props.p1)`,
  'svelte-module-lets.svelte': `<script module>export let ${names(9).join(', ')};</script><script>export let name;</script><p>{name}</p>`,
  'astro-only-client-props.astro': `<p>client</p><script>interface Props { ${members(names(9))} }</script>`,
}
