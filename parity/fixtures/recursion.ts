export function direct(n: number): number {
  if (n > 0) return direct(n - 1);
  return 0;
}
export function shadowed(shadowed: () => number): number {
  return shadowed();
}
export class Walker {
  static owner(n: number): number {
    return n > 0 ? Walker.owner(n - 1) : 0;
  }
  walk(n: number): number {
    return n > 0 ? this.walk(n - 1) : 0;
  }
  other(walker: Walker): number {
    return walker.other(this);
  }
}
