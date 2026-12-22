import type { OxlintConfig } from 'vite-plus/lint'

declare const webPreset: OxlintConfig
export default webPreset

export declare const typeAwareRules: NonNullable<OxlintConfig['rules']>
