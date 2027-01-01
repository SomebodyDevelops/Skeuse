/* Finder and iTunes services (app list, sync) on the iOS 10 kernel.
 * lockbot starts lockdownd's services. It becomes the service's user with setregid(g, g) and setreuid(u, u), starts the program,
 * and goes back to root the same way. On iOS 10 those calls also replace the saved IDs, so it could never go back
 * ("switch_user: Could not reset setreuid to 0: Operation not permitted") and only the first service it started worked.
 * Here the saved IDs stay root's while it is another user. The started program can't get root back: exec copies the effective IDs
 * over the saved ones. Inserted into lockbot only. */
#include <errno.h>
#include <unistd.h>

static int w_setregid(gid_t r, gid_t e) {
    if (r != e || r == (gid_t)-1) return setregid(r, e);
    if (r == 0) return setregid(0, 0);
    return setregid(r, 0) == 0 ? setegid(e) : -1;           /* saved ID 0, then effective ID e */
}
static int w_setreuid(uid_t r, uid_t e) {
    if (r != e || r == (uid_t)-1) return setreuid(r, e);
    if (r != 0) return setreuid(r, 0) == 0 ? seteuid(e) : -1;
    /* back to root: lockbot has already tried the group, which only works fully once the user is root again */
    if (setreuid(0, 0) != 0) return -1;
    return setregid(0, 0);
}
__attribute__((used, section("__DATA,__interpose"))) static const struct { const void *new_, *old; } tab[] = {
    {(const void *)w_setregid, (const void *)setregid}, {(const void *)w_setreuid, (const void *)setreuid}};
