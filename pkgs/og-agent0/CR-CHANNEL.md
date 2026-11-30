# Agent0 CR source capture

This source proposal captures the reviewed Tango Agent0/OG deployment, including the submit/status-only CR channel. `hosts/tango/og-cr.nix` selects the exact retained immutable code artifacts used by the current runtime. The matching receiver code/tests are retained under `combined/`; the old inventory policy and separate Tango status broker stay unchanged.

Agent0 may submit CRs and read status. It cannot approve/apply/merge/cancel, obtain private bodies or record maintainer outcomes. No config executor, automatic pickup, extra bot/poller, provider/model policy or native owner-approval issuer is added. Every underlying change needs the maintainer's normal exact-owner approval and verification workflow. Do not include credentials or private sessions in requests.

The private Agent0 implementation is maintained in its own repository, NOT vendored into this Nix tree. Existing credential-reader ACL, automatic inventory and default-OFF source-investigation carry-forwards must be retained when landing the matching Agent0 source proposal. Publishing that private code, creating private fetch credentials, running provider tests or enabling source investigation is outside this source capture.

The current pins use retained local code-only store archives and a qualified native status helper. This is an honest as-deployed snapshot, NOT a claim of self-contained fresh-builder/CI portability. After separately approved Agent0 source commits, update cross-repository provenance/pins only with tested artifacts; do not guess a commit, replace a hash or add credential-bearing fetch URLs.

The existing Tango SSH source prerequisite is kept separate from the main landing patch. In isolated verification, adding only that already-live prerequisite reproduces current runtime `glcg849frfl8vfwlpgp56ivjn963ivak` exactly. Without it the landing-only output differs and must not be substituted for that runtime. Do not stage the whole dirty `hosts/tango/default.nix` file.

Source landing is not deployment/boot authority. The running CR update was a NixOS TEST activation with the boot profile unchanged. Do not promote/rebuild/reboot/downgrade or replay unknown tasks as part of repository synchronization.
