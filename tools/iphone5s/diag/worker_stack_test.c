/* SPDX-License-Identifier: GPL-2.0-or-later
 * Do retired dispatch workers give their stack back? Bursts of 10 workers, then idle until they retire (about 25 s).
 * With an argument: apply the fix inside this program only, first. armv7s, iOS 6.1.4. */
#include <mach/mach.h>
#include <stdio.h>
#include <dlfcn.h>
#include <unistd.h>
#define S(r,n,...) r(*n)(__VA_ARGS__)=dlsym((void*)-2,#n)
static int cnt(unsigned*kb,int show){vm_address_t ad=0;vm_size_t sz;int n=0;*kb=0;for(int g=0;g<20000;g++){struct vm_region_submap_short_info_64 b;mach_msg_type_number_t q=VM_REGION_SUBMAP_SHORT_INFO_COUNT_64;natural_t d=0;if(vm_region_recurse_64(mach_task_self(),&ad,&sz,&d,(void*)&b,&q))break;if(b.user_tag==30){n++;*kb+=sz>>10;if(show)printf("   %x size %x prot %d\n",ad,sz,b.protection);}if(ad+sz<ad)break;ad+=sz;}return n;}
static int thr(void){thread_act_array_t a;mach_msg_type_number_t m=0;task_threads(mach_task_self(),&a,&m);for(int i=0;i<m;i++)mach_port_deallocate(mach_task_self(),a[i]);return m;}
int main(int c,char**v){setvbuf(stdout,0,_IONBF,0);if(c>1){unsigned a=0x392ae6dc,pg=a&~0xfff;int r1=vm_protect(mach_task_self(),pg,0x1000,0,VM_PROT_READ|VM_PROT_WRITE|VM_PROT_COPY);if(r1){printf("protect %d\n",r1);return 1;}if(*(unsigned*)a!=0x2300f44f){printf("unexpected %x\n",*(unsigned*)a);return 1;}*(unsigned*)a=0x2303f44f;int r2=vm_protect(mach_task_self(),pg,0x1000,0,VM_PROT_READ|VM_PROT_EXECUTE);((void(*)(void*,unsigned))dlsym((void*)-2,"sys_icache_invalidate"))((void*)a,4);printf("patched in this program only (%d %d)\n",r1,r2);}S(void*,dispatch_queue_create,const char*,void*);S(void,dispatch_async,void*,void(^)(void));S(void,dispatch_release,void*);unsigned k;int n=cnt(&k,0);printf("start: threads %d stack regions %d (%u KB)\n",thr(),n,k);
 for(int r=0;r<3;r++){for(int i=0;i<10;i++){void*q=dispatch_queue_create("w",0);dispatch_async(q,^{usleep(200000);});dispatch_release(q);}usleep(120000);int busy=thr();for(int s=0;s<9;s++){sleep(1);if(thr()<=2)break;}usleep(300000);n=cnt(&k,0);printf("burst %d: %d threads busy, %d after idle, stack regions %d (%u KB)\n",r+1,busy,thr(),n,k);}
 return 0;}
