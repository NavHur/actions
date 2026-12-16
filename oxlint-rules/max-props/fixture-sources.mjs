// Builders the fixture tables share. Boundary forms take n, the prop count, and render it.

export const names = (n, prefix = 'p') =>
  Array.from({ length: n }, (_, index) => `${prefix}${index + 1}`)
export const members = (list) => list.map((name) => `${name}: string`).join('; ')
export const split = (n) => [names(4, 'base'), names(n - 4)]
export const svelte = (script) => `<script lang="ts">\n${script}\n</script>\n\n<p>component</p>\n`
export const astro = (frontmatter) => `---\n${frontmatter}\n---\n\n<p>component</p>\n`
export const IMPORT_REACT = `import React, { forwardRef, memo, type ComponentProps, type FC } from 'react'`

// Generated tables: each value's source (a value may be { source }), or with the reports every entry gets.
export const sourcesOf = (table) =>
  Object.fromEntries(Object.entries(table).map(([file, value]) => [file, value.source ?? value]))
export const reporting = (table, ...reports) =>
  Object.fromEntries(Object.entries(sourcesOf(table)).map(([file, value]) => [file, [value, ...reports]]))
