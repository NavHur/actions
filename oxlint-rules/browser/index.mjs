// Rules for code that ships to a browser, where a bundler adds no polyfills.

import { noEs2023ArrayMethods } from './no-es2023-array-methods.mjs';
import { noSharedArrayMutation } from './no-shared-array-mutation.mjs';

export default {
  meta: { name: 'browser' },
  rules: {
    'no-es2023-array-methods': noEs2023ArrayMethods,
    'no-shared-array-mutation': noSharedArrayMutation,
  },
};
