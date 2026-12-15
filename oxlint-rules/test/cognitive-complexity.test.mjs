import assert from 'node:assert/strict'
import { test } from 'node:test'

import { fixtureTestTimeoutMs, lintConfig, lintFixture } from './fixture-runner.mjs'

const timeout = fixtureTestTimeoutMs
const appendixC = 'cognitive-complexity-appendix-c.ts.fixture'

function config(options) {
  return lintConfig({ pbp: 'pbp.mjs' }, { 'pbp/cognitive-complexity': ['error', options] })
}

function messages(fixture, options = { max: 0 }) {
  const { status, diagnostics } = lintFixture(fixture, config(options))
  for (const { code } of diagnostics) assert.equal(code, 'pbp(cognitive-complexity)')
  return { status, messages: diagnostics.map(({ message }) => message) }
}

function reported(output, name) {
  return output.find((message) => message.startsWith(`Function \`${name}\` has`))
}

test('the rule scores every Appendix C example', { timeout }, () => {
  const { messages: output } = messages(appendixC)
  for (const [name, score] of [
    ['overriddenSymbolFrom', 19],
    ['addVersion', 35],
    ['toRegexp', 20],
  ])
    assert.match(reported(output, name) ?? name, new RegExp(`cognitive complexity ${score},`))
})

test('a report names the limit and asks for smaller functions', { timeout }, () => {
  const { messages: output } = messages(appendixC, { max: 20 })
  assert.deepEqual(output, [
    'Function `addVersion` has cognitive complexity 35, above the limit of 20. Split the branching into smaller named functions.',
  ])
})

test('the default limit is 15', { timeout }, () => {
  const { messages: output } = messages(appendixC, {})
  assert.deepEqual(
    output.map((message) => message.match(/`(\w+)`.*limit of (\d+)/).slice(1)),
    [
      ['overriddenSymbolFrom', '15'],
      ['addVersion', '15'],
      ['toRegexp', '15'],
    ],
  )
})
