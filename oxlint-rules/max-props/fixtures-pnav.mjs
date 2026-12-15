// Adopted from NavHur/pnav (9b4a949), less entries the other tables hold:
//   scripts/lint/max-props.fixtures.mjs
// Each entry pins what this rule reports, which may differ from what that repo expected.
import { IMPORT_REACT, members, names } from './fixture-sources.mjs'

const competingHints = (n, signatures, small, declaration) =>
  `${IMPORT_REACT}
interface Props { ${members(names(n))} }
interface Small { ${members(names(small))} }
interface CardComponent { ${signatures.map((params) => `(${params}): React.ReactElement`).join('; ')} }
export const ${declaration}
`

export const boundaryForms = {
  'react-aliased-memo.tsx': (n) =>
    `import { memo as wrap } from 'react'\ninterface Props { ${members(names(n))} }\nexport const Card = wrap((props: Props) => <div>{props.p1}</div>)\n`,
  'react-named-default-memo.tsx': (n) =>
    `import { default as React } from 'react'\ninterface Props { ${members(names(n))} }\nexport const Card = React.memo((props: Props) => <div>{props.p1}</div>)\n`,
  'react-named-default-fc.tsx': (n) =>
    `import { default as React } from 'react'\ninterface Props { ${members(names(n))} }\nexport const Card: React.FC<Props> = (props) => <div>{props.p1}</div>\n`,
  'react-quoted-memo.tsx': (n) =>
    `import { 'memo' as wrap } from 'react'\ninterface Props { ${members(names(n))} }\nexport const Card = wrap((props: Props) => <div>{props.p1}</div>)\n`,
  'react-aliased-forward-ref.tsx': (n) =>
    `import { forwardRef as wrap } from 'react'\ninterface Props { ${members(names(n))} }\nexport const Card = wrap<HTMLDivElement, Props>((props, ref) => <div ref={ref}>{props.p1}</div>)\n`,
  'react-namespace-memo-pnav.tsx': (n) =>
    `import * as R from 'react'\ninterface Props { ${members(names(n))} }\nexport const Card = R.memo((props: Props) => <div>{props.p1}</div>)\n`,
  'react-aliased-fc.tsx': (n) =>
    `import type { FC as Component } from 'react'\ninterface Props { ${members(names(n))} }\nexport const Card: Component<Props> = (props) => <div>{props.p1}</div>\n`,
  'react-qualified-fc.tsx': (n) =>
    `import type * as R from 'react'\ninterface Props { ${members(names(n))} }\nexport const Card: R.FunctionComponent<Props> = (props) => <div>{props.p1}</div>\n`,
  'react-memo-callable-pnav.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Props { ${members(names(n))} }\ntype CardComponent = (props: Props) => React.ReactElement\nexport const Card = memo<CardComponent>((props) => <div>{props.p1}</div>)\n`,
  'react-memo-callable-interface-pnav.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Props { ${members(names(n))} }\ninterface CardComponent { (props: Props): React.ReactElement }\nexport const Card = memo<CardComponent>((props) => <div>{props.p1}</div>)\n`,
  'react-memo-inherited-callable-pnav.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Props { ${members(names(n))} }\ninterface Base { (props: Props): React.ReactElement }\ninterface CardComponent extends Base {}\nexport const Card = memo<CardComponent>((props) => <div>{props.p1}</div>)\n`,
  'react-memo-intersection-callable.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Props { ${members(names(n))} }\ntype CardComponent = ((props: Props) => React.ReactElement) & { displayName?: string }\nexport const Card = memo<CardComponent>((props) => <div>{props.p1}</div>)\n`,
  'react-memo-qualified-fc-heritage.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Props { ${members(names(n))} }\ninterface CardComponent extends React.FC<Props> {}\nexport const Card = memo<CardComponent>(() => <div />)\n`,
  'react-memo-named-fc-heritage.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Props { ${members(names(n))} }\ninterface CardComponent extends FC<Props> {}\nexport const Card = memo<CardComponent>(() => <div />)\n`,
  'react-memo-merged-zero-first.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Props { ${members(names(n))} }\ninterface CardComponent { (): React.ReactElement }\ninterface CardComponent { (props: Props): React.ReactElement }\nexport const Card = memo<CardComponent>(() => <div />)\n`,
  'react-memo-merged-props-first.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Props { ${members(names(n))} }\ninterface CardComponent { (props: Props): React.ReactElement }\ninterface CardComponent { (): React.ReactElement }\nexport const Card = memo<CardComponent>(() => <div />)\n`,
  'react-memo-overload-zero-first.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Props { ${members(names(n))} }\ninterface CardComponent { (): React.ReactElement; (props: Props): React.ReactElement }\nexport const Card = memo<CardComponent>(() => <div />)\n`,
  'react-memo-overload-props-first.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Props { ${members(names(n))} }\ninterface CardComponent { (props: Props): React.ReactElement; (): React.ReactElement }\nexport const Card = memo<CardComponent>(() => <div />)\n`,
  'react-memo-intersection-zero-first.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Props { ${members(names(n))} }\ntype CardComponent = (() => React.ReactElement) & ((props: Props) => React.ReactElement)\nexport const Card = memo<CardComponent>(() => <div />)\n`,
  'react-memo-intersection-props-first.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Props { ${members(names(n))} }\ntype CardComponent = ((props: Props) => React.ReactElement) & (() => React.ReactElement)\nexport const Card = memo<CardComponent>(() => <div />)\n`,
  'react-memo-heritage-zero-own.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Props { ${members(names(n))} }\ninterface Base { (props: Props): React.ReactElement }\ninterface CardComponent extends Base { (): React.ReactElement }\nexport const Card = memo<CardComponent>(() => <div />)\n`,
  'react-memo-heritage-props-own.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Props { ${members(names(n))} }\ninterface Base { (): React.ReactElement }\ninterface CardComponent extends Base { (props: Props): React.ReactElement }\nexport const Card = memo<CardComponent>(() => <div />)\n`,
  'react-memo-heritage-zero-first.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Props { ${members(names(n))} }\ninterface Empty { (): React.ReactElement }\ninterface Base { (props: Props): React.ReactElement }\ninterface CardComponent extends Empty, Base {}\nexport const Card = memo<CardComponent>(() => <div />)\n`,
  'react-memo-heritage-props-first.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Props { ${members(names(n))} }\ninterface Empty { (): React.ReactElement }\ninterface Base { (props: Props): React.ReactElement }\ninterface CardComponent extends Base, Empty {}\nexport const Card = memo<CardComponent>(() => <div />)\n`,
  'react-memo-overload-small-first.tsx': (n) =>
    `${IMPORT_REACT}\ninterface Props { ${members(names(n))} }\ninterface CardComponent { (props: { small: string }): React.ReactElement; (props: Props): React.ReactElement }\nexport const Card = memo<CardComponent>(() => <div />)\n`,
  'react-memo-fc-small-zero-first.tsx': (n) =>
    competingHints(
      n,
      ['', 'props: Small'],
      1,
      'Card: FC<Props> = memo<CardComponent>(() => <div />)',
    ),
  'react-memo-fc-small-props-first.tsx': (n) =>
    competingHints(
      n,
      ['props: Small', ''],
      1,
      'Card: FC<Props> = memo<CardComponent>(() => <div />)',
    ),
  'react-memo-fc-empty-zero-first.tsx': (n) =>
    competingHints(
      n,
      ['', 'props: Small'],
      0,
      'Card: FC<Props> = memo<CardComponent>(() => <div />)',
    ),
  'react-memo-fc-empty-props-first.tsx': (n) =>
    competingHints(
      n,
      ['props: Small', ''],
      0,
      'Card: FC<Props> = memo<CardComponent>(() => <div />)',
    ),
  'react-memo-outer-small-zero-first.tsx': (n) =>
    competingHints(
      n,
      ['', 'props: Small'],
      1,
      'Card = memo<Props>(memo<CardComponent>(() => <div />))',
    ),
  'react-memo-outer-small-props-first.tsx': (n) =>
    competingHints(
      n,
      ['props: Small', ''],
      1,
      'Card = memo<Props>(memo<CardComponent>(() => <div />))',
    ),
  'react-memo-outer-empty-zero-first.tsx': (n) =>
    competingHints(
      n,
      ['', 'props: Small'],
      0,
      'Card = memo<Props>(memo<CardComponent>(() => <div />))',
    ),
  'react-memo-outer-empty-props-first.tsx': (n) =>
    competingHints(
      n,
      ['props: Small', ''],
      0,
      'Card = memo<Props>(memo<CardComponent>(() => <div />))',
    ),
  'astro-spaced-opening-fence.astro': (n) =>
    `---   \ninterface Props { ${members(names(n))} }\n---\n<p>{Astro.props.p1}</p>\n`,
  'astro-tabbed-opening-fence.astro': (n) =>
    `---\t\ninterface Props { ${members(names(n))} }\n---\n<p>{Astro.props.p1}</p>\n`,
  'astro-indented-closing-fence.astro': (n) =>
    `---\ninterface Props { ${members(names(n))} }\n  ---\n<p>{Astro.props.p1}</p>\n`,
}

export const neverReported = {
  'literal-script-string.astro': `---\nconst x = 1\n---\n<p>{"<script>const b = 2</script>"}</p>\n`,
  'literal-script-textarea.svelte': `<script lang="ts">let { a } = $props()</script><textarea><script>const f = 6</script></textarea>\n`,
  'react-memo-zero-param.tsx': `${IMPORT_REACT}\ninterface CardComponent { (): React.ReactElement; ${members(names(9))} }\nexport const Card = memo<CardComponent>(() => <div />)\n`,
  'local-memo.tsx': `function memo<T>(x: T): T { return x }\ninterface Props { ${members(names(12))} }\nconst Config = memo((props: Props) => props.p1)\n`,
  'shadowed-memo-pnav.tsx': `import { memo } from 'react'\ninterface Props { ${members(names(12))} }\nfunction helper(memo: <T>(x: T) => T) { const Config = memo((props: Props) => props.p1); return Config }\n`,
  'other-memo.tsx': `import { memo } from './other'\ninterface Props { ${members(names(12))} }\nconst Config = memo((props: Props) => props.p1)\n`,
  'other-react.tsx': `import React from './other'\ninterface Props { ${members(names(12))} }\nconst Config = React.memo((props: Props) => props.p1)\n`,
  'unused-utility.tsx': `import type { Readonly } from './external'\ntype Other = Readonly\nexport function Card(props: { label: string }) { return <div /> }\n`,
  'svelte-nested-browser-script.svelte': `<div><script>export let ${names(12).join(', ')};</script></div>\n<p>component</p>\n`,
}
