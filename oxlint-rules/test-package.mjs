// Exercise the packed consumer contract in an isolated pnpm-style workspace.
import assert from 'node:assert/strict'
import { execFileSync, spawnSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, readFileSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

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
  writeFileSync(join(cwd, 'package.json'), '{ "name": "ui", "private": true, "type": "module" }')
  symlinkSync(store, join(cwd, installed))
  for (const parser of ['svelte', '@astrojs/compiler-rs'])
    symlinkSync(join(dependencies, parser), join(cwd, 'node_modules', parser))
  return store
}

function installVitePlus(store) {
  // The repo's own vite-plus, and the optional peer as pnpm places it beside the package.
  for (const modules of [join(cwd, 'node_modules'), join(store, '../..')])
    symlinkSync(join(dependencies, 'vite-plus'), join(modules, 'vite-plus'))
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

const WEB_PRESET = './web-preset'

// Exercise both the base preset and the optional type-aware rules.
const PRESET_SAMPLE = `import { it } from 'vitest'
export const test = it
export const pick = (a: boolean, b: boolean) => (a ? () => (b ? 1 : 2) : null)
export function branches(n: number) {
  ${'if (n) {} '.repeat(19)}
}
export function Card(p: { ${[...'abcdefghi'].map((name) => `${name}: string`).join('; ')} }) {
  return <p />
}
Promise.resolve(1)
export async function wait() { await 1 }
export async function immediate() { return 1 }
export function inspect(value: object, name: string, items: string[]) {
  String(value)
  for (const index in items) console.log(index)
  if (Promise.resolve(true)) console.log(name as string)
  throw \`bad \${value}\`
}
export function choose(key: 'a' | 'b') {
  switch (key) { case 'a': return 1 }
}
`

// Lints PRESET_SAMPLE through `vp lint`, with the lint block a consumer writes.
function presetReports(rules = null) {
  const config = join(cwd, 'vite.config.ts')
  writeFileSync(
    config,
    `import webPreset, { typeAwareRules } from '@navhur/oxlint-rules/web-preset'
export default {
  lint: {
    extends: [webPreset],
    plugins: ['react', 'typescript'],
    categories: { correctness: 'off' },
    ${rules ? `rules: { ...typeAwareRules, ...${JSON.stringify(rules)} },` : ''}
    options: { typeAware: ${Boolean(rules)} },
  },
}
`,
  )
  writeFileSync(join(cwd, 'tsconfig.json'), JSON.stringify({ include: ['preset.tsx'] }))
  writeFileSync(join(cwd, 'preset.tsx'), PRESET_SAMPLE)
  const vp = join(cwd, 'node_modules/vite-plus/bin/vp')
  if (!rules) checkEffectivePreset(vp)
  const run = spawnSync(process.execPath, [vp, 'lint', '-f', 'json', 'preset.tsx'], options)
  if (run.error) throw run.error
  assert.equal(run.status, 1, `${run.stdout}${run.stderr}`)
  rmSync(config)
  const report = JSON.parse(run.stdout.slice(run.stdout.indexOf('{')))
  return [...new Set(report.diagnostics.map(({ code }) => code))].toSorted()
}

function checkEffectivePreset(vp) {
  const output = execFileSync(process.execPath, [vp, 'lint', '--print-config', 'preset.tsx'], options)
  const { plugins, rules } = JSON.parse(output.slice(output.indexOf('{')))
  assert.deepEqual(plugins.toSorted(), ['react', 'typescript'])
  assert.deepEqual(rules.complexity, ['deny', { max: 18, variant: 'classic' }])
  assert.deepEqual(rules['pbp/cognitive-complexity'], ['deny', { max: 6 }])
  assert.deepEqual(rules['props/max-props'], ['deny', { max: 8 }])
  for (const rule of typeRuleNames) assert.equal(rules[`typescript/${rule}`], undefined, rule)
}

const typeRuleNames = [
  'await-thenable',
  'no-base-to-string',
  'no-floating-promises',
  'no-for-in-array',
  'no-misused-promises',
  'no-unnecessary-type-assertion',
  'only-throw-error',
  'require-await',
  'restrict-template-expressions',
  'switch-exhaustiveness-check',
]
const typeReports = typeRuleNames.map((rule) => `typescript(${rule})`)

function lintWebPreset() {
  const base = [
    'eslint(complexity)',
    'nested-conditional(no-nested-ternary)',
    'pbp(cognitive-complexity)',
    'props(max-props)',
    'vite-plus(prefer-vite-plus-imports)',
  ]
  assert.deepEqual(presetReports(), base)
  assert.deepEqual(presetReports({}), [...base, ...typeReports].toSorted())
  const overridden = presetReports({
    complexity: ['error', { max: 30 }],
    'pbp/cognitive-complexity': ['error', { max: 30 }],
    'props/max-props': 'off',
    // No options, so the preset's acrossFunctions is gone and the sample's ternary passes.
    'nested-conditional/no-nested-ternary': 'error',
  })
  assert.deepEqual(overridden, [
    ...typeReports,
    'vite-plus(prefer-vite-plus-imports)',
  ])
}

function typecheckWebPreset() {
  writeFileSync(
    join(cwd, 'consumer.mts'),
    `import webPreset, { typeAwareRules } from '@navhur/oxlint-rules/web-preset'
import type { OxlintConfig } from 'vite-plus/lint'
export const lint: OxlintConfig = { extends: [webPreset], rules: { ...typeAwareRules } }
// @ts-expect-error the preset is typed, not any
export const wrong: number = webPreset
`,
  )
  const flags = ['--noEmit', '--strict', '--skipLibCheck', '--module', 'nodenext', 'consumer.mts']
  execFileSync(process.execPath, [join(dependencies, 'typescript/bin/tsc'), ...flags], options)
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
  const covered = [...COMBINED_EXPORTS, ...Object.keys(SAMPLES), TEMPLATE_COMPLEXITY, WEB_PRESET]
  assert.deepEqual(entries.toSorted(), covered.toSorted())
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
  checkTemplateExample(args.slice(0, -1))
  checkCompanionAcrossFunctions(args.slice(0, -1))
}

function checkTemplateExample(command) {
  const readme = readFileSync(join(cwd, installed, 'README.md'), 'utf8')
  const section = readme.split('## Web preset')[1].split('## Use')[0]
  const example = section.split('```json\n')[1].split('```')[0]
  writeFileSync(join(cwd, 'templates.json'), example)
  writeFileSync(join(cwd, 'across.svelte'), '<p>{a ? items.map((i) => (i ? 1 : 2)) : 3}</p>')
  const args = [...command, '--native-config', 'templates.json', 'across.svelte']
  assert.throws(
    () => execFileSync(process.execPath, args, options),
    (error) =>
      error.status === 1 && /across.svelte:1: Nested conditional expression/.test(error.stderr),
  )
}

// The companion reads acrossFunctions from the project's discovered .oxlintrc.json.
function checkCompanionAcrossFunctions(command) {
  writeFileSync(join(cwd, 'across.svelte'), '<p>{a ? items.map((i) => (i ? 1 : 2)) : 3}</p>')
  const config = (ruleOptions) =>
    JSON.stringify({
      jsPlugins: [{ name: 'nested-conditional', specifier: '@navhur/oxlint-rules/nested-ternary' }],
      rules: { 'nested-conditional/no-nested-ternary': ['error', ruleOptions] },
    })
  writeFileSync(join(cwd, '.oxlintrc.json'), config({}))
  execFileSync(process.execPath, [...command, 'across.svelte'], options)
  writeFileSync(join(cwd, '.oxlintrc.json'), config({ acrossFunctions: true }))
  assert.throws(
    () => execFileSync(process.execPath, [...command, 'across.svelte'], options),
    (error) =>
      error.status === 1 && /across\.svelte:1: Nested conditional expression/.test(error.stderr),
  )
}

const TEMPLATE_COMPLEXITY = './svelte-template-complexity'

// The template complexity check runs from the tarball as an import and as a command.
async function checkTemplateComplexity() {
  const handler = `(e) => { ${'if (e) {} '.repeat(7)} }`
  writeFileSync(join(cwd, 'Heavy.svelte'), `<i onclick={${handler}}></i>`)
  const require = createRequire(join(cwd, 'package.json'))
  const entry = require.resolve(`@navhur/oxlint-rules/${TEMPLATE_COMPLEXITY.slice(2)}`)
  const { checkSvelteTemplates } = await import(pathToFileURL(entry).href)
  const report = checkSvelteTemplates(['Heavy.svelte'], { cwd, oxlint, cognitive: 6 })
  assert.deepEqual([report.files, report.expressions, report.findings.length], [1, 1, 1])
  const command = join(installed, 'svelte-template-complexity.mjs')
  const args = [command, '--oxlint', oxlint, '--cognitive', '6']
  const reported = /Heavy\.svelte:1:13 Function `<anonymous>` has cognitive complexity 7,/
  for (const flags of [[], ['--preserve-symlinks-main']])
    assert.throws(
      () => execFileSync(process.execPath, [...flags, ...args, 'Heavy.svelte'], options),
      (error) => error.status === 1 && reported.test(error.stdout),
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

// npm renders the README away from the repo, so the changelog link must be absolute and
// pinned to the tag the complexity action installs, or readers land on the wrong release.
function checkPackedReadmeLinks() {
  const pins = join(import.meta.dirname, '../complexity/binaries.json')
  const { tag } = JSON.parse(readFileSync(pins, 'utf8')).binaries['pbp-complexity']
  const readme = readFileSync(join(cwd, installed, 'README.md'), 'utf8')
  const link = `](https://github.com/NavHur/actions/blob/${tag}/crates/pbp-complexity/CHANGELOG.md)`
  assert.ok(readme.includes(link), `packed README must link the ${tag} changelog`)
}

try {
  const store = installPackedRules()
  checkPackedReadmeLinks()
  lintPackagedRules()
  lintEachExport()
  checkCompanionCli()
  await checkTemplateComplexity()
  checkInstalledFixtures()
  installVitePlus(store)
  lintWebPreset()
  typecheckWebPreset()
  console.log('packed oxlint rules consumer checks passed')
} finally {
  rmSync(scratch, { recursive: true, force: true })
}
