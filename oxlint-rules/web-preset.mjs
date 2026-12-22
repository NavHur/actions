// The lint settings NavHur's Vite+ web repositories share: a lint block takes them with
// `extends: [webPreset]`, and its own entry for a rule replaces the preset's, options included.
const webPreset = {
  // Without this list, `extends` adds Oxlint's default plugins back to a repo that narrows its own.
  plugins: ['typescript'],
  jsPlugins: [
    { name: 'pbp', specifier: '@navhur/oxlint-rules/cognitive-complexity' },
    { name: 'props', specifier: '@navhur/oxlint-rules/max-props' },
    { name: 'nested-conditional', specifier: '@navhur/oxlint-rules/nested-ternary' },
    { name: 'vite-plus', specifier: 'vite-plus/oxlint-plugin' },
  ],
  rules: {
    complexity: ['error', { max: 18, variant: 'classic' }],
    'pbp/cognitive-complexity': ['error', { max: 6 }],
    'props/max-props': ['error', { max: 8 }],
    'nested-conditional/no-nested-ternary': ['error', { acrossFunctions: true }],
    'vite-plus/prefer-vite-plus-imports': 'error',
  },
}

export default webPreset

// Apart from the preset, so that a repo can leave them out of a lint run without type information.
export const typeAwareRules = {
  'typescript/await-thenable': 'error',
  'typescript/no-base-to-string': 'error',
  'typescript/no-floating-promises': 'error',
  'typescript/no-for-in-array': 'error',
  'typescript/no-misused-promises': 'error',
  'typescript/no-unnecessary-type-assertion': 'error',
  'typescript/only-throw-error': 'error',
  'typescript/require-await': 'error',
  'typescript/restrict-template-expressions': 'error',
  'typescript/switch-exhaustiveness-check': 'error',
}
