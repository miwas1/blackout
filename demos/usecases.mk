# Build rules for the use-case demos that test Blackout itself (see docs/VALIDATION.md).
# Included by the top-level Makefile; each program has a buggy and a fixed build.

USECASES := $(OUT)/appupd-buggy $(OUT)/appupd-fixed $(OUT)/applaunch

$(OUT)/appupd-buggy: demos/appupdate/appupd.c demos/appupdate/appupdate.h | $(OUT)
	$(QCC) $(QCCFLAGS) -o $@ $<

$(OUT)/appupd-fixed: demos/appupdate/appupd.c demos/appupdate/appupdate.h | $(OUT)
	$(QCC) $(QCCFLAGS) -DAPP_FIXED -o $@ $<

$(OUT)/applaunch: demos/appupdate/applaunch.c demos/appupdate/appupdate.h | $(OUT)
	$(QCC) $(QCCFLAGS) -o $@ $<
