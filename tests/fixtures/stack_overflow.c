#include <string.h>
static __attribute__((noinline)) void cp(char*d,const char*s){ while((*d++=*s++)); }
int main(void){ char buf[8]; cp(buf,"AAAAAAAAAAAAAAAAAAAA"); return buf[0]; }
