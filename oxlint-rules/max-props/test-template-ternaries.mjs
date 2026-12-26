// The companion's nested template conditional check, run as a command on Svelte and Astro files.
import assert from 'node:assert/strict'
import { execFileSync, spawnSync } from 'node:child_process'
import { copyFileSync, mkdirSync, mkdtempSync, realpathSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = fileURLToPath(new URL('.', import.meta.url))
// Oxlint shortens only paths under its real working directory, and macOS links its temporary directory.
const scratch = realpathSync(mkdtempSync(join(tmpdir(), 'template-ternaries-')))

function checkClientScriptTernaries() {
  const file = join(scratch, 'client.astro')
  const command = [
    join(here, 'template-ternaries.mjs'),
    '--oxlint',
    join(here, 'node_modules/.bin/oxlint'),
    file,
  ]
  const options = { cwd: here, encoding: 'utf8', stdio: 'pipe' }
  writeFileSync(file, '<script>const x = a ? fn(b ? 1 : 2) : 3</script>\n')
  assert.equal(execFileSync(process.execPath, command, options), '')
  writeFileSync(file, '<script define:vars={{ x: a ? b ? 1 : 2 : 3 }}>const y = 1</script>\n')
  assert.throws(
    () => execFileSync(process.execPath, command, options),
    (error) => error.status === 1 && error.stderr.includes(`${file}:1:`),
  )
}

// Oxlint supports Node 20, which has no Map.groupBy.
function checkWithoutMapGroupBy() {
  const file = join(scratch, 'plain.svelte')
  writeFileSync(file, '<p>hello</p>\n')
  const command = [
    '--import',
    'data:text/javascript,delete Map.groupBy',
    join(here, 'template-ternaries.mjs'),
    '--oxlint',
    join(here, 'node_modules/.bin/oxlint'),
    file,
  ]
  assert.equal(execFileSync(process.execPath, command, { cwd: here, encoding: 'utf8', stdio: 'pipe' }), '')
}

function checkTemplateTernaries(extension) {
  const bad = join(scratch, `nested.${extension}`)
  const ok = join(scratch, `independent.${extension}`)
  writeFileSync(
    bad,
    [
      '<p>{a ? b ? 1 : 2 : 3}</p>',
      '<p>{(a ? 1 : 2) ? 3 : 4}</p>',
      '<p>{a ? fn(b ? 1 : 2) : 3}</p>',
      '<p>{a ? () => b ? c ? 1 : 2 : 3 : 4}</p>',
    ].join('\n'),
  )
  const script =
    extension === 'svelte'
      ? '<script>let x = a ? b ? 1 : 2 : 3</script>\n'
      : '---\nlet x = a ? b ? 1 : 2 : 3\n---\n'
  writeFileSync(
    ok,
    script +
      [
        '<p>{a ? () => b ? 1 : 2 : 3}</p>',
        '<p>{fn(a ? 1 : 2, b ? 3 : 4)}</p>',
        '<p>literal a ? b ? c : d : e</p>',
      ].join('\n'),
  )
  const command = [
    join(here, 'template-ternaries.mjs'),
    '--oxlint',
    join(here, 'node_modules/.bin/oxlint'),
  ]
  const options = { cwd: here, encoding: 'utf8', stdio: 'pipe' }
  assert.equal(execFileSync(process.execPath, [...command, ok], options), '')
  assert.throws(
    () => execFileSync(process.execPath, [...command, bad], options),
    (error) => {
      assert.equal(error.status, 1)
      const locations = error.stderr
        .trim()
        .split('\n')
        .map((line) => line.split(':').slice(0, 2).join(':'))
      assert.deepEqual(
        locations,
        [1, 2, 3, 4].map((line) => `${bad}:${line}`),
      )
      return true
    },
  )
}

copyFileSync(join(here, '../nested-ternary.mjs'), join(scratch, 'nested-ternary-copy.mjs'))

const NESTED_MESSAGE = 'Nested conditional expression; use if/else or a named helper.'

function checkScriptOverride(oxlint, config, scope, extension, files, expected) {
  const script = extension === 'svelte' ? '<script>debugger</script>' : '---\ndebugger\n---'
  for (const path of files) writeFileSync(path, script)
  writeFileSync(config, JSON.stringify({
    rules: { 'no-debugger': 'off' },
    overrides: [{ ...scope, rules: { 'no-debugger': 'error' } }],
  }))
  const lint = spawnSync(oxlint, ['-c', config, '-f', 'json', ...files], { encoding: 'utf8', cwd: scratch })
  assert.equal(lint.status, 1, lint.stderr)
  const { diagnostics } = JSON.parse(lint.stdout)
  const matches = diagnostics.filter((d) => d.code.includes('no-debugger'))
  assert.deepEqual(matches.map((d) => join(scratch, d.filename)).sort(), [...expected].sort())
}

// The companion applies the rule's acrossFunctions to the files Oxlint applies the override to.
function checkOverrideMatches({ oxlint, config, extension }, { jsPlugins, rules }, scope, files, expected) {
  checkScriptOverride(oxlint, config, scope, extension, files, expected)
  for (const path of files) writeFileSync(path, '<p>{a ? () => (b ? 1 : 2) : 3}</p>')
  writeFileSync(config, JSON.stringify({ jsPlugins, overrides: [{ ...scope, rules }] }))
  const companion = join(here, 'template-ternaries.mjs')
  const args = [companion, '--oxlint', oxlint, '--native-config', config, ...files]
  const result = spawnSync(process.execPath, args, { cwd: here, encoding: 'utf8' })
  assert.deepEqual(
    result.stderr.trim().split('\n'),
    expected.map((path) => `${path}:1: ${NESTED_MESSAGE}`),
    JSON.stringify(scope),
  )
  assert.equal(result.status, 1)
}

// The companion takes acrossFunctions from the nested-ternary rule in the project's oxlint config.
function checkOverrideGlobs(run, rule) {
  const { extension } = run
  for (const dir of ['group', '(group)', 'App', '(foo|bar)', 'bar)']) mkdirSync(join(scratch, dir), { recursive: true })
  for (const [glob, excluded, included] of [
    ['**/[[]id[]]', 'id', '[id]'],
    ['**/App[]a]', 'Appb', 'App]'],
    ['**/App[]a]', 'Appb', 'Appa'],
    ['**/App[^]]', 'App]', 'Appa'],
    ['App?', 'Appé', 'Appb'],
    ['App??', 'Appb', 'Appé'],
    ['App[!a]', 'Appé', 'Appb'],
    ['App[.-9]', 'App!', 'App1'],
    ['**/App[!a]', 'Appa', 'Appb'],
    ['**/App[!a]B', 'AppaB', 'App/B'],
    ['**/App[!a]B', 'AppaB', 'AppbB'],
    ['(foo|bar)/*', 'bar)/App', '(foo|bar)/App'],
    ['(group)/*', 'group/App', '(group)/App'],
    ['./App', 'group/App', 'App'],
    ['{**/App,Card}', 'group/Card', 'group/App'],
  ]) {
    const outside = join(scratch, `${excluded}.${extension}`)
    const inside = join(scratch, `${included}.${extension}`)
    const files = [outside, inside]
    checkOverrideMatches(run, rule, { files: [`${glob}.${extension}`] }, files, [inside])
  }
}

// Without --native-config, a nested .oxlintrc.json governs the files under it, as in oxlint.
function checkNestedConfig(extension, oxlint, jsPlugins, rules, configName = '.oxlintrc.json') {
  const project = join(scratch, `project-${extension}-${configName}`)
  mkdirSync(join(project, 'src'), { recursive: true })
  mkdirSync(join(project, 'lib'), { recursive: true })
  symlinkSync(join(here, 'node_modules'), join(project, 'node_modules'))
  writeFileSync(join(project, '.oxlintrc.json'), '{}')
  const body = JSON.stringify({ jsPlugins, rules })
  writeFileSync(join(project, 'src', configName), configName.endsWith('.ts') ? `export default ${body}` : body)
  const nested = join(project, 'src', `App.${extension}`)
  const plain = join(project, 'lib', `App.${extension}`)
  for (const path of [nested, plain]) writeFileSync(path, '<p>{a ? () => (b ? 1 : 2) : 3}</p>')
  const command = [join(here, 'template-ternaries.mjs'), '--oxlint', oxlint, plain, nested]
  assert.throws(
    () => execFileSync(process.execPath, command, { cwd: project, encoding: 'utf8', stdio: 'pipe' }),
    (error) => {
      assert.equal(error.status, 1)
      assert.equal(error.stderr.trim(), `${nested}:1: ${NESTED_MESSAGE}`)
      return true
    },
  )
}

// An override skips the files its excludeFiles names, as in oxlint.
function checkExcludeFiles(run, rule) {
  const { extension } = run
  const excluded = join(scratch, `left-out.${extension}`)
  const included = join(scratch, `kept.${extension}`)
  const scope = { files: [`*.${extension}`], excludeFiles: [`left-out.${extension}`] }
  checkOverrideMatches(run, rule, scope, [excluded, included], [included])
}

// A leading `!` inverts an override's files and excludeFiles globs, as in oxlint.
function checkNegatedGlobs(run, rule) {
  const { extension } = run
  mkdirSync(join(scratch, 'negated'), { recursive: true })
  const excluded = join(scratch, `negated-out.${extension}`)
  const included = join(scratch, 'negated', `in.${extension}`)
  const everywhere = `**/*.${extension}`
  for (const scope of [
    { files: [`!**/negated-out.${extension}`] },
    { files: ['!!negated/**'] },
    { files: [`./!negated-out.${extension}`] },
    { files: [everywhere], excludeFiles: ['!negated/**'] },
    { files: [everywhere], excludeFiles: [`!!**/negated-out.${extension}`] },
  ]) {
    checkOverrideMatches(run, rule, scope, [excluded, included], [included])
  }
}

// Oxlint never matches a file outside the config's directory by a path relative to that directory.
function checkFileOutsideConfig({ oxlint, extension }, rule) {
  const project = join(scratch, `outside-${extension}`)
  mkdirSync(join(project, 'config'), { recursive: true })
  const config = join(project, 'config', 'oxlint.json')
  const outside = join(project, `App.${extension}`)
  const inside = join(project, 'config', `App.${extension}`)
  const files = [outside, inside]
  for (const [globs, reported] of [
    [[`../*.${extension}`, `./App.${extension}`], [inside]],
    [[`**/App.${extension}`], files],
  ]) {
    checkOverrideMatches({ oxlint, config, extension }, rule, { files: globs }, files, reported)
  }
}

// A project whose path has a .git or .jj directory in it keeps its options.
function checkVcsAncestors({ oxlint, extension }, { jsPlugins, rules }) {
  for (const vcs of ['.git', '.jj']) {
    const project = join(scratch, `vcs-${extension}`, vcs, 'worktrees', 'app')
    mkdirSync(project, { recursive: true })
    symlinkSync(join(here, 'node_modules'), join(project, 'node_modules'))
    writeFileSync(join(project, '.oxlintrc.json'), JSON.stringify({ jsPlugins, rules }))
    const file = join(project, `App.${extension}`)
    writeFileSync(file, '<p>{a ? () => (b ? 1 : 2) : 3}</p>')
    const args = [join(here, 'template-ternaries.mjs'), '--oxlint', oxlint, file]
    const result = spawnSync(process.execPath, args, { cwd: project, encoding: 'utf8' })
    assert.equal(result.stderr.trim(), `${file}:1: ${NESTED_MESSAGE}`, vcs)
    assert.equal(result.status, 1)
  }
}

// Oxlint's own no-nested-ternary rules have no acrossFunctions, so they leave the default.
function checkBuiltInRules({ config, command, options }) {
  for (const name of ['no-nested-ternary', 'unicorn/no-nested-ternary']) {
    writeFileSync(config, JSON.stringify({ plugins: ['unicorn'], rules: { [name]: 'error' } }))
    assert.equal(execFileSync(process.execPath, command, options), '', name)
  }
}

// Oxlint lints no *.min.* file, so a run of only those has no options to read and keeps the default.
function checkSkippedStub(extension, { config, command, options }, body) {
  const minified = join(scratch, `App.min.${extension}`)
  writeFileSync(minified, '<p>{a ? () => (b ? 1 : 2) : 3}</p>')
  writeFileSync(config, JSON.stringify(body))
  const args = [...command.slice(0, -1), minified]
  assert.equal(execFileSync(process.execPath, args, options), '')
}

// One of several plugins that carry the rule is enough to set the option.
function checkSeveralNamespaces(file, { config, command, options }, rule) {
  const plain = rule({}, 'plain')
  const across = rule({ acrossFunctions: true }, '@scope/across')
  writeFileSync(config, JSON.stringify({
    // Oxlint registers a plugin file under one name only.
    jsPlugins: [
      ...plain.jsPlugins,
      { name: '@scope/across', specifier: join(scratch, 'nested-ternary-copy.mjs') },
    ],
    rules: { ...plain.rules, ...across.rules },
  }))
  const result = spawnSync(process.execPath, command, options)
  assert.equal(result.stderr.trim(), [1, 2].map((line) => `${file}:${line}: ${NESTED_MESSAGE}`).join('\n'))
}

function checkFileArguments() {
  const directory = join(scratch, 'components')
  mkdirSync(directory)
  const link = join(scratch, 'linked-components')
  symlinkSync(directory, link)
  const script = join(here, 'template-ternaries.mjs')
  const run = (args, cwd = here) =>
    spawnSync(process.execPath, [script, ...args], { cwd, encoding: 'utf8' })
  for (const path of [directory, link]) {
    for (const flags of [[], ['--native-lint']]) {
      const result = run([...flags, path])
      assert.equal(result.status, 1)
      assert.ok(result.stderr.includes(`${path} is a directory; pass files`), result.stderr)
    }
  }
  checkMissingArgument(run)
  checkGitFilesArguments(run)
  checkNothingListed(run)
  checkOtherFile(run)
}

// Git lists the current directory only, so elsewhere in the repository there may be nothing to check.
function checkNothingListed(run) {
  const empty = join(scratch, 'repository', 'empty')
  mkdirSync(empty)
  // An eligible sibling, so a listing that widens to the repository root finds a file.
  writeFileSync(join(scratch, 'repository', 'src', 'Other.svelte'), '<p>hello</p>\n')
  for (const flags of [['--git-files'], ['--git-files', '--native-lint']]) {
    const result = run(flags, empty)
    assert.equal(result.status, 1)
    assert.ok(result.stderr.includes(`no .svelte or .astro files in ${empty}`), result.stderr)
  }
}

// Only the native lint can check a file without a template.
function checkOtherFile(run) {
  const file = join(scratch, 'Nested.tsx')
  writeFileSync(file, 'export const Nested = () => <p>{a ? (b ? 1 : 2) : 3}</p>\n')
  const config = join(scratch, 'other-file.json')
  writeFileSync(config, JSON.stringify({ rules: { 'no-nested-ternary': 'error' } }))
  const alone = run([file])
  assert.equal(alone.status, 1)
  assert.ok(alone.stderr.includes(`${file} is not a .svelte or .astro file`), alone.stderr)
  const native = run(['--native-lint', '--native-config', config, file])
  assert.equal(native.status, 1)
  assert.match(native.stderr, /Nested\.tsx:1: error: Do not nest ternary/)
}

function checkMissingArgument(run) {
  for (const flags of [[], ['--git-files']]) {
    for (const name of ['no-such-directory', 'no-such-file.txt']) {
      const missing = run([...flags, join(scratch, name)])
      assert.equal(missing.status, 1)
      assert.ok(missing.stderr.includes('ENOENT') && missing.stderr.includes(name), missing.stderr)
    }
  }
}

function checkGitFilesArguments(run) {
  const repository = join(scratch, 'repository')
  for (const name of ['src', 'generated', 'named.svelte'])
    mkdirSync(join(repository, name), { recursive: true })
  execFileSync('git', ['init', '--quiet'], { cwd: repository })
  // The parsers and oxlint resolve from the directory the command runs in.
  symlinkSync(join(here, 'node_modules'), join(repository, 'node_modules'))
  writeFileSync(join(repository, '.gitignore'), 'generated/\nnode_modules\n')
  writeFileSync(join(repository, 'generated', 'a.svelte'), '<p>{a ? (b ? 1 : 2) : 3}</p>\n')
  for (const path of ['src', 'generated', 'named.svelte']) {
    const result = run(['--git-files', path], repository)
    assert.equal(result.status, 1)
    assert.ok(result.stderr.includes(`${path} is a directory; pass files`), result.stderr)
  }
  const explicit = run(['--git-files', 'generated/a.svelte'], repository)
  assert.equal(explicit.status, 1)
  assert.match(explicit.stderr, /a\.svelte:1: Nested conditional/)
}

function checkNoArguments() {
  for (const flags of [[], ['--native-lint']]) {
    const result = spawnSync(process.execPath, [join(here, 'template-ternaries.mjs'), ...flags], {
      cwd: here,
      encoding: 'utf8',
    })
    assert.equal(result.status, 1)
    assert.match(result.stderr, /no files to check; pass files, or --git-files/)
  }
}

function checkTemplateTernariesAcrossFunctions(extension) {
  mkdirSync(join(scratch, '.hidden'), { recursive: true })
  const file = join(scratch, '.hidden', `across.${extension}`)
  writeFileSync(
    file,
    [
      '<p>{a ? () => (b ? 1 : 2) : 3}</p>',
      '<p>{a ? items.map((item) => (item ? 1 : 2)) : 3}</p>',
      '<p>{items.map((item) => (item ? 1 : 2))}</p>',
    ].join('\n'),
  )
  const config = join(scratch, `across-${extension}.json`)
  const oxlint = join(here, 'node_modules/.bin/oxlint')
  const command = [
    join(here, 'template-ternaries.mjs'),
    '--oxlint',
    oxlint,
    '--native-config',
    config,
    file,
  ]
  const options = { cwd: here, encoding: 'utf8', stdio: 'pipe' }
  const rule = (ruleOptions, name = 'conditional', severity = 'error') => ({
    jsPlugins: [{ name, specifier: join(here, '../nested-ternary.mjs') }],
    rules: { [`${name}/no-nested-ternary`]: [severity, ruleOptions] },
  })
  for (const body of [
    {},
    rule({}),
    rule({ acrossFunctions: false }),
    rule({ acrossFunctions: true }, 'conditional', 'off'),
    {
      ...rule({ acrossFunctions: true }),
      overrides: [{
        files: [`.hidden/*.${extension}`],
        rules: rule({ acrossFunctions: true }, 'conditional', 'off').rules,
      }],
    },
  ]) {
    writeFileSync(config, JSON.stringify(body))
    assert.equal(execFileSync(process.execPath, command, options), '', JSON.stringify(body))
  }
  checkBuiltInRules({ config, command, options })
  checkSkippedStub(extension, { config, command, options }, rule({ acrossFunctions: true }))
  checkSeveralNamespaces(file, { config, command, options }, rule)
  const other = join(scratch, 'excluded.' + extension)
  writeFileSync(other, '<p>{a ? () => (b ? 1 : 2) : 3}</p>')
  const { jsPlugins, rules } = rule({ acrossFunctions: true })
  const run = { oxlint, config, extension }
  checkOverrideGlobs(run, { jsPlugins, rules })
  checkExcludeFiles(run, { jsPlugins, rules })
  checkNegatedGlobs(run, { jsPlugins, rules })
  checkFileOutsideConfig(run, { jsPlugins, rules })
  checkVcsAncestors(run, { jsPlugins, rules })
  checkNestedConfig(extension, oxlint, jsPlugins, rules)
  checkNestedConfig(extension, oxlint, jsPlugins, rules, '.oxlintrc.jsonc')
  checkNestedConfig(extension, oxlint, jsPlugins, rules, 'oxlint.config.ts')
  const scoped = {
    jsPlugins,
    overrides: [
      { files: ['**/*.{svelte,astro}'], rules },
      { files: ['excluded.*'], rules: rule({ acrossFunctions: false }).rules },
    ],
  }
  for (const body of [{ jsPlugins, rules }, rule({ acrossFunctions: true }, '@scope/conditional'), scoped]) {
    writeFileSync(config, JSON.stringify(body))
    const args = body === scoped ? [...command, other] : command
    assert.throws(
      () => execFileSync(process.execPath, args, options),
      (error) => {
        assert.equal(error.status, 1)
        assert.deepEqual(
          error.stderr.trim().split('\n'),
          [1, 2].map((line) => `${file}:${line}: ${NESTED_MESSAGE}`),
        )
        return true
      },
    )
  }
}

try {
  checkClientScriptTernaries()
  checkWithoutMapGroupBy()
  checkFileArguments()
  checkNoArguments()
  checkTemplateTernaries('svelte')
  checkTemplateTernaries('astro')
  checkTemplateTernariesAcrossFunctions('svelte')
  checkTemplateTernariesAcrossFunctions('astro')
  console.log('template ternary checks passed')
} finally {
  rmSync(scratch, { recursive: true, force: true })
}
