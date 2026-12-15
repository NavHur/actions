import assert from 'node:assert/strict'
import { test } from 'node:test'

import { fixtureTestTimeoutMs, lintConfig, lintFixture } from './fixture-runner.mjs'

const timeout = fixtureTestTimeoutMs
const config = lintConfig(
  { types: 'prefer-type-alias.mjs' },
  { 'types/prefer-type-alias': 'error' },
)

function reportedLines(fixture) {
  const { diagnostics } = lintFixture(fixture, config)
  for (const { code } of diagnostics) assert.equal(code, 'types(prefer-type-alias)')
  return diagnostics.map(({ line }) => line)
}

// govstructure's fixture: `declare namespace Ambient` (line 24) merges, as nearwork allowed.
test('prefer type aliases except in global, module and ambient namespace blocks', { timeout }, () => {
  assert.deepEqual(reportedLines('prefer-type-alias.ts.fixture'), [1, 5, 29, 34])
})

// nearwork's fixture, with nested and exported forms of each ambient block.
test('interfaces nested in ambient blocks merge; local namespaces do not', { timeout }, () => {
  assert.deepEqual(reportedLines('prefer-type-alias-ambient.ts.fixture'), [1, 22, 24])
})

// A global-script .d.ts, which nearwork's copy reported.
test('allow global-script declaration files to merge interfaces', { timeout }, () => {
  assert.deepEqual(reportedLines('prefer-type-alias.d.ts.fixture'), [])
})

test('still require type aliases in external-module declaration files', { timeout }, () => {
  assert.deepEqual(reportedLines('prefer-type-alias.module.d.ts.fixture'), [1])
})
