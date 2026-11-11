#include <stdlib.h>
#include <stdio.h>
int main(int argc,char**argv){ char*p=malloc(argc+8); p[0]=(char)argc; free(p); free(p); printf("%p\n",(void*)p); return 0; }
