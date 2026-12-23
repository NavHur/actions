import { unwrap } from '../function-identity.mjs';

export function staticName(key, computed) {
  key = unwrap(key);
  if (!computed && key.type === 'Identifier') return key.name;
  if (key.type === 'TemplateLiteral' && key.expressions.length === 0) return key.quasis[0].value.cooked;
  return key.type === 'Literal' ? key.value : undefined;
}
