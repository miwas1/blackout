# Build rules for the use-case demos that test Blackout itself (see docs/VALIDATION.md).
# Included by the top-level Makefile; each program has a buggy and a fixed build.

USECASES := $(OUT)/appupd-buggy $(OUT)/appupd-fixed $(OUT)/applaunch

$(OUT)/appupd-buggy: demos/appupdate/appupd.c demos/appupdate/appupdate.h | $(OUT)
	$(QCC) $(QCCFLAGS) -o $@ $<

$(OUT)/appupd-fixed: demos/appupdate/appupd.c demos/appupdate/appupdate.h | $(OUT)
	$(QCC) $(QCCFLAGS) -DAPP_FIXED -o $@ $<

$(OUT)/applaunch: demos/appupdate/applaunch.c demos/appupdate/appupdate.h | $(OUT)
	$(QCC) $(QCCFLAGS) -o $@ $<

USECASES += $(OUT)/diaglog-buggy $(OUT)/diaglog-fixed $(OUT)/diagread

$(OUT)/diaglog-buggy: demos/diaglog/diaglog.c demos/diaglog/diaglog.h | $(OUT)
	$(QCC) $(QCCFLAGS) -o $@ $<

$(OUT)/diaglog-fixed: demos/diaglog/diaglog.c demos/diaglog/diaglog.h | $(OUT)
	$(QCC) $(QCCFLAGS) -DDLOG_FIXED -o $@ $<

$(OUT)/diagread: demos/diaglog/diagread.c demos/diaglog/diaglog.h | $(OUT)
	$(QCC) $(QCCFLAGS) -o $@ $<
