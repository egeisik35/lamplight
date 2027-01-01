# Maintainer: egeisik35 <71127816+egeisik35@users.noreply.github.com>
pkgname=lamplight
pkgver=0.5.0
pkgrel=1
pkgdesc='Keyboard RGB lighting for Windows Dynamic Lighting (HID LampArray) devices'
arch=('any')
url='https://github.com/egeisik35/lamplight'
license=('MIT')
depends=('dconf' 'gtk4' 'hicolor-icon-theme' 'libadwaita' 'python' 'python-gobject')
makedepends=('git')
optdepends=('gnome-shell: Quick Settings tile'
            'upower: follow the keyboard backlight keys')
source=("$pkgname-$pkgver::git+$url.git#tag=v$pkgver")
sha256sums=('SKIP')

check() {
    make -C "$pkgname-$pkgver" test
}

package() {
    cd "$pkgname-$pkgver"
    make DESTDIR="$pkgdir" PREFIX=/usr UDEVDIR=/usr/lib/udev/rules.d install
    python -m compileall -q -s "$pkgdir" "$pkgdir/usr/share/lamplight"
    install -Dm644 LICENSE "$pkgdir/usr/share/licenses/$pkgname/LICENSE"
}
