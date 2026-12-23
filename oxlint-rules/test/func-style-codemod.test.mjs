import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test } from 'node:test'
import { fileURLToPath } from 'node:url'

const here = fileURLToPath(new URL('..', import.meta.url))
const oxlint = join(here, 'max-props/node_modules/.bin/oxlint')

// Runs `oxlint --fix` with only the codemod, and returns the rewritten source and what is left.
function convert(source, file = 'sample.ts') {
  const directory = mkdtempSync(join(tmpdir(), 'func-style-codemod-'))
  try {
    const config = {
      categories: { correctness: 'off' },
      jsPlugins: [{ name: 'codemod', specifier: join(here, 'func-style-codemod.mjs') }],
      rules: { 'codemod/func-style': 'error' },
    }
    writeFileSync(join(directory, '.oxlintrc.json'), JSON.stringify(config))
    writeFileSync(join(directory, file), source)
    const run = spawnSync(oxlint, ['--fix', '-f', 'json', file], { cwd: directory, encoding: 'utf8' })
    const { diagnostics } = JSON.parse(run.stdout)
    return {
      output: readFileSync(join(directory, file), 'utf8'),
      left: diagnostics.map(({ message }) => message),
    }
  } finally {
    rmSync(directory, { recursive: true, force: true })
  }
}

const CONVERTED = [
  ['const f = () => 1', 'function f() {\n  return 1\n}'],
  ['export const f = async (a: string): Promise<string> => { return a };', 'export async function f(a: string): Promise<string> { return a }'],
  ['const f = x => ({ x })', 'function f(x) {\n  return { x }\n}'],
  ['const f = <T,>(value: T): T => value', 'function f<T,>(value: T): T {\n  return value\n}'],
  ['const f = (a: unknown): a is string => typeof a === "string"', 'function f(a: unknown): a is string {\n  return typeof a === "string"\n}'],
  ['const f = () => (g(), 2)', 'function f() {\n  return (g(), 2)\n}'],
  ['const f = function () { return this }', 'function f() { return this }'],
  ['const f = async function* named<T>(a: T) { yield a }', 'async function* f<T>(a: T) { yield a }'],
  ['const f = () => {\n  // kept\n}', 'function f() {\n  // kept\n}'],
  // `this` inside a nested function or class is that one's own.
  ['const f = () => function () { return this }', 'function f() {\n  return function () { return this }\n}'],
]

for (const [source, expected] of CONVERTED)
  test(`converts ${JSON.stringify(source)}`, () => {
    assert.deepEqual(convert(source), { output: expected, left: [] })
  })

// Fixes of nested arrows overlap, so one `--fix` run takes only the outer one.
test('converts nested arrows in a second run', () => {
  const source = 'const outer = () => {\n  const inner = () => 1\n  return inner\n}'
  const { output, left } = convert(convert(source).output)
  assert.deepEqual(left, [])
  assert.match(output, /function outer\(\) \{\n {2}function inner\(\) \{/)
})

const BY_HAND = [
  ['const f: () => number = () => 1', 'type annotation'],
  ['let f = () => 1\nf = () => 2', 'reassigned'],
  ['const f = () => 1, g = 2', 'shares a statement'],
  ['switch (1) { case 1: const f = () => 1; f() }', 'not directly in'],
  ['const f = function other() { return other }', 'another name'],
  ['function g() { const f = () => this\n return f }', '`this`'],
  ['function g() { const f = () => arguments\n return f }', '`arguments`'],
  ['class A extends B { m() { const f = () => super.m()\n return f } }', '`super`'],
  ['const f = () => /* why */ 1', 'comment'],
  ['const f = () => { throw new Error() }', 'never'],
]

for (const [source, reason] of BY_HAND)
  test(`leaves ${JSON.stringify(source)} and says why`, () => {
    const { output, left } = convert(source)
    assert.equal(output, source)
    assert.equal(left.length, 1, String(left))
    assert.ok(left[0].includes(reason), left[0])
  })
