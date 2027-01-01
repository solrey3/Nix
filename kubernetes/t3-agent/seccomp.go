// Generate an OCI Localhost profile for the x86-64 agent container on kilo.
package main

import (
	"encoding/json"
	"os"

	"github.com/containerd/containerd/v2/contrib/seccomp"
	"github.com/opencontainers/runtime-spec/specs-go"
	"golang.org/x/sys/unix"
)

func main() {
	// Chrome chroots into an empty directory inside its own user namespace.
	// This selects containerd's chroot rule; it grants no Linux capabilities.
	profile := seccomp.DefaultProfile(&specs.Spec{Process: &specs.Process{
		Capabilities: &specs.LinuxCapabilities{Bounding: []string{"CAP_SYS_CHROOT"}},
	}})

	// Chrome probes nested user namespaces, then starts its isolated zygote.
	// Match exact flags on amd64. Keep the runtime's ordinary clone rules,
	// clone3 ENOSYS fallback, and denial of setns and mount.
	allow := func(name string, flags uint64) {
		profile.Syscalls = append(profile.Syscalls, specs.LinuxSyscall{
			Names:  []string{name},
			Action: specs.ActAllow,
			Args:   []specs.LinuxSeccompArg{{Index: 0, Op: specs.OpEqualTo, Value: flags}},
		})
	}
	allow("unshare", unix.CLONE_NEWUSER)
	allow("clone", unix.CLONE_NEWUSER|uint64(unix.SIGCHLD))
	allow("clone", unix.CLONE_NEWUSER|unix.CLONE_NEWPID|unix.CLONE_NEWNET|uint64(unix.SIGCHLD))
	// The zygote then forks each renderer in a child PID namespace. The
	// kernel still requires CAP_SYS_ADMIN in the caller's user namespace.
	allow("clone", unix.CLONE_NEWPID|uint64(unix.SIGCHLD))

	if err := json.NewEncoder(os.Stdout).Encode(profile); err != nil {
		panic(err)
	}
}
