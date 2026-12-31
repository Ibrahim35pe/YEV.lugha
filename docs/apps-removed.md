# Apps removed from the language repository (2027-01-01)

YEV is a language: people write applications in YEV, applications
do not live inside the language repository. At Ibrahim's decision
the `apps/` directory (adati, hisabati, makhzouni in the repo;
wassalni, tawasolna, facebook local-only) was removed from the
repository. A full backup is kept outside the repo.

This does not affect the language, compiler, libraries, Studio,
or the Android template (`yevc mobile` still builds signed APKs
from any YEV project). Gate checks that read app copies
(`check_closure69_d`, `check_closure72_c`, `check_closure71_c`)
now run those sections only when the apps are present. Dated
closure scripts/docs before this date still mention the apps as
historical records of what was tested then.
