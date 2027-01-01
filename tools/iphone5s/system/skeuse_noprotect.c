/* SPDX-License-Identifier: GPL-2.0-or-later
 * The iOS 6 data partition is not formatted for file encryption, but the device tree says the phone supports it. Setting a
 * file's protection class then fails with ENOTSUP and the caller gives up, for example leaving app snapshots empty.
 * Report success for exactly that failure: the file is simply stored without its own protection class. */
#include <stdarg.h>
#include <errno.h>
#include <fcntl.h>
#define SETCLASS 64 /* F_SETPROTECTIONCLASS */
static int my_fcntl(int fd, int cmd, ...) {
    va_list v; va_start(v, cmd); void *a = va_arg(v, void *); va_end(v);
    int e = errno, r = fcntl(fd, cmd, a);
    if (r == -1 && cmd == SETCLASS && errno == ENOTSUP) { errno = e; return 0; }
    return r;
}
__attribute__((used)) static const struct { const void *r, *o; } ip[]
    __attribute__((section("__DATA,__interpose"))) = { { (const void *)my_fcntl, (const void *)fcntl } };
