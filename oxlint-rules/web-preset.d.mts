import type { OxlintConfig } from 'vite-plus/lint'

declare const webPreset: OxlintConfig
export default webPreset

export declare const reactPreset: OxlintConfig
export declare const testPreset: OxlintConfig
export declare const sveltePreset: OxlintConfig
export declare const typeAwareRules: NonNullable<OxlintConfig['rules']>
