# Copyright 1999-2026 Gentoo Authors
# Distributed under the terms of the GNU General Public License v2

EAPI=8

inherit go-module systemd

EGO_SUM=(
	"github.com/BurntSushi/toml v0.3.0"
	"github.com/BurntSushi/toml v0.3.0/go.mod"
	"github.com/abbot/go-http-auth v0.4.0"
	"github.com/abbot/go-http-auth v0.4.0/go.mod"
	"golang.org/x/crypto v0.0.0-20170916190215-7d9177d70076"
	"golang.org/x/crypto v0.0.0-20170916190215-7d9177d70076/go.mod"
	"golang.org/x/net v0.0.0-20170915142106-8351a756f30f"
	"golang.org/x/net v0.0.0-20170915142106-8351a756f30f/go.mod"
)

go-module_set_globals

DESCRIPTION="Web interface for Vuls scan results"
HOMEPAGE="https://vuls.io https://github.com/ishiDACo/vulsrepo"
SRC_URI="https://github.com/ishiDACo/vulsrepo/archive/refs/tags/v${PV}.tar.gz -> ${P}.tar.gz
	${EGO_SUM_SRC_URI}"
S="${WORKDIR}/vulsrepo-${PV}/server"

LICENSE="MIT"
SLOT="0"
KEYWORDS="~amd64"
IUSE="systemd"

RDEPEND="
	acct-group/vuls
	acct-user/vuls
	app-admin/vuls
"
src_compile() {
	ego build -trimpath -ldflags="-s -w" -o vulsrepo-server .
}

src_install() {
	dobin vulsrepo-server

	insinto /etc/vuls
	doins "${FILESDIR}"/vulsrepo-config.toml.sample

	insinto /var/lib/vuls/vulsrepo
	doins -r ../plugins ../dist ../index.html
	keepdir /var/lib/vuls/results /var/log/vuls
	fowners -R vuls:vuls /var/lib/vuls/vulsrepo
	fowners vuls:vuls /var/lib/vuls/results /var/log/vuls
	fperms 0750 /var/lib/vuls/vulsrepo /var/lib/vuls/results /var/log/vuls

	newinitd "${FILESDIR}"/vulsrepo-server.initd vulsrepo-server
	use systemd && systemd_dounit "${FILESDIR}"/vulsrepo.service

	dodoc ../README.md
}

pkg_postinst() {
	elog "Copy /etc/vuls/vulsrepo-config.toml.sample to /etc/vuls/vulsrepo-config.toml"
	elog "and update its paths before starting vulsrepo-server."
}
