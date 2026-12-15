import assert from 'node:assert/strict'
import { readdirSync } from 'node:fs'
import { join } from 'node:path'
import { test } from 'node:test'

import plugin from '../anti-slop/index.mjs'
import { fixturesDirectory, fixtureTestTimeoutMs, lintConfig, lintFixture } from './fixture-runner.mjs'
import { expectedDetails } from './markers.mjs'

const directory = 'anti-slop'
const suffix = '.ts.fixture'
// Rule options by fixture; the others run with the rule's defaults.
const OPTIONS = { 'no-runtime-typeof.type-guards': { allowInTypeGuards: true } }

// `<rule>.ts.fixture`, or `<rule>.<variant>.ts.fixture` for a rule's extra files.
const fixtures = readdirSync(join(fixturesDirectory, directory))
  .filter((name) => name.endsWith(suffix))
  .map((name) => name.slice(0, -suffix.length))

function lint(fixture) {
  const rule = fixture.split('.')[0]
  const options = OPTIONS[fixture]
  const config = lintConfig(
    { 'anti-slop': 'anti-slop/index.mjs' },
    { [`anti-slop/${rule}`]: options === undefined ? 'error' : ['error', options] },
  )
  const { diagnostics } = lintFixture(`${directory}/${fixture}${suffix}`, config)
  for (const { code } of diagnostics) assert.equal(code, `anti-slop(${rule})`)
  return diagnostics
}

// Remove and return the first reported finding on `line` that contains `detail`.
function takeReported(reported, line, detail) {
  const index = reported.findIndex(
    (finding) => finding.line === line && finding.message.includes(detail),
  )
  return index < 0 ? undefined : reported.splice(index, 1)[0]
}

test('every registered rule has a fixture, and every fixture names a registered rule', () => {
  const tested = new Set(fixtures.map((fixture) => fixture.split('.')[0]))
  assert.deepEqual([...tested].toSorted(), Object.keys(plugin.rules).toSorted())
})

for (const fixture of fixtures)
  test(`${fixture} reports every bad line and no other`, { timeout: fixtureTestTimeoutMs }, () => {
    const { bad, ok } = expectedDetails(`${directory}/${fixture}${suffix}`)
    const reported = lint(fixture)
    assert.ok(ok.size > 0, 'fixture declares allowed cases')
    for (const { line, detail } of bad)
      assert.ok(takeReported(reported, line, detail), `line ${line} should report "${detail}"`)
    assert.deepEqual(reported, [], 'unexpected findings')
  })
