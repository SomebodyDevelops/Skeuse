# Worker threads leak their stacks, and launchd events stop after some hours

**Seen as:** apps with a VoIP socket freeze and are killed (`0x8badf00d`) in `_spd_helper_send_sync`; `backboardd` could freeze the same way
(not confirmed). `spd` itself is not at fault.

## Cause

- iOS 10's kernel gives a dispatch worker `guard + 0x80000 + 0x3000 + pthread_t`. iOS 6's `_pthread_wqthread` assumes `0x80000`, so when a
  worker retires it frees from `base + 0x3000`. The guard page and 8 KB stay mapped: 12 KB for each retired worker, in every 32-bit process.
- Each leftover also splits the address space: the hole after it is 528 KB, too small for the next worker.
- Found in `UserEventAgent` after 12.8 hours: 8354 regions, largest gap 528 KB. All five root queues in use had work waiting and one request
  pending, and the kernel made no thread. 64 other 32-bit processes had no stuck queue at that time.
- `UserEventAgent` then collects no launchd events. A Darwin notification event (`com.apple.notifyd.matching`) did not arrive either. Its
  synchronous CommCenter calls never return, because the reply is handed over on a dispatch queue.
- `libsp` asks for `spd`'s connection through such an event and waits without a limit.
- Skeuse's kernel patch 19 (`PTHREAD_T_OFFSET`) covers `_bsdthread_create` only. The same kernel patch for workers would also apply to 64-bit
  iOS 10 programs, whose library expects the offset, so this is fixed in the 32-bit cache instead.

## Fix

`dyld_shared_cache_armv7s`, file offset `0x92ae6dc` (`_pthread_wqthread`, address `0x392ae6dc`): `4ff40023` -> `4ff40323`
(`mov.w r3, #0x80000` -> `#0x83000`). Free address and size are then exact. `port_rootfs_5s.py --built` applies it.

The page's hash in the cache signature is not updated. The worker patches from Skeuse already change this same page without that, and it loads.

## Test

`worker_stack_test` (three bursts of 10 workers), regions tagged as stacks: 22, 40, 58 without the fix; 4, 4, 4 with it (applied inside the test
program). After a boot with the patched cache: 4, 4, 4 without help from the program, 5 of 5
launchd notification events arrived, and every `spd` call answered within 0.04 s. Not yet checked: many hours of use.

`libsp` still has no time limit, so any other reason for `UserEventAgent` to stop would hang its callers again.
