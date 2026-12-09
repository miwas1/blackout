# Blackout: builds the target-side code for QNX 8.0 x86_64 with qcc.
#
#   make            target library and helper
#   make test       Linux-only unit tests of the host logic (no QNX needed)
#   make clean
#
# Needs the QNX SDP environment:  source ~/qnx800/qnxsdp-env.sh

QCC      ?= qcc
QCCFLAGS ?= -Vgcc_ntox86_64 -Wall -Wextra -O2
OUT      := build/qnx-x86_64

TARGETS := $(OUT)/libblackout.so $(OUT)/blackout-helper

all: $(TARGETS)

$(OUT):
	mkdir -p $@

$(OUT)/libblackout.so: target/libblackout.c | $(OUT)
	$(QCC) $(QCCFLAGS) -shared -fPIC -o $@ $<

$(OUT)/blackout-helper: target/blackout-helper.c | $(OUT)
	$(QCC) $(QCCFLAGS) -o $@ $<

test:
	python3 -m unittest discover -s tests -v

clean:
	rm -rf build

.PHONY: all test clean
