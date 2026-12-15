// Adopted from NavHur/leetwiz (53bf6b4), less entries the other tables hold:
//   tools/oxlint/max-props.fixtures.ts
// Each entry pins what this rule reports, which may differ from what that repo expected.

const IMPORT_REACT = `import React, { forwardRef, memo, type ComponentProps, type ComponentType, type FC } from 'react'`

const members = (list) => list.map((name) => `${name}: string`).join('; ')

const names = (n, prefix = 'p') => Array.from({ length: n }, (_, index) => `${prefix}${index + 1}`)

const svelte = (script) => `<script lang="ts">\n${script}\n</script>\n\n<p>component</p>\n`

export const neverReported = {
  'react-memo-empty-union.tsx': `${IMPORT_REACT}; type Impossible = never; type Props = never | Impossible; export const Card = memo<Props>(props => <div/>);`,
  'react-foreign-qualified-heritage.tsx': `import { memo } from 'react'; import * as Other from 'other'; interface Props { ${members(names(12))} }; interface Component extends Other.FC<Props> {}; export const Card = memo<Component>(props => <div/>);`,
  'react-foreign-component-type.tsx': `import { memo } from 'react'; import type { FC } from 'other'; interface Props { ${members(names(12))} }; export const Card = memo<FC<Props>>(props => <div/>);`,
  'react-memo-cyclic-callable.tsx': `${IMPORT_REACT}; interface A extends B {}; interface B extends A {}; export const Card = memo<A>(props => <div/>);`,
  'react-unrelated-import-equals.tsx': `import R = require('other'); interface Props { ${members(names(12))} }; export const Card = R.memo((props: Props) => <div/>);`,
  'react-unrelated-memo.tsx': `const memo = (fn: unknown) => fn; interface Props { ${members(names(12))} }; export const Card = memo((props: Props) => <div/>);`,
  'react-shadowed-memo.tsx': `import { memo } from 'react'; interface Props { ${members(names(12))} }; function helper(memo: (fn: unknown) => unknown) { const Card = memo((props: Props) => <div/>); return Card; }`,
  'react-unrelated-namespace.tsx': `import * as React from 'other'; interface Props { ${members(names(12))} }; export const Card = React.memo((props: Props) => <div/>);`,
  'svelte-method-props.svelte': svelte(
    `const model = { $props: () => ({}) }; let { ${names(12).join(', ')} } = model.$props();`,
  ),
  'external-props-only-leetwiz.tsx': `${IMPORT_REACT}\nexport function Button(props: ComponentProps<'button'>) {\n  return <button {...props} />\n}\n`,
  'svelte4-module-only.svelte': `<script module>export let ${names(12).join(', ')};</script><p>component</p>`,
  'svelte4-context-module.svelte': `<script context="module">export let ${names(12).join(', ')};</script><p>component</p>`,
  'svelte4-const-exports.svelte': svelte(
    `const ${names(12)
      .map((name) => `${name} = 1`)
      .join(', ')}; export { ${names(12).join(', ')} }`,
  ),
}
