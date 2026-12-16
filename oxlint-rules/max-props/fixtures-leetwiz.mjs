// Adopted from NavHur/leetwiz (53bf6b4), less entries the other tables hold:
//   tools/oxlint/max-props.fixtures.ts
// Each entry pins what this rule reports, which may differ from what that repo expected.

const names = (n, prefix = 'p') => Array.from({ length: n }, (_, index) => `${prefix}${index + 1}`)

const split = (n) => [names(4, 'base'), names(n - 4)]

const IMPORT_REACT = `import React, { forwardRef, memo, type ComponentProps, type ComponentType, type FC } from 'react'`

const members = (list) => list.map((name) => `${name}: string`).join('; ')

const svelte = (script) => `<script lang="ts">\n${script}\n</script>\n\n<p>component</p>\n`

const astro = (frontmatter) => `---\n${frontmatter}\n---\n\n<p>component</p>\n`

export const boundaryForms = {
  'react-intersection-leetwiz.tsx': (n) => {
    const [base, own] = split(n)
    return `${IMPORT_REACT}\ninterface Base { ${members(base)} }\ntype CardProps = Base & { ${members(own)} } & ComponentProps<'button'>\nexport function Card(props: CardProps) {\n  return <button {...props} />\n}\n`
  },
  'react-interface-extends-leetwiz.tsx': (n) => {
    const [base, own] = split(n)
    return `${IMPORT_REACT}\ninterface Base { ${members(base)} }\ninterface CardProps extends Base, ComponentProps<'div'> { ${members(own)} }\nexport function Card(props: CardProps) {\n  return <div {...props} />\n}\n`
  },
  'react-memo-leetwiz.tsx': (n) =>
    `${IMPORT_REACT}\ninterface CardProps { ${members(names(n))} }\nexport const Card = memo((props: CardProps) => <div>{props.p1}</div>)\n`,
  'react-memo-component-type-leetwiz.tsx': (n) =>
    `${IMPORT_REACT}; interface Props { ${members(names(n))} }; export const Card = memo<ComponentType<Props>>(props => <div/>);`,
  'react-memo-import-alias-leetwiz.tsx': (n) =>
    `import { memo as wrap } from 'react'; interface Props { ${members(names(n))} }; export const Card = wrap((props: Props) => <div/>);`,
  'react-memo-type-shadow-leetwiz.tsx': (n) =>
    `import { memo } from 'react'; interface Props { ${members(names(n))} }; function outer() { type memo = string; const Card = memo((props: Props) => <div/>); return Card; }`,
  'react-mixed-value-alias-1.tsx': (n) =>
    `import { memo } from 'react'; type wrap = string; const wrap = memo; interface Props { ${members(names(n))} }; export const Card = wrap((props: Props) => <div/>);`,
  'react-mixed-value-alias-2.tsx': (n) =>
    `import { memo } from 'react'; const wrap = memo; type wrap = string; interface Props { ${members(names(n))} }; export const Card = wrap((props: Props) => <div/>);`,
  'react-mixed-import-1.tsx': (n) =>
    `type memo = string; import { memo } from 'react'; interface Props { ${members(names(n))} }; export const Card = memo((props: Props) => <div/>);`,
  'react-mixed-import-2.tsx': (n) =>
    `import { memo } from 'react'; type memo = string; interface Props { ${members(names(n))} }; export const Card = memo((props: Props) => <div/>);`,
  'react-mixed-fc-1.tsx': (n) =>
    `const F = 1; import type { FC as F } from 'react'; interface Props { ${members(names(n))} }; export const Card: F<Props> = props => <div/>;`,
  'react-mixed-fc-2.tsx': (n) =>
    `import type { FC as F } from 'react'; const F = 1; interface Props { ${members(names(n))} }; export const Card: F<Props> = props => <div/>;`,
  'react-memo-qualified-heritage.tsx': (n) =>
    `${IMPORT_REACT}; interface Props { ${members(names(n))} }; interface Component extends React.FC<Props> {}; export const Card = memo<Component>(props => <div/>);`,
  'react-memo-callable-union-leetwiz.tsx': (n) =>
    `${IMPORT_REACT}; interface Props { ${members(names(n))} }; type Component = FC<Props> | ((props: Props) => React.JSX.Element); export const Card = memo<Component>(props => <div/>);`,
  'react-memo-never-last.tsx': (n) =>
    `${IMPORT_REACT}; interface Props { ${members(names(n))} }; type Component = FC<Props> | never; export const Card = memo<Component>(props => <div/>);`,
  'react-memo-never-first.tsx': (n) =>
    `${IMPORT_REACT}; interface Props { ${members(names(n))} }; type Component = never | FC<Props>; export const Card = memo<Component>(props => <div/>);`,
  'react-binding-never-last.tsx': (n) =>
    `${IMPORT_REACT}; interface Props { ${members(names(n))} }; type Component = FC<Props> | never; export const Card: Component = props => <div/>;`,
  'react-binding-never-first.tsx': (n) =>
    `${IMPORT_REACT}; interface Props { ${members(names(n))} }; type Component = never | FC<Props>; export const Card: Component = props => <div/>;`,
  'react-memo-props-union.tsx': (n) =>
    `${IMPORT_REACT}; type Props = { p1: string } | { ${members(names(n))} }; export const Card = memo<Props>(props => <div/>);`,
  'react-memo-named-default-leetwiz.tsx': (n) =>
    `import { default as R } from 'react'; interface Props { ${members(names(n))} }; export const Card = R.memo((props: Props) => <div/>);`,
  'react-memo-import-equals.tsx': (n) =>
    `import R = require('react'); interface Props { ${members(names(n))} }; export const Card = R.memo((props: Props) => <div/>);`,
  'react-forward-ref-alias-leetwiz.tsx': (n) =>
    `import { forwardRef as forward } from 'react'; interface Props { ${members(names(n))} }; export const Card = forward<HTMLDivElement, Props>((props, ref) => <div/>);`,
  'react-memo-value-alias.tsx': (n) =>
    `import * as R from 'react'; const wrap = R.memo; interface Props { ${members(names(n))} }; export const Card = wrap((props: Props) => <div/>);`,
  'react-memo-destructured-alias-leetwiz.tsx': (n) =>
    `import * as R from 'react'; const { memo: wrap } = R; interface Props { ${members(names(n))} }; export const Card = wrap((props: Props) => <div/>);`,
  'react-memo-props-generic.tsx': (n) =>
    `${IMPORT_REACT}; interface Props { ${members(names(n))} }; export const Card = memo<Props>(props => <div/>);`,
  'react-memo-callable-generic.tsx': (n) =>
    `${IMPORT_REACT}; interface Props { ${members(names(n))} }; type Component = (props: Props) => React.JSX.Element; export const Card = memo<Component>(props => <div/>);`,
  'react-memo-interface-generic.tsx': (n) =>
    `${IMPORT_REACT}; interface Props { ${members(names(n))} }; interface Component { (props: Props): React.JSX.Element }; export const Card = memo<Component>(props => <div/>);`,
  'react-memo-fc-generic.tsx': (n) =>
    `${IMPORT_REACT}; interface Props { ${members(names(n))} }; export const Card = memo<FC<Props>>(props => <div/>);`,
  'react-memo-fc-alias-leetwiz.tsx': (n) =>
    `${IMPORT_REACT}; interface Props { ${members(names(n))} }; type Component = React.FC<Props>; export const Card = memo<Component>(props => <div/>);`,
  'react-memo-local-fc-leetwiz.tsx': (n) =>
    `import { memo } from 'react'; interface FC { ${members(names(n))} }; export const Card = memo<FC>(props => <div/>);`,
  'react-memo-imported-fc-alias-leetwiz.tsx': (n) =>
    `import { memo, type FC as F } from 'react'; interface Props { ${members(names(n))} }; export const Card = memo<F<Props>>(props => <div/>);`,
  'react-memo-inherited-callable-leetwiz.tsx': (n) =>
    `${IMPORT_REACT}; interface Props { ${members(names(n))} }; interface Base { (props: Props): React.JSX.Element }; interface Component extends Base {}; export const Card = memo<Component>(props => <div/>);`,
  'react-memo-intersected-callable.tsx': (n) =>
    `${IMPORT_REACT}; interface Props { ${members(names(n))} }; type Component = ((props: Props) => React.JSX.Element) & { displayName?: string }; export const Card = memo<Component>(props => <div/>);`,
  'react-memo-outer-props.tsx': (n) =>
    `${IMPORT_REACT}; interface Props { p1: string; ${names(n)
      .slice(1)
      .map((name) => `${name}?: string`)
      .join(
        '; ',
      )} }; export const Card = memo<Props>(forwardRef<HTMLDivElement, { p1: string }>((props, ref) => <div/>));`,
  'react-memo-inner-props.tsx': (n) =>
    `${IMPORT_REACT}; interface Props { p1: string; ${names(n)
      .slice(1)
      .map((name) => `${name}?: string`)
      .join(
        '; ',
      )} }; export const Card = memo<{ p1: string }>(forwardRef<HTMLDivElement, Props>((props, ref) => <div/>));`,
  'react-wrapper-binding-annotation.tsx': (n) =>
    `${IMPORT_REACT}; interface Props { p1: string; ${names(n)
      .slice(1)
      .map((name) => `${name}?: string`)
      .join('; ')} }; export const Card: FC<Props> = memo<{ p1: string }>(props => <div/>);`,
  'react-local-readonly-leetwiz.tsx': (n) =>
    `interface Readonly<T> { ${members(names(n))} }; export function Card(props: Readonly<string>) { return <div/>; }`,
  'react-forward-ref-leetwiz.tsx': (n) =>
    `${IMPORT_REACT}\ninterface CardProps { ${members(names(n))} }\nexport const Card = forwardRef<HTMLDivElement, CardProps>((props, ref) => <div ref={ref}>{props.p1}</div>)\n`,
  'react-memo-forward-ref-leetwiz.tsx': (n) =>
    `${IMPORT_REACT}\nexport const Card = React.memo(React.forwardRef(function Card({ ${names(n).join(', ')} }: Record<string, string>, ref: React.Ref<HTMLDivElement>) {\n  return <div ref={ref}>{p1}</div>\n}))\n`,
  'react-fc-leetwiz.tsx': (n) =>
    `${IMPORT_REACT}\ninterface CardProps { ${members(names(n))} }\nexport const Card: FC<CardProps> = (props) => <div>{props.p1}</div>\n`,
  'react-rest-forwarded-leetwiz.tsx': (n) =>
    `${IMPORT_REACT}\ntype CardProps = ComponentProps<'button'> & { ${members(names(n))} }\nexport function Card({ ${names(n).join(', ')}, ...rest }: CardProps) {\n  return <button {...rest}>{p1}</button>\n}\n`,
  'svelte4-object-export.svelte': (n) =>
    svelte(
      `export let { ${names(n).join(', ')} } = { ${names(n)
        .map((name) => `${name}: 1`)
        .join(', ')} }`,
    ),
  'svelte4-array-export-leetwiz.svelte': (n) =>
    svelte(`export let [${names(n).join(', ')}] = Array(${n}).fill(1)`),
  'svelte4-named-export.svelte': (n) =>
    svelte(
      `let ${names(n)
        .map((name) => `${name} = 1`)
        .join(', ')}; export { ${names(n).join(', ')} }`,
    ),
  'svelte4-mixed-scripts.svelte': (n) =>
    `<script module>export let ${names(12, 'm').join(', ')};</script>${svelte(`export let ${names(n).join(', ')};`)}`,
  'svelte4-nested-script.svelte': (n) =>
    `<div><script>export let ${names(12, 'm').join(', ')};</script></div>${svelte(`export let ${names(n).join(', ')};`)}`,
  'astro-leading-blank.astro': (n) =>
    `\n${astro(`interface Props { ${members(names(n))} }\nconst props = Astro.props`)}`,
  'astro-indented-fence.astro': (n) =>
    `  ${astro(`interface Props { ${members(names(n))} }\nconst props = Astro.props`)}`,
  'astro-fence-trailing-space.astro': (n) =>
    `---  \ninterface Props { ${members(names(n))} }\nconst props = Astro.props\n---\n<p>component</p>`,
  'astro-template-leading-blank.astro': (n) =>
    `\n---\ninterface Props { ${members(names(n))} }\n---\n<p>{Astro.props.p1}</p>`,
  'astro-template-indented-fence.astro': (n) =>
    `  ---\ninterface Props { ${members(names(n))} }\n---\n<p>{Astro.props.p1}</p>`,
  'astro-template-fence-trailing-space.astro': (n) =>
    `---  \ninterface Props { ${members(names(n))} }\n---\n<p>{Astro.props.p1}</p>`,
}
