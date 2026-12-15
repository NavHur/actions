// Fixtures mark each line a rule must report with `// bad <rule>` and each line no rule may report with `// ok`.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

import { fixturesDirectory } from './fixture-runner.mjs'

const MARKER = /(?:\/\/|\/\*) (bad ([a-z-]+)|ok)\b/

// The `// bad <rule>` and `// ok` markers, by line, as the fixture declares them.
export function expectedFindings(fixtureName) {
  const lines = readFileSync(join(fixturesDirectory, fixtureName), 'utf8').split('\n')
  const bad = new Map()
  const ok = new Set()
  lines.forEach((line, index) => {
    const marker = MARKER.exec(line)
    if (!marker) return
    if (marker[1] === 'ok') ok.add(index + 1)
    else bad.set(index + 1, marker[2])
  })
  return { bad, ok }
}

// Every bad line is reported by its rule, and every report is on a bad line.
export function assertMarkedFindings(fixtureName, plugin, diagnostics) {
  const { bad, ok } = expectedFindings(fixtureName)
  assert.ok(bad.size > 0 && ok.size > 0, `${fixtureName} declares both markers`)
  const code = new RegExp(`^${plugin}\\(([a-z-]+)\\)$`)
  const reported = diagnostics.map((diagnostic) => {
    const rule = code.exec(diagnostic.code)?.[1]
    assert.ok(rule && diagnostic.line, `unexpected diagnostic: ${JSON.stringify(diagnostic)}`)
    return [diagnostic.line, rule]
  })
  const output = JSON.stringify(diagnostics, null, 1)
  for (const [line, rule] of bad)
    assert.ok(
      reported.some(([reportedLine, reportedRule]) => reportedLine === line && reportedRule === rule),
      `line ${line} should be reported by ${rule}\n${output}`,
    )
  for (const [line, rule] of reported) {
    assert.ok(!ok.has(line), `line ${line} is marked ok but ${rule} reported it\n${output}`)
    assert.ok(bad.has(line), `line ${line} reported by ${rule} without a marker\n${output}`)
  }
}
