#include <stdlib.h>
#include <stdio.h>
int main(int argc,char**argv){ char*b=malloc(8); for(int i=0;i<8+argc;i++) b[i]=(char)(i+argc); printf("%d\n",b[0]); free(b); return 0; }
