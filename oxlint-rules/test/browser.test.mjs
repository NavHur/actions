import assert from 'node:assert/strict'
import { test } from 'node:test'
import { fixtureTestTimeoutMs, lintConfig, lintFixture } from './fixture-runner.mjs'
import { FRESH_ARRAY_ADVICE } from './preset-samples.mjs'

const config = lintConfig(
  { browser: 'browser/index.mjs' },
  { 'browser/no-es2023-array-methods': 'error', 'browser/no-shared-array-mutation': 'error' },
)
const unicorn = {
  categories: { correctness: 'off' },
  plugins: ['unicorn'],
  rules: { 'unicorn/no-array-sort': 'error', 'unicorn/no-array-reverse': 'error' },
}

function reportedLines(lines, lintConfiguration = config) {
  const source = `declare const xs: number[]\n${lines.join('\n')}\n`
  const { diagnostics } = lintFixture('sample.ts', lintConfiguration, { source })
  return diagnostics.map(({ line }) => lines[line - 2]).sort()
}

test('reports each ES2023 copying method, however it is reached', { timeout: fixtureTestTimeoutMs }, () => {
  const missing = [
    'export const a = xs.toSorted()',
    'export const b = xs?.toReversed()',
    "export const c = xs['toSpliced'](0, 1)",
    'export const d = Array.prototype.toSorted.call(xs)',
    'export const { toReversed } = xs',
    'export const e = xs[`toSorted`]()',
    "export const { 'toReversed': rev } = xs",
    "export const f = xs['toSorted' as const]()",
    "export const { ['toSpliced' as const]: splice } = xs",
    'const [fallback = Array.prototype.toSorted] = []',
    'Array.prototype.toSorted ??= xs.toReversed',
  ]
  assert.deepEqual(reportedLines(missing), missing.toSorted())
})

test('leaves lookalikes alone', { timeout: fixtureTestTimeoutMs }, () => {
  const allowed = [
    'declare const date: { with(fields: object): unknown }',
    'export const a = date.with({})',
    'export const b = xs.with(0, 1)',
    'export const toSorted = 1',
    'export const c = { toSorted: 1 }',
    'export class List { #sort() {} #toSorted() {} read() { return [this.#sort(), this.#toSorted()] } }',
    'Array.prototype.toSorted = () => []',
    'Array.prototype.toReversed ??= () => []',
    'Array.prototype.toSorted ||= () => []',
    'Array.prototype.toSpliced &&= () => []',
    ';[Array.prototype.toSpliced] = [() => []]',
    ';[{ fn: Array.prototype.toSorted = () => [] }, ...Array.prototype.toReversed] = values',
  ]
  assert.deepEqual(reportedLines(allowed), [])
})

test('accepts a sorted or reversed spread copy', { timeout: fixtureTestTimeoutMs }, () => {
  const copies = [
    "export const copied = [...xs]['sort']()",
    'export const merged = [...xs, ...xs].sort()',
    'export const appended = [...xs, 1].reverse()',
    'export const typed = ([...xs] satisfies number[]).sort()',
    'export const chained = ([...xs].sort!)().reverse()',
    'export const a = [...xs].sort()',
    'export const b = [...xs].sort((p, q) => p - q)',
    'export const c = [...xs].reverse()',
    'export const d = [...xs].sort().reverse()',
    'export const e = [...xs.map((x) => x)].sort()',
  ]
  assert.deepEqual(reportedLines(copies), [])
})

// Cases where the replaced unicorn rules and this one must agree.
test('reports what the unicorn rules report on an array it did not copy', { timeout: fixtureTestTimeoutMs }, () => {
  const shared = [
    "export const sorted = xs['sort']()",
    "export const reversed = xs['reverse']()",
    'export const template = xs[`reverse`]()',
    'export const asserted = (xs.sort!)()',
    'export const a = xs.sort()',
    'export const b = xs.reverse()',
    'export const c = xs?.sort((p, q) => p - q)',
    'export const d = [1, ...xs].map((x) => x).reverse()',
    'export function f() { return xs.sort() }',
    'xs.sort().forEach(String)',
  ]
  assert.deepEqual(reportedLines(shared), shared.toSorted())
  assert.deepEqual(reportedLines(shared, unicorn), shared.toSorted())
  const inPlace = ['xs.sort()', 'xs.reverse()', 'xs?.sort()']
  assert.deepEqual(reportedLines(inPlace), [])
  assert.deepEqual(reportedLines(inPlace, unicorn), [])
})

test('suggests the matching operation on a copy', { timeout: fixtureTestTimeoutMs }, () => {
  const source = 'xs.toSorted()\nxs.toReversed()\nxs.toSpliced(0, 1)\n'
  const { diagnostics } = lintFixture('sample.ts', config, { source })
  const hints = ['[...items].sort()', '[...items].reverse()', 'copy.splice(']
  assert.equal(diagnostics.length, hints.length)
  for (const { line, message } of diagnostics) {
    assert.match(message, /Chrome 107 to 109/)
    assert.ok(message.includes(hints[line - 1]), message)
  }
})

// test-package.mjs checks that the advice passes the whole preset.
test('suggests a copy for a shared array and a statement for a new one', { timeout: fixtureTestTimeoutMs }, () => {
  const { diagnostics } = lintFixture('sample.ts', config, { source: "export const parts = text.split(',').sort()\n" })
  assert.equal(diagnostics.length, 1)
  for (const advice of ['[...items].sort()', FRESH_ARRAY_ADVICE])
    assert.ok(diagnostics[0].message.includes(advice), diagnostics[0].message)
})
