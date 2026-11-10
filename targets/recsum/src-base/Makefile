# recsum build. Release uses hardening-on defaults; the pvt sanitized profile overrides CC/CFLAGS/LDFLAGS.
CC      ?= cc
CFLAGS  ?= -O2 -g -fstack-protector-strong
LDFLAGS ?=

recsum: recsum.c
	$(CC) $(CFLAGS) $(LDFLAGS) -o recsum recsum.c

clean:
	rm -f recsum

.PHONY: clean
