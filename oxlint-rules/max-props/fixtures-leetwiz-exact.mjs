// Adopted from NavHur/leetwiz (53bf6b4), less entries the other tables hold:
//   tools/oxlint/max-props.fixtures.ts
// Each entry pins what this rule reports, which may differ from what that repo expected.

const svelte = (script) => `<script lang="ts">\n${script}\n</script>\n\n<p>component</p>\n`

const members = (list) => list.map((name) => `${name}: string`).join('; ')

const names = (n, prefix = 'p') => Array.from({ length: n }, (_, index) => `${prefix}${index + 1}`)

const IMPORT_REACT = `import React, { forwardRef, memo, type ComponentProps, type ComponentType, type FC } from 'react'`

const MIXED_UNION = 'it is a union of component and props types'

export const exactForms = {
  'react-memo-never-alias-last.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Props { ${members(names(n))} }; type Impossible = never; type Component = FC<Props> | Impossible; export const Card = memo<Component>(props => <div/>);`,
    MIXED_UNION,
  ],
  'react-memo-never-alias-first.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Props { ${members(names(n))} }; type Impossible = never; type Component = Impossible | FC<Props>; export const Card = memo<Component>(props => <div/>);`,
    MIXED_UNION,
  ],
  'react-binding-never-alias-last.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Props { ${members(names(n))} }; type Impossible = never; type Component = FC<Props> | Impossible; export const Card: Component = props => <div/>;`,
    MIXED_UNION,
  ],
  'react-binding-never-alias-first.tsx': [
    (n) =>
      `${IMPORT_REACT}; interface Props { ${members(names(n))} }; type Impossible = never; type Component = Impossible | FC<Props>; export const Card: Component = props => <div/>;`,
    MIXED_UNION,
  ],
  'react-memo-mixed-union-call-first.tsx': [
    (n) =>
      `${IMPORT_REACT}; type Props = ((props: { one: string }) => React.JSX.Element) | { ${members(names(n))} }; export const Card = memo<Props>(props => <div/>);`,
    MIXED_UNION,
  ],
  'react-memo-mixed-union-object-first.tsx': [
    (n) =>
      `${IMPORT_REACT}; type Props = { ${members(names(n))} } | ((props: { one: string }) => React.JSX.Element); export const Card = memo<Props>(props => <div/>);`,
    MIXED_UNION,
  ],
}

export const exactReports = {
  'Readonly.svelte': [
    `<script lang="ts">
import type { Readonly } from './foreign'; let props: Readonly<{ ${members(names(9))}; p10: string; p11: string; p12: string }> = $props();
</script>

<p>component</p>
`,
    'alias the imported `Readonly`',
  ],
  'Partial.svelte': [
    `<script lang="ts">
import type { Partial } from './foreign'; let props: Partial<{ ${members(names(9))}; p10: string; p11: string; p12: string }> = $props();
</script>

<p>component</p>
`,
    'alias the imported `Partial`',
  ],
  'Required.svelte': [
    `<script lang="ts">
import type { Required } from './foreign'; let props: Required<{ ${members(names(9))}; p10: string; p11: string; p12: string }> = $props();
</script>

<p>component</p>
`,
    'alias the imported `Required`',
  ],
  'Partial-heritage.svelte': [
    svelte(
      `import type { Partial } from './foreign'; interface Props extends Partial<{ ${members(names(12))} }> {} let props: Props = $props();`,
    ),
    'alias the imported `Partial`',
  ],
  'react-memo-mixed-never-union.tsx': [
    `${IMPORT_REACT}; interface Props { ${members(names(9))} }; type Component = FC<Props> | never | { one: string }; export const Card = memo<Component>(props => <div/>);`,
    MIXED_UNION,
  ],
  'react-memo-mixed-wide-call-first.tsx': [
    `${IMPORT_REACT}; type Props = ((props: { ${members(names(9))} }) => React.JSX.Element) | { one: string }; export const Card = memo<Props>(props => <div/>);`,
    MIXED_UNION,
  ],
  'react-memo-mixed-wide-call-last.tsx': [
    `${IMPORT_REACT}; type Props = { one: string } | ((props: { ${members(names(9))} }) => React.JSX.Element); export const Card = memo<Props>(props => <div/>);`,
    MIXED_UNION,
  ],
  'react-type-only-wrapper.tsx': [
    `import type { memo } from 'react'; const memo = (fn: unknown) => fn; interface Props { ${members(names(12))} }; export const Card = memo((props: Props) => <div/>);`,
    ' 12 application-defined',
  ],
  'svelte-aliased-utility.svelte': [
    svelte(
      `import type { Partial as ForeignPartial } from './foreign'; let props: ForeignPartial<{ ${members(names(12))} }> = $props();`,
    ),
    "`ForeignPartial` is imported from './foreign'",
  ],
}
