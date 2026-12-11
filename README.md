# vuls-overlay

Gentoo overlay for Vuls and its supporting tools.

## Ebuild QA

Pull requests that change ebuilds are tested with `dev-util/ebuildtester` in clean Gentoo stage3 Docker containers. The workflow requires Docker and uses the Gentoo Portage tree.

## Upstream releases

The weekly release workflow creates review pull requests for supported Go-module ebuild bumps. Other tracked releases are recorded for manual dependency review.
