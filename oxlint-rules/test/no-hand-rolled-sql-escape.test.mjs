import assert from 'node:assert/strict'
import { test } from 'node:test'

import { fixtureTestTimeoutMs, lintConfig, lintFixture } from './fixture-runner.mjs'

const timeout = fixtureTestTimeoutMs
const fixture = 'no-hand-rolled-sql-escape.ts.fixture'

function lint(options) {
  const rule = options === undefined ? 'error' : ['error', options]
  const config = lintConfig(
    { guards: 'guards/index.mjs' },
    { 'guards/no-hand-rolled-sql-escape': rule },
  )
  return lintFixture(fixture, config).diagnostics
}

test('SQL quote doubling is rejected; shell quoting and other escapes pass', { timeout }, () => {
  const diagnostics = lint()
  assert.deepEqual(
    diagnostics.map(({ line }) => line),
    [3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13],
  )
  for (const { code, message } of diagnostics) {
    assert.equal(code, 'guards(no-hand-rolled-sql-escape)')
    assert.equal(message, 'Hand-rolled SQL quote escaping. Use one shared SQL literal helper.')
  }
})

test('the helper option names the helper to use', { timeout }, () => {
  const helper = 'sqlText() from scripts/listings-pull/sql-literals.ts'
  const messages = new Set(lint({ helper }).map(({ message }) => message))
  assert.deepEqual([...messages], [`Hand-rolled SQL quote escaping. Use ${helper}.`])
})
