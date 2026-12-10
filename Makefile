# Blackout: builds the target-side code for QNX 8.0 x86_64 with qcc.
#
#   make            target library, helper and the two built-in demos
#   make sqlite     the optional SQLite demo (downloads the upstream amalgamation first)
#   make test       Linux-only unit tests of the host logic (no QNX needed)
#   make clean
#
# Needs the QNX SDP environment:  source ~/qnx800/qnxsdp-env.sh

QCC      ?= qcc
QCCFLAGS ?= -Vgcc_ntox86_64 -Wall -Wextra -O2
OUT      := build/qnx-x86_64

TARGETS := $(OUT)/libblackout.so $(OUT)/blackout-helper \
           $(OUT)/meterd-buggy $(OUT)/meterd-fixed $(OUT)/meterd-dup $(OUT)/meterctl \
           $(OUT)/cfgupd-buggy $(OUT)/cfgupd-hold $(OUT)/cfgcheck \
           $(OUT)/mmap-writer

.DEFAULT_GOAL := all
include demos/usecases.mk

all: $(TARGETS) $(USECASES)

$(OUT):
	mkdir -p $@

$(OUT)/libblackout.so: target/libblackout.c | $(OUT)
	$(QCC) $(QCCFLAGS) -shared -fPIC -o $@ $<

$(OUT)/blackout-helper: target/blackout-helper.c | $(OUT)
	$(QCC) $(QCCFLAGS) -o $@ $<

$(OUT)/meterd-buggy: demos/meterd/meterd.c demos/meterd/meter.h | $(OUT)
	$(QCC) $(QCCFLAGS) -o $@ $<

$(OUT)/meterd-fixed: demos/meterd/meterd.c demos/meterd/meter.h | $(OUT)
	$(QCC) $(QCCFLAGS) -DMETER_FIXED -o $@ $<

$(OUT)/meterd-dup: demos/meterd/meterd.c demos/meterd/meter.h | $(OUT)
	$(QCC) $(QCCFLAGS) -DMETER_FIXED -DMETER_DUP_RETRY -o $@ $<

$(OUT)/mmap-writer: tests/qnx/mmap_writer.c | $(OUT)
	$(QCC) $(QCCFLAGS) -o $@ $<

$(OUT)/meterctl: demos/meterd/meterctl.c demos/meterd/meter.h | $(OUT)
	$(QCC) $(QCCFLAGS) -o $@ $<

$(OUT)/cfgupd-buggy: demos/config/cfgupd.c demos/config/config.h | $(OUT)
	$(QCC) $(QCCFLAGS) -o $@ $<

$(OUT)/cfgupd-hold: demos/config/cfgupd.c demos/config/config.h | $(OUT)
	$(QCC) $(QCCFLAGS) -DCFG_HOLD -o $@ $<

$(OUT)/cfgcheck: demos/config/cfgcheck.c demos/config/config.h | $(OUT)
	$(QCC) $(QCCFLAGS) -o $@ $<

# Optional: upstream SQLite, fetched by demos/sqlite/fetch.sh and compiled here with qcc.
SQLITE_FLAGS := -DSQLITE_THREADSAFE=0 -DSQLITE_OMIT_LOAD_EXTENSION -DSQLITE_DEFAULT_MEMSTATUS=0

sqlite: $(OUT)/ledger

demos/sqlite/vendor/sqlite3.c:
	./demos/sqlite/fetch.sh

$(OUT)/sqlite3.o: demos/sqlite/vendor/sqlite3.c | $(OUT)
	$(QCC) -Vgcc_ntox86_64 -O2 $(SQLITE_FLAGS) -c -o $@ $<

$(OUT)/ledger: demos/sqlite/ledger.c $(OUT)/sqlite3.o | $(OUT)
	$(QCC) $(QCCFLAGS) -o $@ $^ -lm

test:
	python3 -m unittest discover -s tests -v

clean:
	rm -rf build

.PHONY: all sqlite test clean
