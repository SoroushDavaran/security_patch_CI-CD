#include <stdlib.h>
#include <string.h>
static __attribute__((noinline)) void store(char*dst,const char*src,unsigned n){ memcpy(dst,src,n); }
int main(void){ char buf[8]; store(buf,"AAAAAAAAAAAAAAAA",16); return buf[0]; }
