// Adopted from NavHur/pnav (9b4a949), less entries the other tables hold:
//   scripts/lint/max-props.fixtures.mjs
// Each entry pins what this rule reports, which may differ from what that repo expected.
import { astro, members, names, svelte } from './fixture-sources.mjs'

export const exactReports = {
  'react-imported-utility.tsx': [
    `import type { Readonly } from './external'\nexport function Card(props: Readonly) { return <div /> }\n`,
    'alias the imported `Readonly`',
  ],
  'svelte-imported-utility.svelte': [
    svelte(
      `import type { Required } from './external'\ntype Props = Required<{ label: string }>\nlet props: Props = $props()`,
    ),
    'alias the imported `Required`',
  ],
  'astro-imported-utility.astro': [
    astro(
      `import type { Partial } from './external'\ninterface Props extends Partial<{ label: string }> {}\n`,
    ),
    'alias the imported `Partial`',
  ],
  'local-fc.tsx': [
    `type FC<T> = (x: string) => string\ninterface Props { ${members(names(12))} }\nconst Config: FC<Props> = (x) => x\n`,
    'does not return a React element type',
  ],
  'aliased-utility.tsx': [
    `import type { Readonly as External } from './external'\nexport function Card(props: External) { return <div /> }\n`,
    "`External` is imported from './external'",
  ],
}
