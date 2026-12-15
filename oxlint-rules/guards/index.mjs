// Guards that send code to one shared helper instead of a hand-written copy.

import { noHandRolledSqlEscape } from './no-hand-rolled-sql-escape.mjs';
import { noHandWrittenFixture } from './no-hand-written-fixture.mjs';

export default {
  meta: { name: 'guards' },
  rules: {
    'no-hand-rolled-sql-escape': noHandRolledSqlEscape,
    'no-hand-written-fixture': noHandWrittenFixture,
  },
};
