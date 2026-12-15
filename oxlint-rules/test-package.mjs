// Exercise the packed consumer contract in an isolated pnpm-style workspace.
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = fileURLToPath(new URL('.', import.meta.url))
const scratch = mkdtempSync(join(tmpdir(), 'oxlint-rules-package-'))
const dependencies = join(here, 'max-props/node_modules')
const oxlint = join(dependencies, '.bin/oxlint')
const cwd = join(scratch, 'apps/ui')
const installed = 'node_modules/@navhur/oxlint-rules'
const options = { cwd, encoding: 'utf8', stdio: 'pipe' }

function installPackedRules() {
  const archive = execFileSync('npm', ['pack', '--offline', '--pack-destination', scratch], {
    cwd: here,
    encoding: 'utf8',
    stdio: 'pipe',
  }).trim()
  const store = join(scratch, 'node_modules/.pnpm/oxlint-rules/node_modules/@navhur/oxlint-rules')
  mkdirSync(store, { recursive: true })
  execFileSync('tar', ['-xzf', join(scratch, archive), '-C', store, '--strip-components=1'])
  mkdirSync(join(cwd, 'node_modules/@navhur'), { recursive: true })
  mkdirSync(join(cwd, 'node_modules/@astrojs'))
  symlinkSync(store, join(cwd, installed))
  for (const parser of ['svelte', '@astrojs/compiler-rs'])
    symlinkSync(join(dependencies, parser), join(cwd, 'node_modules', parser))
}

function lintPackagedRules() {
  writeFileSync(
    join(cwd, '.oxlintrc.json'),
    JSON.stringify({
      categories: { correctness: 'off' },
      jsPlugins: [
        { name: 'pbp', specifier: '@navhur/oxlint-rules/cognitive-complexity' },
        { name: 'props', specifier: '@navhur/oxlint-rules/max-props' },
        { name: 'nested-conditional', specifier: '@navhur/oxlint-rules/nested-ternary' },
      ],
      rules: {
        'pbp/cognitive-complexity': ['error', { max: 0 }],
        'props/max-props': ['error', { max: 1 }],
        'nested-conditional/no-nested-ternary': 'error',
      },
    }),
  )
  writeFileSync(
    join(cwd, 'Card.tsx'),
    'export function Card(props: { a: boolean; b: boolean }) { return <p>{props.a ? (props.b ? 1 : 2) : 3}</p> }',
  )
  assert.throws(
    () => execFileSync(oxlint, ['-f', 'json', 'Card.tsx'], options),
    (error) => {
      assert.equal(error.status, 1)
      const messages = JSON.parse(error.stdout).diagnostics.map(({ message }) => message)
      for (const report of [
        'cognitive complexity',
        '2 application-defined props',
        'Nested conditional expression',
      ])
        assert.ok(
          messages.some((message) => message.includes(report)),
          report,
        )
      return true
    },
  )
}

// The exports lintPackagedRules loads together, and one sample for each other export: its plugin
// name, a rule it reports, and a file that rule reports.
const COMBINED_EXPORTS = ['./cognitive-complexity', './max-props', './nested-ternary']
const SAMPLES = {
  './anti-slop': {
    plugin: 'anti-slop',
    rule: 'no-reflect-get',
    file: 'read.ts',
    source: 'export const read = (record: object) => Reflect.get(record, "key")\n',
  },
  './design': {
    plugin: 'design',
    rule: 'no-arbitrary-text-size',
    file: 'Label.tsx',
    source: 'export const Label = () => <p className="text-[10px]">a</p>\n',
  },
  './guards': {
    plugin: 'guards',
    rule: 'no-hand-rolled-sql-escape',
    file: 'sql.ts',
    source: 'export const quote = (value: string) => value.replaceAll("\'", "\'\'")\n',
  },
  './no-long-comment': {
    plugin: 'comments',
    rule: 'no-long-comment',
    file: 'notes.ts',
    source: '// one\n// two\n// three\nexport const notes = 1\n',
  },
  './prefer-type-alias': {
    plugin: 'types',
    rule: 'prefer-type-alias',
    file: 'shape.ts',
    source: 'export interface Shape { side: number }\n',
  },
}

function lintSample(entry, { plugin, rule, ruleOptions, file, source }) {
  writeFileSync(
    join(cwd, '.oxlintrc.json'),
    JSON.stringify({
      categories: { correctness: 'off' },
      jsPlugins: [{ name: plugin, specifier: `@navhur/oxlint-rules${entry.slice(1)}` }],
      rules: { [`${plugin}/${rule}`]: ruleOptions === undefined ? 'error' : ['error', ruleOptions] },
    }),
  )
  writeFileSync(join(cwd, file), source)
  assert.throws(
    () => execFileSync(oxlint, ['-f', 'json', file], options),
    (error) => {
      assert.equal(error.status, 1, `${entry}: ${error.stdout}${error.stderr}`)
      const codes = JSON.parse(error.stdout).diagnostics.map(({ code }) => code)
      assert.deepEqual(codes, [`${plugin}(${rule})`], entry)
      return true
    },
  )
}

// Every export but the max-props/* files loads from the tarball and reports.
function lintEachExport() {
  const manifest = JSON.parse(readFileSync(join(here, 'package.json'), 'utf8'))
  const entries = Object.keys(manifest.exports).filter((entry) => !entry.endsWith('/*'))
  assert.deepEqual(entries.toSorted(), [...COMBINED_EXPORTS, ...Object.keys(SAMPLES)].toSorted())
  for (const [entry, sample] of Object.entries(SAMPLES)) lintSample(entry, sample)
}

function checkCompanionCli() {
  writeFileSync(join(cwd, 'bad.svelte'), '<p>{a ? (b ? 1 : 2) : 3}</p>')
  const args = [
    join(installed, 'max-props/template-ternaries.mjs'),
    '--oxlint',
    oxlint,
    'bad.svelte',
  ]
  for (const flags of [[], ['--preserve-symlinks-main']])
    assert.throws(
      () => execFileSync(process.execPath, [...flags, ...args], options),
      (error) =>
        error.status === 1 && /bad\.svelte:1: Nested conditional expression/.test(error.stderr),
    )
}

function checkInstalledFixtures() {
  const require = createRequire(join(cwd, 'package.json'))
  for (const entry of ['test.mjs', 'template-ternaries.mjs'])
    require.resolve(`@navhur/oxlint-rules/max-props/${entry}`)
  const args = [join(installed, 'max-props/test.mjs'), oxlint]
  execFileSync(process.execPath, args, options)
  const relativePlugin = join(installed, 'max-props/max-props.mjs')
  execFileSync(process.execPath, [...args, relativePlugin], options)
}

try {
  installPackedRules()
  lintPackagedRules()
  lintEachExport()
  checkCompanionCli()
  checkInstalledFixtures()
  console.log('packed oxlint rules consumer checks passed')
} finally {
  rmSync(scratch, { recursive: true, force: true })
}
