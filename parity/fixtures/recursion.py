def direct(n):
    if n > 0:
        return direct(n - 1)
    return 0


def shadowed(shadowed):
    return shadowed()


class Walker:
    @staticmethod
    def owner(n):
        return Walker.owner(n - 1) if n > 0 else 0

    def walk(self, n):
        return self.walk(n - 1) if n > 0 else 0

    def other(self, walker):
        return walker.other(self)
