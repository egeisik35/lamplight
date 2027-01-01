PREFIX ?= /usr/local
UDEVDIR ?= /etc/udev/rules.d

BINDIR = $(PREFIX)/bin
DATADIR = $(PREFIX)/share
LIBDIR = $(DATADIR)/lamplight
UNITDIR = $(PREFIX)/lib/systemd/user
APP_ID = io.github.egeisik35.Lamplight
EXTENSION = $(DATADIR)/gnome-shell/extensions/lamplight@egeisik35.github.io

D = $(DESTDIR)
FILL = sed 's|@BINDIR@|$(BINDIR)|; s|@LIBDIR@|$(LIBDIR)|'

install: install-files install-udev

install-files:
	install -d $(D)$(BINDIR) $(D)$(UNITDIR)/default.target.wants
	install -Dm644 -t $(D)$(LIBDIR) lamplight/*.py
	$(FILL) data/lamplight.sh > $(D)$(BINDIR)/lamplight
	chmod 755 $(D)$(BINDIR)/lamplight
	$(FILL) data/lamplight.service > $(D)$(UNITDIR)/lamplight.service
	ln -sf ../lamplight.service $(D)$(UNITDIR)/default.target.wants/lamplight.service
	install -Dm644 -t $(D)$(DATADIR)/glib-2.0/schemas data/$(APP_ID).gschema.xml
	install -Dm644 -t $(D)$(DATADIR)/applications data/$(APP_ID).desktop
	install -Dm644 -t $(D)$(DATADIR)/icons/hicolor/scalable/apps data/$(APP_ID).svg
	install -Dm644 -t $(D)$(EXTENSION) gnome-extension/*
	if [ -z "$(D)" ]; then glib-compile-schemas $(DATADIR)/glib-2.0/schemas; fi

install-udev:
	install -d $(D)$(UDEVDIR)
	$(FILL) data/70-lamplight.rules > $(D)$(UDEVDIR)/70-lamplight.rules
	if [ -z "$(D)" ]; then \
		udevadm control --reload && udevadm trigger --subsystem-match=hidraw; \
	fi

uninstall:
	rm -rf $(D)$(LIBDIR) $(D)$(EXTENSION)
	rm -f $(D)$(BINDIR)/lamplight $(D)$(UDEVDIR)/70-lamplight.rules \
		$(D)$(UNITDIR)/lamplight.service \
		$(D)$(UNITDIR)/default.target.wants/lamplight.service \
		$(D)$(DATADIR)/glib-2.0/schemas/$(APP_ID).gschema.xml \
		$(D)$(DATADIR)/applications/$(APP_ID).desktop \
		$(D)$(DATADIR)/icons/hicolor/scalable/apps/$(APP_ID).svg
	if [ -z "$(D)" ]; then glib-compile-schemas $(DATADIR)/glib-2.0/schemas; fi

test:
	python3 -I tests/test_lamplight.py

.PHONY: install install-files install-udev uninstall test
