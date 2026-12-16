// Adopted from NavHur/HiveFront (a9ccc64), less entries the other tables hold:
//   scripts/max-props-fixtures.mjs
//   scripts/max-props-template-fixtures.mjs
//   scripts/max-props-default-fixtures.mjs
//   scripts/max-props-negative-fixtures.mjs
// Each entry pins what this rule reports, which may differ from what that repo expected.
import { members, names } from './fixture-sources.mjs'

export const neverReported = {
  'shadowed-react-namespace.tsx': `import React from 'react'; interface Props { ${members(names(9))} } function helper(React: { memo: Function }) { const Card = React.memo((props: Props) => <div/>); }`,
  'astro-client-only-hivefront.astro': `<p>client</p><script>interface Props { ${members(names(9))} } const value = Astro.props;</script>`,
  'imported-react-type-namespace.tsx': `import * as React from './external'; interface Props { ${members(names(9))} } export const Card: React.FC<Props> = props => <div/>;`,
  'svelte5-module-script-lets.svelte': `<script lang="ts" module>\n${names(9)
    .map((x) => `  export let m${x} = ''`)
    .join(
      '\n',
    )}\n</script>\n\n<script lang="ts">\n  let { a } = $props()\n</script>\n\n<p>{a}</p>\n`,
}
