# Maintainer: Natalie Cole-Clift <natalie@acreetionos.org>
pkgname=logcat-color
pkgver=0.6.2
pkgrel=1
pkgdesc="A colorful alternative to \"adb logcat\"; Linux port with native logd binary log reading"
arch=('any')
url="https://github.com/spivanatalie64/logcat-color"
license=('Apache')
depends=('python' 'python-colorama')
makedepends=('python-setuptools' 'git')
source=("git+https://github.com/spivanatalie64/logcat-color.git#branch=features/linux-logcat-port")
sha256sums=('SKIP')

build() {
  cd "$srcdir/$pkgname"
  python setup.py build
}

package() {
  cd "$srcdir/$pkgname"
  python setup.py install --root="$pkgdir" --optimize=1 --skip-build
}
