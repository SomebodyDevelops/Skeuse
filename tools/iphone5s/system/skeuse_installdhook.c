/* AppSync Unified in installd on the iPhone 5s.
 * Skeuse's skeuse_veteris.c overwrites the hooked function's first bytes. The function (MISValidateSignatureAndCopyInfo) is in the
 * shared cache, and the 5s kernel refuses to make cache code writable (vm_protect returns 2), so the hook never applied.
 * This library is inserted into installd before libSkeuSECompat. It loads Substrate, sends MSHookFunction here, and hooks by
 * replacing installd's own import pointers to the function. Then it loads AppSync's tweak. */
#include <dlfcn.h>
#include <mach-o/dyld.h>
#include <mach-o/loader.h>
#include <mach-o/nlist.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <mach/mach.h>
extern void sys_icache_invalidate(void *, size_t);

static void hook(void *target, void *repl, void **old) {
    const struct mach_header *h = _dyld_get_image_header(0);
    uint32_t slide = (uint32_t)_dyld_get_image_vmaddr_slide(0), linkedit = 0;
    const struct symtab_command *st = 0; const struct dysymtab_command *ds = 0;
    const struct load_command *lc = (const void *)(h + 1);
    int n = 0;
    if (old) *old = target;
    for (uint32_t i = 0; i < h->ncmds; i++, lc = (const void *)((const char *)lc + lc->cmdsize)) {
        if (lc->cmd == LC_SYMTAB) st = (const void *)lc;
        if (lc->cmd == LC_DYSYMTAB) ds = (const void *)lc;
        const struct segment_command *g = (const void *)lc;
        if (lc->cmd == LC_SEGMENT && !strcmp(g->segname, "__LINKEDIT")) linkedit = g->vmaddr + slide - g->fileoff;
    }
    if (!st || !ds || !linkedit) return;
    const struct nlist *sym = (const void *)(uintptr_t)(linkedit + st->symoff);
    const char *str = (const void *)(uintptr_t)(linkedit + st->stroff);
    const uint32_t *ind = (const void *)(uintptr_t)(linkedit + ds->indirectsymoff);
    lc = (const void *)(h + 1);
    for (uint32_t i = 0; i < h->ncmds; i++, lc = (const void *)((const char *)lc + lc->cmdsize)) {
        if (lc->cmd != LC_SEGMENT) continue;
        const struct segment_command *g = (const void *)lc;
        const struct section *s = (const void *)(g + 1);
        for (uint32_t j = 0; j < g->nsects; j++, s++) {
            uint32_t t = s->flags & SECTION_TYPE;
            if (t != S_LAZY_SYMBOL_POINTERS && t != S_NON_LAZY_SYMBOL_POINTERS) continue;
            void **p = (void **)(uintptr_t)(s->addr + slide);
            for (uint32_t k = 0; k < s->size / 4; k++) {
                uint32_t x = ind[s->reserved1 + k];
                if (x & (INDIRECT_SYMBOL_LOCAL | INDIRECT_SYMBOL_ABS)) continue;
                const char *nm = str + sym[x].n_un.n_strx;
                void *a = *nm == '_' ? dlsym(RTLD_DEFAULT, nm + 1) : 0;
                if (a && ((uintptr_t)a & ~1u) == ((uintptr_t)target & ~1u)) { p[k] = repl; n++; }
            }
        }
    }
    fprintf(stderr, "skeuse_installdhook: %d import(s) redirected\n", n);
}

__attribute__((constructor)) static void start(void) {
    const char *p = getprogname();
    if (!p || strcmp(p, "installd")) return;
    if (!dlopen("/Library/Frameworks/CydiaSubstrate.framework/CydiaSubstrate", RTLD_NOW | RTLD_GLOBAL)) return;
    uintptr_t m = (uintptr_t)dlsym(RTLD_DEFAULT, "MSHookFunction");
    if (!m || m & 2) return;
    uint32_t *f = (uint32_t *)(m & ~1u);
    /* Only the page of the function: a wider range can reach Substrate's __DATA, which may not become executable. The last vm_protect
     * then fails, the code stays not executable, and installd crashes unless the load address happens to be a multiple of 16 KB. */
    vm_address_t pg = (vm_address_t)f & ~0xfffu; vm_size_t len = (((vm_address_t)f + 8 + 0xfffu) & ~0xfffu) - pg;
    if (vm_protect(mach_task_self(), pg, len, 0, VM_PROT_READ | VM_PROT_WRITE | VM_PROT_COPY)) return;
    f[0] = m & 1 ? 0xf000f8df : 0xe51ff004;  /* ldr pc, <next word> */
    f[1] = (uint32_t)(uintptr_t)hook;
    vm_protect(mach_task_self(), pg, len, 0, VM_PROT_READ | VM_PROT_EXECUTE);
    sys_icache_invalidate(f, 8);
    /* Substrate's loader loads every tweak that matches installd, AppSync among them. */
    dlopen("/Library/MobileSubstrate/MobileSubstrate.dylib", RTLD_NOW | RTLD_GLOBAL);
    dlopen("/Library/MobileSubstrate/DynamicLibraries/AppSyncUnified-installd.dylib", RTLD_NOW | RTLD_GLOBAL);
}
