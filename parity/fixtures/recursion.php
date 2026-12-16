<?php
function direct($n) {
    if ($n > 0) return direct($n - 1);
    return 0;
}
class Walker {
    public static function owner($n) { return $n > 0 ? Walker::owner($n - 1) : 0; }
    public function walk($n) { return $n > 0 ? $this->walk($n - 1) : 0; }
    public function other($walker) { return $walker->other($this); }
}
