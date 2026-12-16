import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { test } from 'node:test'

import { fixturesDirectory, fixtureTestTimeoutMs, lintConfig, lintFixture } from './fixture-runner.mjs'

const timeout = fixtureTestTimeoutMs
const scores = 'cognitive-complexity-scores.js.fixture'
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

test('the rule scores the whitepaper examples and the recursion cases', { timeout }, () => {
  const expectations = [
    ...readFileSync(join(fixturesDirectory, scores), 'utf8').matchAll(
      /^[ \t]*\/\/ expect (#?\w+) (\d+)$/gm,
    ),
  ].map(([, name, score]) => ({ name, score: Number(score) }))
  assert.ok(expectations.length >= 10, 'fixture declares expected scores')

  const { status, messages: output } = messages(scores)
  assert.equal(status, 1)
  for (const { name, score } of expectations) {
    const message = reported(output, name)
    if (score === 0) assert.equal(message, undefined, name)
    else assert.match(message ?? `${name}: not reported`, new RegExp(`cognitive complexity ${score},`))
  }
})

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

test('recursion follows value bindings through TypeScript wrappers', { timeout }, () => {
  const { messages: output } = messages('cognitive-complexity-bindings.ts.fixture')
  const names = [
    'typeShadow', 'nonNull', 'typed', 'handler', 'typeFirst', 'valueFirst', 'asserted', 'walk', 'visit', 'viaLiteral',
  ]
  assert.equal(output.length, names.length)
  for (const name of names)
    assert.match(reported(output, name) ?? name, /cognitive complexity 1,/)
})

test('a long flat chain of const aliases still scores the method', { timeout }, () => {
  const aliases = Array.from({ length: 5000 }, (_, n) => `const a${n + 1} = a${n};`)
  const source = [
    'const a0 = { methods: {} };',
    ...aliases,
    'a0.methods.walk = () => a0.methods.walk();',
    '',
  ].join('\n')
  const { diagnostics } = lintFixture('alias-chain.js', config({ max: 0 }), { source })
  assert.deepEqual(
    diagnostics.map(({ code, message }) => [code, message]),
    [
      [
        'pbp(cognitive-complexity)',
        'Function `walk` has cognitive complexity 1, above the limit of 0. Split the branching into smaller named functions.',
      ],
    ],
  )
})
