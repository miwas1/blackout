# Blackout: builds the target-side code for QNX 8.0 x86_64 with qcc.
#
#   make            target library, helper and demos
#   make test       Linux-only unit tests of the host logic (no QNX needed)
#   make clean
#
# Needs the QNX SDP environment:  source ~/qnx800/qnxsdp-env.sh

QCC      ?= qcc
QCCFLAGS ?= -Vgcc_ntox86_64 -Wall -Wextra -O2
OUT      := build/qnx-x86_64

TARGETS := $(OUT)/libblackout.so $(OUT)/blackout-helper \
           $(OUT)/meterd-buggy $(OUT)/meterd-fixed $(OUT)/meterctl \
           $(OUT)/cfgupd-buggy $(OUT)/cfgupd-hold $(OUT)/cfgcheck

all: $(TARGETS)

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

$(OUT)/meterctl: demos/meterd/meterctl.c demos/meterd/meter.h | $(OUT)
	$(QCC) $(QCCFLAGS) -o $@ $<

$(OUT)/cfgupd-buggy: demos/config/cfgupd.c demos/config/config.h | $(OUT)
	$(QCC) $(QCCFLAGS) -o $@ $<

$(OUT)/cfgupd-hold: demos/config/cfgupd.c demos/config/config.h | $(OUT)
	$(QCC) $(QCCFLAGS) -DCFG_HOLD -o $@ $<

$(OUT)/cfgcheck: demos/config/cfgcheck.c demos/config/config.h | $(OUT)
	$(QCC) $(QCCFLAGS) -o $@ $<

test:
	python3 -m unittest discover -s tests -v

clean:
	rm -rf build

.PHONY: all test clean
