import { test } from 'node:test'

import { fixtureTestTimeoutMs, lintConfig, lintFixture } from './fixture-runner.mjs'
import { assertMarkedFindings } from './markers.mjs'

const RULES = [
  'native-semantics',
  'no-arbitrary-text-size', 'no-nested-dialog', 'prefer-radio-for-few-static-options']
const config = lintConfig(
  { design: 'design/index.mjs' },
  Object.fromEntries(RULES.map((rule) => [`design/${rule}`, 'error'])),
)

for (const fixture of [
  'design-typography.tsx.fixture',
  'design-dialogs.tsx.fixture',
  'design-forms.tsx.fixture',
  'design-native-semantics.tsx.fixture',
  'design-native-semantics-children.tsx.fixture',
])
  test(`${fixture} reports every bad line and no ok line`, { timeout: fixtureTestTimeoutMs }, () => {
    assertMarkedFindings(fixture, 'design', lintFixture(fixture, config).diagnostics)
  })
