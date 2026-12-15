// The anti-slop Oxlint plugin, vendored from dmmulroy/anti-slop (MIT, see LICENSE and UPSTREAM.md).

import { noReflectApplyRule } from "./rules/no-reflect-apply.mjs";
import { noReflectGetRule } from "./rules/no-reflect-get.mjs";

/** Generic Oxlint rules that reject low-evidence and low-signal implementation patterns. */
const antiSlopPlugin = {
	meta: { name: "anti-slop" },
	rules: {
		"no-reflect-apply": noReflectApplyRule,
		"no-reflect-get": noReflectGetRule,
	},
};

export default antiSlopPlugin;
