fn pick(a: i32, b: bool, c: bool) -> i32 {
    if a > 1 && b && c {
        for x in [1, 2] {
            if x > 1 || b {
                return x;
            }
        }
    } else if a < 0 {
        return if b { 2 } else { 3 };
    } else {
        let Some(_) = a.checked_add(1) else {
            return 0;
        };
    }
    1
}
fn a1(a: i32, b: bool, c: bool) -> i32 { if a > 1 && b && c { return 1; } 0 }
fn a8(a: i32, b: bool) -> bool { a > 1 && b || !b && a < 3 }
fn a9(a: i32) -> i32 { let f = |x: i32| if x > 0 { 1 } else { 0 }; f(a) }
fn a10(a: i32) -> i32 { match a { 1 => 1, n if n < 0 => 2, _ => 0 } }
fn a11(a: i32) -> i32 {
    'outer: for x in [1] {
        for y in [2] {
            if x > 0 { continue 'outer; }
            if y > 0 { break 'outer; }
        }
    }
    a
}
fn a12(a: Option<i32>, b: Option<i32>) -> Option<i32> { Some(a? + b?) }
fn a13(n: u64) -> u64 { if n <= 1 { 1 } else { n * a13(n - 1) } }
fn a14(mut a: i32) -> i32 { while a > 0 { a -= 1; } loop { a += 1; if a > 3 { break; } } a }
struct K;
impl K {
    fn m(&self, n: u32) -> u32 { if n > 0 { self.m(n - 1) } else { 0 } }
}
trait T {
    fn d(&self) -> u32 { Self::d(self) }
}
fn outer() -> bool { fn inner(x: bool) -> bool { x && true } inner(false) }
fn a15(v: &[i32]) { assert!(v.iter().all(|x| *x > 0 || *x < -5)); }
fn a16(x: u8) -> bool { matches!(x, 1 | 2) }
fn a17(mut v: Vec<i32>, o: Option<i32>) -> i32 {
    while let Some(x) = v.pop() {
        if let Some(y) = o && y > x { return y; }
    }
    0
}
