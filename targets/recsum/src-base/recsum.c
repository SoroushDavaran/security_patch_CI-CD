/*
 * recsum - a tiny record summarizer.
 *
 * Reads records, one per line, in the form:  name,city,score
 * from stdin (or from a file given as the first argument). For each record it
 * prints "<name> from <city>: <score>" and at EOF prints "total: <sum of scores>".
 *
 * Lines longer than MAX_LINE, blank lines, and lines without two commas are
 * reported as malformed (the whole run then exits non-zero).
 *
 * NOTE: this is a deliberately vulnerable teaching target. The base version
 * copies the parsed name and city into fixed 32-byte stack buffers with an
 * unbounded character-copy loop, which overflows for longer fields
 * (stack-buffer-overflow).
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define MAX_LINE 8192
#define FIELD_CAP 32

/* Copy a NUL-terminated string into dst. BUG: no bound check -> overflows dst
 * for sources of FIELD_CAP bytes or more. noinline keeps the crash frame stable. */
static __attribute__((noinline)) void copy_field(char *dst, const char *src) {
    size_t i = 0;
    do {
        dst[i] = src[i];
    } while (src[i++] != '\0');
}

/* Copy a record's fields into fixed stack buffers and print it. */
static void emit(const char *name_field, const char *city_field, long score, long *total) {
    char name[FIELD_CAP];
    char city[FIELD_CAP];
    copy_field(name, name_field);   /* BUG: unbounded -> overflow if name_field >= 32 */
    copy_field(city, city_field);   /* BUG: unbounded -> overflow if city_field >= 32 */
    printf("%s from %s: %ld\n", name, city, score);
    *total += score;
}

/* Split "name,city,score" in place. Returns 0 on success, -1 if malformed. */
static int parse_line(char *line, char **name, char **city, long *score) {
    char *c1 = strchr(line, ',');
    if (!c1) return -1;
    char *c2 = strchr(c1 + 1, ',');
    if (!c2) return -1;
    *c1 = '\0';
    *c2 = '\0';
    *name = line;
    *city = c1 + 1;
    char *end = NULL;
    *score = strtol(c2 + 1, &end, 10);
    if (end == c2 + 1) return -1;   /* no digits */
    return 0;
}

int main(int argc, char **argv) {
    FILE *in = stdin;
    if (argc > 1) {
        in = fopen(argv[1], "r");
        if (!in) { fprintf(stderr, "recsum: cannot open %s\n", argv[1]); return 2; }
    }

    char line[MAX_LINE];
    long total = 0;
    int nrec = 0;

    while (fgets(line, sizeof(line), in)) {
        size_t n = strlen(line);
        if (n && line[n - 1] == '\n') line[--n] = '\0';
        if (n == 0) continue;               /* skip blank lines */

        char *name, *city; long score;
        if (parse_line(line, &name, &city, &score) != 0) {
            fprintf(stderr, "recsum: malformed record: %s\n", line);
            if (in != stdin) fclose(in);
            return 1;
        }
        emit(name, city, score, &total);
        nrec++;
    }

    printf("total: %ld\n", total);
    if (in != stdin) fclose(in);
    (void)nrec;
    return 0;
}
