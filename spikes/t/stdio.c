/* Throwaway (Phase 2 prep): are libc's internal stdio calls visible to an LD_PRELOAD interposer? */
#include <stdio.h>
int main(int argc, char **argv)
{
    FILE *f = fopen(argc > 1 ? argv[1] : "/bo/st", "w");
    if (!f) { perror("fopen"); return 1; }
    fprintf(f, "hello via stdio\n");
    fflush(f);
    fclose(f);
    printf("OUT via printf\n");
    fflush(stdout);
    return 0;
}
